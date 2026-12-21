package runtimeapp

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	goruntime "runtime"
	"strconv"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"finrun/internal/artifacts"
	"finrun/internal/dataapi"
	"finrun/internal/snapshot"
	"finrun/internal/taskstore"
	"finrun/internal/worker"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"
)

// Every test creates a fresh, cryptographically unique deployment. PostgreSQL
// is real; only external HTTP source behavior is a bounded in-process fixture.
// These tests never invoke Docker, source websites, models, or user .env files.
func regressionRuntime(t *testing.T) (context.Context, *Runtime, taskstore.Attempt) {
	t.Helper()
	return regressionRuntimeWithin(t, 60*time.Second)
}

func regressionRuntimeWithin(t *testing.T, timeout time.Duration) (context.Context, *Runtime, taskstore.Attempt) {
	t.Helper()
	dsn := os.Getenv("FINRUN_TEST_DSN")
	if dsn == "" {
		t.Skip("FINRUN_TEST_DSN is not configured; real PostgreSQL runtime regression not run")
	}
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	t.Cleanup(cancel)
	pool, err := pgxpool.New(ctx, dsn)
	if err != nil {
		t.Fatal("regression PostgreSQL configuration failed")
	}
	if err = pool.Ping(ctx); err != nil {
		pool.Close()
		t.Fatal("regression PostgreSQL unavailable")
	}
	var nonce [16]byte
	if _, err := rand.Read(nonce[:]); err != nil {
		pool.Close()
		t.Fatal(err)
	}
	deployment := "runtime_test_" + hex.EncodeToString(nonce[:])
	tasks, err := taskstore.New(pool, deployment)
	if err != nil {
		pool.Close()
		t.Fatal(err)
	}
	if err = tasks.Migrate(ctx); err != nil {
		pool.Close()
		t.Fatal(err)
	}
	files, err := artifacts.New(t.TempDir())
	if err != nil {
		pool.Close()
		t.Fatal(err)
	}
	_, sourceFile, _, ok := goruntime.Caller(0)
	if !ok {
		pool.Close()
		t.Fatal("test fixture path is unavailable")
	}
	fixture := filepath.Join(filepath.Dir(sourceFile), "..", "..", "contracts", "fixtures", "tool_metrics_sample.json")
	r := &Runtime{cfg: Config{Deployment: deployment, SampleFile: fixture}, pool: pool, tasks: tasks, files: files}
	if err := r.migrateReceipts(ctx); err != nil {
		pool.Close()
		t.Fatal(err)
	}
	t.Cleanup(func() {
		cleanCtx, stop := context.WithTimeout(context.Background(), 10*time.Second)
		defer stop()
		tx, err := pool.Begin(cleanCtx)
		if err == nil {
			defer tx.Rollback(cleanCtx)
			for _, table := range []string{"monitor_events", "monitor_analysis_slots", "monitor_checks", "monitor_versions", "monitor_submissions"} {
				if err == nil {
					_, err = tx.Exec(cleanCtx, `DELETE FROM app.`+table+` WHERE monitor_id IN (SELECT id FROM app.monitors WHERE deployment=$1)`, deployment)
				}
			}
			if err == nil {
				_, err = tx.Exec(cleanCtx, `DELETE FROM app.monitors WHERE deployment=$1`, deployment)
			}
			if err == nil {
				_, err = tx.Exec(cleanCtx, `DELETE FROM app.data_receipts WHERE attempt_id IN (SELECT a.id FROM app.attempts a JOIN app.runs r ON r.id=a.run_id WHERE r.deployment=$1)`, deployment)
			}
			if err == nil {
				_, err = tx.Exec(cleanCtx, `DELETE FROM app.attempt_usage WHERE attempt_id IN (SELECT a.id FROM app.attempts a JOIN app.runs r ON r.id=a.run_id WHERE r.deployment=$1)`, deployment)
			}
			for _, table := range []string{"reports", "report_candidates", "steps", "research_model_contexts", "operation_history", "operations", "artifacts", "run_events", "attempts"} {
				if err != nil {
					break
				}
				_, err = tx.Exec(cleanCtx, `DELETE FROM app.`+table+` WHERE run_id IN (SELECT id FROM app.runs WHERE deployment=$1)`, deployment)
			}
			if err == nil {
				_, err = tx.Exec(cleanCtx, `DELETE FROM app.runs WHERE deployment=$1`, deployment)
			}
			if err == nil {
				_, err = tx.Exec(cleanCtx, `DELETE FROM app.runtime_meta WHERE deployment=$1`, deployment)
			}
			if err == nil {
				err = tx.Commit(cleanCtx)
			}
		}
		if tx != nil {
			_ = tx.Rollback(cleanCtx)
		}
		pool.Close()
		if err != nil {
			t.Error("regression deployment cleanup failed")
		}
	})
	if _, _, err = tasks.Submit(ctx, "regression-owner", "one", "000000", "sample"); err != nil {
		t.Fatal(err)
	}
	a, err := tasks.Claim(ctx)
	if err != nil {
		t.Fatal(err)
	}
	intent := worker.Intent{RunID: a.RunID, AttemptID: a.ID, Epoch: a.Epoch}
	if err = tasks.PrepareWorker(ctx, a.ID, a.Token, worker.Name(intent), "sha256:"+strings.Repeat("a", 64)); err != nil {
		t.Fatal(err)
	}
	if err = tasks.ConfirmWorker(ctx, a.ID, a.Token, "regression-worker-no-container"); err != nil {
		t.Fatal(err)
	}
	if err = tasks.StartAttempt(ctx, a.ID, a.Token, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	r.active = &activeAttempt{a: a, ctx: ctx, cancel: cancel}
	return ctx, r, a
}

func stepRequest(r *Runtime, a taskstore.Attempt, token string, epoch int64) *httptest.ResponseRecorder {
	request := httptest.NewRequest(http.MethodPost, "/internal/v1/attempts/"+a.ID+"/steps/fetch", strings.NewReader("{}"))
	request.SetPathValue("attempt", a.ID)
	request.SetPathValue("step", "fetch")
	request.Header.Set("Authorization", "Bearer "+token)
	request.Header.Set("X-FinRun-Epoch", strconv.FormatInt(epoch, 10))
	request.Header.Set("Content-Type", "application/json")
	response := httptest.NewRecorder()
	r.step(response, request)
	return response
}

func TestPGWorkerFetchUsesValidatedEphemeralCredential(t *testing.T) {
	ctx, r, a := regressionRuntime(t)
	read, err := r.tasks.Authorize(ctx, a.ID, a.Token)
	if err != nil {
		t.Fatal(err)
	}
	if read.Token != "" {
		t.Fatal("DB authorization unexpectedly returned a plaintext credential")
	}
	countArtifacts := func() int {
		var count int
		if err := r.pool.QueryRow(ctx, `SELECT count(*) FROM app.artifacts WHERE run_id=$1`, a.RunID).Scan(&count); err != nil {
			t.Fatal(err)
		}
		return count
	}
	for _, invalid := range []struct {
		token string
		epoch int64
	}{{strings.Repeat("z", 64), a.Epoch}, {a.Token, a.Epoch + 1}} {
		response := stepRequest(r, a, invalid.token, invalid.epoch)
		if response.Code != http.StatusUnauthorized {
			t.Fatalf("wrong attempt credential accepted: HTTP %d", response.Code)
		}
		current, err := r.tasks.Get(ctx, a.Run.OwnerID, a.RunID)
		if err != nil || current.SnapshotRef != "" || countArtifacts() != 0 {
			t.Fatal("rejected callback created persisted side effects")
		}
	}
	response := stepRequest(r, a, a.Token, a.Epoch)
	if response.Code != http.StatusOK {
		t.Fatalf("validated callback failed: HTTP %d", response.Code)
	}
	var refs struct {
		SnapshotID   string `json:"snapshot_id"`
		SnapshotHash string `json:"snapshot_hash"`
	}
	if json.Unmarshal(response.Body.Bytes(), &refs) != nil || refs.SnapshotID != a.RunID || len(refs.SnapshotHash) != 64 {
		t.Fatal("fetch returned invalid immutable references")
	}
	current, err := r.tasks.Get(ctx, a.Run.OwnerID, a.RunID)
	if err != nil || current.SnapshotRef != refs.SnapshotHash || countArtifacts() != 1 {
		t.Fatal("HTTP success did not freeze exactly one artifact in PostgreSQL")
	}
	artifact, err := r.tasks.Artifact(ctx, a.Run.OwnerID, a.RunID, refs.SnapshotHash)
	if err != nil {
		t.Fatal(err)
	}
	raw, err := r.files.Get(artifacts.Ref{SHA256: artifact.SHA256, Size: artifact.Size})
	if err != nil || snapshot.Digest(raw) != refs.SnapshotHash {
		t.Fatal("frozen bytes disagree with durable reference")
	}
	value, err := snapshot.DecodeObject(raw)
	if err != nil || value["snapshot_id"] != a.RunID || value["source_mode"] != "sample" {
		t.Fatal("wrong run/mode snapshot was frozen")
	}
	if bytes := response.Body.String(); strings.Contains(bytes, a.Token) {
		t.Fatal("callback leaked an attempt credential")
	}
	// Fetch replay must reuse the original snapshot and produce no second event.
	before := current.EventSeq
	response = stepRequest(r, a, a.Token, a.Epoch)
	current, err = r.tasks.Get(ctx, a.Run.OwnerID, a.RunID)
	if err != nil || response.Code != http.StatusOK || countArtifacts() != 1 || current.EventSeq != before {
		t.Fatal("fetch replay repeated a durable side effect")
	}
}

func journalTerminal(t *testing.T, ctx context.Context, r *Runtime, a taskstore.Attempt, key, instance string) (taskstore.Operation, dataapi.View) {
	t.Helper()
	op, created, err := r.tasks.BeginOperation(ctx, a.ID, a.Token, key, "p_"+key+"_"+a.ID, "data", snapshot.Digest([]byte(key)))
	if err != nil || !created {
		t.Fatal("could not create isolated receipt operation")
	}
	if err = r.tasks.BindOperationInstance(ctx, a.ID, a.Token, op.ID, instance); err != nil {
		t.Fatal(err)
	}
	v := dataapi.View{SchemaVersion: "0.2.0", InstanceID: instance, OperationID: op.PhysicalID, Kind: "bundle", Status: "failed", InputHash: op.InputHash, ExitConfirmed: true, ReceiptSHA256: snapshot.Digest([]byte("receipt-" + key)), Error: json.RawMessage(`{"code":"FIXTURE_SOURCE_STOPPED"}`)}
	raw, err := json.Marshal(v)
	if err != nil {
		t.Fatal(err)
	}
	v.Raw = raw
	ref, err := r.save(ctx, a, raw, "data_terminal")
	if err != nil {
		t.Fatal(err)
	}
	if err = r.rememberReceipt(ctx, a, op.ID, v, ref); err != nil {
		t.Fatal(err)
	}
	if err = r.tasks.FailOperation(ctx, a.ID, a.Token, op.ID, ref.SHA256, true); err != nil {
		t.Fatal(err)
	}
	return op, v
}

func TestPGReceiptLostACKResponseRetriesOnlyReceipt(t *testing.T) {
	ctx, r, a := regressionRuntime(t)
	op, v := journalTerminal(t, ctx, r, a, "lost_ack", "instance-one")
	var ackCalls, sourceCalls atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, q *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		if q.URL.Path == "/healthz" {
			_ = json.NewEncoder(w).Encode(map[string]string{"instance_id": "instance-one"})
			return
		}
		if q.Method == http.MethodPost && q.URL.Path == "/v1/operations/"+v.OperationID+"/ack" {
			if q.Header.Get("X-FinRun-Token") != strings.Repeat("d", 32) || q.Header.Get("X-FinRun-Instance") != "instance-one" {
				w.WriteHeader(401)
				return
			}
			if ackCalls.Add(1) == 1 {
				// Apply the remote ACK, then drop the response. The next call sees
				// the service's tombstone, not an invitation to query sources again.
				connection, _, err := w.(http.Hijacker).Hijack()
				if err == nil {
					_ = connection.Close()
				}
				return
			}
			w.WriteHeader(http.StatusConflict)
			_, _ = w.Write([]byte(`{"error":{"code":"OPERATION_ACKED"}}`))
			return
		}
		sourceCalls.Add(1)
		w.WriteHeader(http.StatusBadRequest)
	}))
	defer server.Close()
	r.cfg.DataURL, r.cfg.DataToken = server.URL, strings.Repeat("d", 32)
	client, err := dataapi.New(r.cfg.DataURL, r.cfg.DataToken)
	if err != nil {
		t.Fatal(err)
	}
	if err = client.Connect(ctx); err != nil {
		t.Fatal(err)
	}
	if err = r.deliverReceipt(ctx, client, op.ID, v); err == nil {
		t.Fatal("lost ACK response was incorrectly treated as success")
	}
	var state string
	if err = r.pool.QueryRow(ctx, `SELECT state FROM app.data_receipts WHERE operation_id=$1`, op.ID).Scan(&state); err != nil || state != "pending" || ackCalls.Load() != 1 {
		t.Fatal("ACK failure was not kept pending exactly once")
	}
	if err = r.retryReceipts(ctx); err != nil {
		t.Fatal(err)
	}
	if err = r.pool.QueryRow(ctx, `SELECT state FROM app.data_receipts WHERE operation_id=$1`, op.ID).Scan(&state); err != nil || state != "acked" || ackCalls.Load() != 2 || sourceCalls.Load() != 0 {
		t.Fatal("receipt retry repeated a financial source operation or failed to settle tombstone")
	}
	if err = r.retryReceipts(ctx); err != nil || ackCalls.Load() != 2 {
		t.Fatal("already acknowledged receipt was sent again")
	}
}

func TestPGChangedDataInstanceExpiresOnlyTerminalReceipt(t *testing.T) {
	ctx, r, a := regressionRuntime(t)
	completed, _ := journalTerminal(t, ctx, r, a, "old_terminal", "instance-old")
	pending, created, err := r.tasks.BeginOperation(ctx, a.ID, a.Token, "still_running", "p_running_"+a.ID, "data", snapshot.Digest([]byte("running")))
	if err != nil || !created {
		t.Fatal("could not prepare an unknown data operation")
	}
	if err = r.tasks.BindOperationInstance(ctx, a.ID, a.Token, pending.ID, "instance-old"); err != nil {
		t.Fatal(err)
	}
	unfinished := dataapi.View{InstanceID: "instance-old", OperationID: pending.PhysicalID, Status: "running", ReceiptSHA256: strings.Repeat("a", 64)}
	if err = r.rememberReceipt(ctx, a, pending.ID, unfinished, artifacts.Ref{}); err == nil {
		t.Fatal("running operation entered terminal receipt outbox")
	}
	var externalCalls atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, q *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		if q.URL.Path == "/healthz" {
			_ = json.NewEncoder(w).Encode(map[string]string{"instance_id": "instance-new"})
			return
		}
		externalCalls.Add(1)
		w.WriteHeader(http.StatusConflict)
	}))
	defer server.Close()
	r.cfg.DataURL, r.cfg.DataToken = server.URL, strings.Repeat("d", 32)
	if err = r.retryReceipts(ctx); err != nil {
		t.Fatal(err)
	}
	var state string
	if err = r.pool.QueryRow(ctx, `SELECT state FROM app.data_receipts WHERE operation_id=$1`, completed.ID).Scan(&state); err != nil || state != "expired_instance" {
		t.Fatal("old terminal receipt was not expired")
	}
	remaining, err := r.tasks.PendingOperations(ctx, a.ID)
	if err != nil || len(remaining) != 1 || remaining[0].ID != pending.ID || remaining[0].ExecutionExited || externalCalls.Load() != 0 {
		t.Fatal("generation change falsely settled or ACKed an unconfirmed execution")
	}
	var nonexistent string
	err = r.pool.QueryRow(ctx, `SELECT state FROM app.data_receipts WHERE operation_id=$1`, pending.ID).Scan(&nonexistent)
	if !errors.Is(err, pgx.ErrNoRows) {
		t.Fatal("unfinished operation unexpectedly gained a receipt")
	}
}
