package taskstore

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"
)

func TestValidationAndTokenSerialization(t *testing.T) {
	for _, test := range []struct {
		owner, key, code, mode string
		valid                  bool
	}{
		{"alice", "key1", "600519", "online", true}, {"bob", "key:2", "000000", "sample", true},
		{"", "key", "600519", "online", false}, {"alice", "", "600519", "online", false}, {"alice", "key", "600519;DROP", "online", false}, {"alice", "key", "600519", "mock", false},
	} {
		if validInput(test.owner, test.key, test.code, test.mode) != test.valid {
			t.Fatal("unexpected input validation")
		}
	}
	raw, err := json.Marshal(Attempt{Token: "do-not-serialize", Run: Run{OwnerID: "private-owner"}})
	if err != nil {
		t.Fatal(err)
	}
	if bytes.Contains(raw, []byte("do-not-serialize")) || bytes.Contains(raw, []byte("private-owner")) {
		t.Fatal("private value serialized")
	}
	if _, err = New(nil, "test"); !errors.Is(err, ErrInvalid) {
		t.Fatal("nil database accepted")
	}
	if len(digest("token")) != 64 || digest("token") == "token" {
		t.Fatal("hash invalid")
	}
}

func dbStore(t *testing.T) (context.Context, *Store) {
	t.Helper()
	dsn := os.Getenv("FINRUN_TEST_DSN")
	if dsn == "" {
		t.Skip("FINRUN_TEST_DSN is not configured; real PostgreSQL integration not run")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 90*time.Second)
	t.Cleanup(cancel)
	pool, err := pgxpool.New(ctx, dsn)
	if err != nil {
		t.Fatal("PostgreSQL pool configuration failed")
	}
	if err = pool.Ping(ctx); err != nil {
		pool.Close()
		t.Fatal("PostgreSQL is unavailable")
	}
	dep, err := newID("s3test_")
	if err != nil {
		t.Fatal(err)
	}
	s, err := New(pool, dep)
	if err != nil {
		t.Fatal(err)
	}
	if err = s.Migrate(ctx); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		cleanCtx, cc := context.WithTimeout(context.Background(), 10*time.Second)
		defer cc()
		// Delete only this test's cryptographically unique deployment; other jobs and
		// evidence in the same database remain untouched.
		tx, e := pool.Begin(cleanCtx)
		if e == nil {
			defer tx.Rollback(cleanCtx)
			_, e = tx.Exec(cleanCtx, `DELETE FROM app.history_monitor_migrations WHERE deployment=$1`, dep)
			for _, table := range []string{"monitor_events", "monitor_analysis_slots", "monitor_checks", "monitor_versions", "monitor_submissions"} {
				if table == "monitor_submissions" {
					_, e = tx.Exec(cleanCtx, `DELETE FROM app.monitor_submissions WHERE deployment=$1`, dep)
				} else {
					_, e = tx.Exec(cleanCtx, `DELETE FROM app.`+table+` WHERE monitor_id IN (SELECT id FROM app.monitors WHERE deployment=$1)`, dep)
				}
				if e != nil {
					break
				}
			}
			if e == nil {
				_, e = tx.Exec(cleanCtx, `DELETE FROM app.monitors WHERE deployment=$1`, dep)
			}
			for _, table := range []string{"history_rule_baselines", "history_monitor_events", "history_monitor_analysis_slots", "history_monitor_checks", "history_monitor_versions"} {
				if e != nil {
					break
				}
				_, e = tx.Exec(cleanCtx, `DELETE FROM app.`+table+` WHERE monitor_id IN (SELECT id FROM app.history_monitors WHERE deployment=$1)`, dep)
			}
			if e == nil {
				_, e = tx.Exec(cleanCtx, `DELETE FROM app.history_monitor_submissions WHERE deployment=$1`, dep)
			}
			if e == nil {
				_, e = tx.Exec(cleanCtx, `DELETE FROM app.history_monitors WHERE deployment=$1`, dep)
			}
			if e == nil {
				_, e = tx.Exec(cleanCtx, `DELETE FROM app.history_live_validation_runs WHERE run_id IN (SELECT id FROM app.runs WHERE deployment=$1)`, dep)
			}
			if e == nil {
				_, e = tx.Exec(cleanCtx, `DELETE FROM app.attempt_usage WHERE attempt_id IN (SELECT a.id FROM app.attempts a JOIN app.runs r ON r.id=a.run_id WHERE r.deployment=$1)`, dep)
			}
			for _, table := range []string{"history_inputs", "reports", "report_candidates", "steps", "research_model_contexts", "operation_history", "operations", "artifacts", "run_events", "attempts"} {
				if e != nil {
					break
				}
				if _, e = tx.Exec(cleanCtx, `DELETE FROM app.`+table+` WHERE run_id IN (SELECT id FROM app.runs WHERE deployment=$1)`, dep); e != nil {
					break
				}
			}
			if e == nil {
				_, e = tx.Exec(cleanCtx, `DELETE FROM app.runs WHERE deployment=$1`, dep)
			}
			if e == nil {
				_, e = tx.Exec(cleanCtx, `DELETE FROM app.runtime_meta WHERE deployment=$1`, dep)
			}
			if e == nil {
				e = tx.Commit(cleanCtx)
			}
		}
		if tx != nil {
			_ = tx.Rollback(cleanCtx)
		}
		pool.Close()
		if e != nil {
			t.Error("test deployment cleanup failed")
		}
	})
	return ctx, s
}
func submitTest(t *testing.T, ctx context.Context, s *Store, key string) Run {
	t.Helper()
	r, created, err := s.Submit(ctx, "alice", key, "600519", "sample")
	if err != nil || !created {
		t.Fatalf("submit failed: created=%v err=%v", created, err)
	}
	return r
}
func startTest(t *testing.T, ctx context.Context, s *Store) Attempt {
	t.Helper()
	a, err := s.Claim(ctx)
	if err != nil {
		t.Fatal(err)
	}
	if err = s.PrepareWorker(ctx, a.ID, a.Token, "finrun-"+a.ID, "sha256:"+digest("fixed-image")); err != nil {
		t.Fatal(err)
	}
	if err = s.ConfirmWorker(ctx, a.ID, a.Token, "container-"+a.ID); err != nil {
		t.Fatal(err)
	}
	if err = s.StartAttempt(ctx, a.ID, a.Token, time.Now().Add(-time.Millisecond)); err != nil {
		t.Fatal(err)
	}
	auth, err := s.Authorize(ctx, a.ID, a.Token)
	if err != nil {
		t.Fatal(err)
	}
	auth.Token = a.Token
	return auth
}
func proofTest(a Attempt) ExitProof {
	return ExitProof{ContainerID: a.WorkerID, WorkerExited: true, WorkerRemoved: true, ExitedAt: time.Now().UTC(), ExitCode: 0}
}

func TestPostgresAdmissionAndIdempotency(t *testing.T) {
	ctx, s := dbStore(t)
	var created, fail atomic.Int32
	ids := make(chan string, 32)
	var wg sync.WaitGroup
	for i := 0; i < 32; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			r, newRun, err := s.Submit(ctx, "alice", "same-request", "600519", "sample")
			if err != nil {
				fail.Add(1)
				return
			}
			if newRun {
				created.Add(1)
			}
			ids <- r.ID
		}()
	}
	wg.Wait()
	close(ids)
	if created.Load() != 1 || fail.Load() != 0 {
		t.Fatalf("idempotency: created=%d errors=%d", created.Load(), fail.Load())
	}
	id := ""
	for got := range ids {
		if id != "" && id != got {
			t.Fatal("duplicate run created")
		}
		id = got
	}
	if _, _, err := s.Submit(ctx, "alice", "same-request", "000858", "sample"); !errors.Is(err, ErrConflict) {
		t.Fatal("changed input reused request key")
	}
	if _, _, err := s.Submit(ctx, "alice", "same-request", "600519", "online"); !errors.Is(err, ErrConflict) {
		t.Fatal("source modes mixed")
	}
	var accepted, full, other atomic.Int32
	for i := 0; i < 63; i++ {
		wg.Add(1)
		go func(i int) {
			defer wg.Done()
			_, fresh, err := s.Submit(ctx, "alice", fmt.Sprintf("queue-%d", i), "600519", "sample")
			switch {
			case err == nil && fresh:
				accepted.Add(1)
			case errors.Is(err, ErrQueueFull):
				full.Add(1)
			default:
				other.Add(1)
			}
		}(i)
	}
	wg.Wait()
	if accepted.Load() != 19 || full.Load() != 44 || other.Load() != 0 {
		t.Fatalf("bounded admission: accepted=%d full=%d other=%d", accepted.Load(), full.Load(), other.Load())
	}
	if _, fresh, err := s.Submit(ctx, "alice", "same-request", "600519", "sample"); err != nil || fresh {
		t.Fatal("queue-full broke idempotent replay")
	}
	rows, err := s.List(ctx, "alice", 100)
	if err != nil || len(rows) != 20 {
		t.Fatal("queue count differs")
	}
}

func TestPostgresSingleSlotFIFOAndDurability(t *testing.T) {
	ctx, s := dbStore(t)
	first := submitTest(t, ctx, s, "first")
	second := submitTest(t, ctx, s, "second")
	var wg sync.WaitGroup
	wins := make(chan Attempt, 16)
	fail := make(chan error, 16)
	for i := 0; i < 16; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			a, err := s.Claim(ctx)
			if err == nil {
				wins <- a
			} else if !errors.Is(err, ErrNoWork) {
				fail <- err
			}
		}()
	}
	wg.Wait()
	close(wins)
	close(fail)
	for err := range fail {
		t.Fatal(err)
	}
	var winner Attempt
	count := 0
	for a := range wins {
		winner = a
		count++
	}
	if count != 1 || winner.RunID != first.ID || winner.Epoch != 1 {
		t.Fatal("claim violated single slot or FIFO")
	}
	// A fresh connection pool simulates reconstruction of all in-process state.
	p2, err := pgxpool.New(ctx, os.Getenv("FINRUN_TEST_DSN"))
	if err != nil {
		t.Fatal("new PostgreSQL pool failed")
	}
	defer p2.Close()
	again, err := New(p2, s.deployment)
	if err != nil {
		t.Fatal(err)
	}
	active, err := again.Active(ctx)
	if err != nil || active == nil || active.ID != winner.ID || active.Token != "" {
		t.Fatal("durable execution slot or token secrecy failed")
	}
	if _, err = again.Claim(ctx); !errors.Is(err, ErrNoWork) {
		t.Fatal("new process claimed occupied slot")
	}
	if err = again.RecoverAttempt(ctx, winner.ID, proofTest(winner)); err != nil {
		t.Fatal(err)
	}
	if _, err = s.Authorize(ctx, winner.ID, winner.Token); !errors.Is(err, ErrUnauthorized) {
		t.Fatal("finished attempt accepted old token")
	}
	next, err := again.Claim(ctx)
	if err != nil || next.RunID != second.ID {
		t.Fatal("FIFO after recovery failed")
	}
	if next.Epoch != 1 {
		t.Fatal("unexpected epoch")
	}
	if err = again.RecoverAttempt(ctx, next.ID, proofTest(next)); err != nil {
		t.Fatal(err)
	}
	r, err := again.Get(ctx, "alice", first.ID)
	if err != nil || r.Status != "interrupted" {
		t.Fatal("restart record lost")
	}
}

func TestPostgresOwnerAndImmutableArtifacts(t *testing.T) {
	ctx, s := dbStore(t)
	r := submitTest(t, ctx, s, "owner")
	a := startTest(t, ctx, s)
	if _, err := s.Get(ctx, "bob", r.ID); !errors.Is(err, ErrNotFound) {
		t.Fatal("cross-owner task read")
	}
	if _, err := s.Events(ctx, "bob", r.ID, 0, 20); !errors.Is(err, ErrNotFound) {
		t.Fatal("cross-owner event read")
	}
	if err := s.CancelQueued(ctx, "bob", r.ID); !errors.Is(err, ErrNotFound) {
		t.Fatal("cross-owner write")
	}
	for _, tok := range []string{"", a.Token + "changed"} {
		if _, err := s.Authorize(ctx, a.ID, tok); !errors.Is(err, ErrUnauthorized) {
			t.Fatal("incorrect token accepted")
		}
	}
	snapshotRef, candidateRef := digest("snapshot"), digest("metrics")
	if err := s.FreezeSnapshot(ctx, a.ID, a.Token, snapshotRef); !errors.Is(err, ErrConflict) {
		t.Fatal("unregistered artifact reference accepted")
	}
	items := []Artifact{{snapshotRef, 10, "snapshot"}, {candidateRef, 20, "metrics"}}
	if err := s.RegisterArtifacts(ctx, a.ID, a.Token, items); err != nil {
		t.Fatal(err)
	}
	if _, err := s.Artifact(ctx, "bob", r.ID, snapshotRef); !errors.Is(err, ErrNotFound) {
		t.Fatal("cross-owner artifact read")
	}
	if err := s.RegisterArtifacts(ctx, a.ID, a.Token, []Artifact{{snapshotRef, 11, "snapshot"}}); !errors.Is(err, ErrConflict) {
		t.Fatal("immutable artifact size changed")
	}
	if err := s.FreezeSnapshot(ctx, a.ID, a.Token, snapshotRef); err != nil {
		t.Fatal(err)
	}
	if err := s.FreezeSnapshot(ctx, a.ID, a.Token, snapshotRef); err != nil {
		t.Fatal(err)
	}
	if err := s.FreezeSnapshot(ctx, a.ID, a.Token, candidateRef); !errors.Is(err, ErrConflict) {
		t.Fatal("frozen snapshot replaced")
	}
	if err := s.RecordCandidate(ctx, a.ID, a.Token, candidateRef); err != nil {
		t.Fatal(err)
	}
	if err := s.FinishAttempt(ctx, a.ID, a.Token, proofTest(a), "checkpoint_ready"); err != nil {
		t.Fatal(err)
	}
	got, err := s.Get(ctx, "alice", r.ID)
	if err != nil || got.Status != "checkpoint_ready" || got.SourceMode != "sample" {
		t.Fatal("metrics checkpoint was not durable")
	}
	events, err := s.Events(ctx, "alice", r.ID, 0, 100)
	if err != nil {
		t.Fatal(err)
	}
	for i, e := range events {
		if e.Seq != int64(i+1) {
			t.Fatal("non-monotonic event sequence")
		}
		if bytes.Contains(e.Payload, []byte(a.Token)) {
			t.Fatal("token leaked to events")
		}
	}
	var tokenHash string
	if err = s.pool.QueryRow(ctx, `SELECT token_hash FROM app.attempts WHERE id=$1`, a.ID).Scan(&tokenHash); err != nil || tokenHash != digest(a.Token) || tokenHash == a.Token {
		t.Fatal("token stored in cleartext")
	}
}

func TestPostgresOperationsAndUnknownExit(t *testing.T) {
	ctx, s := dbStore(t)
	submitTest(t, ctx, s, "operations")
	a := startTest(t, ctx, s)
	ref := digest("response")
	if err := s.RegisterArtifacts(ctx, a.ID, a.Token, []Artifact{{ref, 4, "response"}}); err != nil {
		t.Fatal(err)
	}
	o, fresh, err := s.BeginOperation(ctx, a.ID, a.Token, "data.bundle", "physical-1", "data", digest("request"))
	if err != nil || !fresh {
		t.Fatal("intent creation failed")
	}
	if err = s.BindOperationInstance(ctx, a.ID, a.Token, o.ID, "finance-generation-1"); err != nil {
		t.Fatal(err)
	}
	if err = s.BindOperationInstance(ctx, a.ID, a.Token, o.ID, "different-generation"); !errors.Is(err, ErrConflict) {
		t.Fatal("operation generation changed")
	}
	if _, _, err = s.BeginOperation(ctx, a.ID, a.Token, "data.bundle", "physical-2", "data", digest("request")); !errors.Is(err, ErrConflict) {
		t.Fatal("pending side effect repeated")
	}
	if err = s.FailOperation(ctx, a.ID, a.Token, o.ID, "", false); err != nil {
		t.Fatal(err)
	}
	if err = s.FinishAttempt(ctx, a.ID, a.Token, proofTest(a), "failed"); !errors.Is(err, ErrConflict) {
		t.Fatal("UNKNOWN operation released slot")
	}
	if err = s.RecoverAttempt(ctx, a.ID, proofTest(a)); !errors.Is(err, ErrConflict) {
		t.Fatal("recovery ignored UNKNOWN operation")
	}
	pending, err := s.PendingOperations(ctx, a.ID)
	if err != nil || len(pending) != 1 || pending[0].ServiceInstanceID != "finance-generation-1" {
		t.Fatal("unknown identity not durable")
	}
	if err = s.ReconcileOperation(ctx, a.ID, o.ID, ""); err != nil {
		t.Fatal(err)
	}
	if err = s.RecoverAttempt(ctx, a.ID, proofTest(a)); err != nil {
		t.Fatal(err)
	}
	if _, _, err = s.BeginOperation(ctx, a.ID, a.Token, "stale", "physical-stale", "data", digest("request")); !errors.Is(err, ErrUnauthorized) {
		t.Fatal("stale attempt invoked operation")
	}
}

func TestPostgresOperationReuseAndModelBudget(t *testing.T) {
	ctx, s := dbStore(t)
	submitTest(t, ctx, s, "reuse-budget")
	a := startTest(t, ctx, s)
	ref := digest("result")
	if err := s.RegisterArtifacts(ctx, a.ID, a.Token, []Artifact{{ref, 3, "result"}}); err != nil {
		t.Fatal(err)
	}
	for i := 0; i < 6; i++ {
		key := fmt.Sprintf("model.%d", i)
		op, fresh, err := s.BeginOperation(ctx, a.ID, a.Token, key, fmt.Sprintf("send-%d", i), "model", digest(key))
		if err != nil || !fresh {
			t.Fatal("model send reservation failed")
		}
		if err = s.CompleteOperation(ctx, a.ID, a.Token, op.ID, ref); err != nil {
			t.Fatal(err)
		}
	}
	if _, _, err := s.BeginOperation(ctx, a.ID, a.Token, "model.6", "send-6", "model", digest("new")); !errors.Is(err, ErrBudget) {
		t.Fatal("seventh model send permitted")
	}
	op, fresh, err := s.BeginOperation(ctx, a.ID, a.Token, "model.0", "new-send", "model", digest("model.0"))
	if err != nil || fresh || op.Status != "completed" {
		t.Fatal("saved response not reusable at exhausted budget")
	}
	if _, _, err = s.BeginOperation(ctx, a.ID, a.Token, "model.0", "new-send", "model", digest("changed")); !errors.Is(err, ErrConflict) {
		t.Fatal("logical key reused changed input")
	}
	r, err := s.Get(ctx, "alice", a.RunID)
	if err != nil || r.ModelBudgetUsed != 6 {
		t.Fatal("model budget not persisted")
	}
	if err = s.FinishAttempt(ctx, a.ID, a.Token, proofTest(a), "failed"); err != nil {
		t.Fatal("spent model budget prevented result reconciliation")
	}
}

func TestPostgresTimeWatermarkAndExitGuards(t *testing.T) {
	ctx, s := dbStore(t)
	submitTest(t, ctx, s, "watermark")
	a := startTest(t, ctx, s)
	start := time.Now().UTC().Add(-2 * time.Minute).Truncate(time.Microsecond)
	if _, err := s.pool.Exec(ctx, `UPDATE app.attempts SET started_at=$2,accounted_through=$2 WHERE id=$1`, a.ID, start); err != nil {
		t.Fatal(err)
	}
	t1, t2 := start.Add(20*time.Second), start.Add(50*time.Second)
	for _, through := range []time.Time{t1, t1, t2, t1} {
		if err := s.Account(ctx, a.ID, a.Token, through); err != nil {
			t.Fatal(err)
		}
	}
	r, err := s.Get(ctx, "alice", a.RunID)
	if err != nil || r.ActiveElapsedUS != 50*time.Second.Microseconds() {
		t.Fatalf("watermark double-charged: got %d", r.ActiveElapsedUS)
	}
	proof := proofTest(a)
	proof.WorkerRemoved = false
	if err = s.FinishAttempt(ctx, a.ID, a.Token, proof, "failed"); !errors.Is(err, ErrConflict) {
		t.Fatal("unconfirmed cleanup released slot")
	}
	if err = s.FinishAttempt(ctx, a.ID, a.Token, proofTest(a), "checkpoint_ready"); !errors.Is(err, ErrConflict) {
		t.Fatal("empty checkpoint was declared ready")
	}
	if _, err = s.pool.Exec(ctx, `UPDATE app.runs SET active_elapsed_us=active_budget_us WHERE id=$1`, a.RunID); err != nil {
		t.Fatal(err)
	}
	if err = s.Account(ctx, a.ID, a.Token, t2); !errors.Is(err, ErrBudget) {
		t.Fatal("time budget not enforced")
	}
	if _, _, err = s.BeginOperation(ctx, a.ID, a.Token, "tool.final", "tool-final", "tool", digest("request")); !errors.Is(err, ErrBudget) {
		t.Fatal("side effect after execution budget exhausted")
	}
	if err = s.FinishAttempt(ctx, a.ID, a.Token, proofTest(a), "failed"); err != nil {
		t.Fatal(err)
	}
}

func TestPostgresQueuedCancelAndEpochGuard(t *testing.T) {
	ctx, s := dbStore(t)
	r := submitTest(t, ctx, s, "cancel")
	if err := s.CancelQueued(ctx, "alice", r.ID); err != nil {
		t.Fatal(err)
	}
	if err := s.CancelQueued(ctx, "alice", r.ID); err != nil {
		t.Fatal(err)
	}
	if _, err := s.Claim(ctx); !errors.Is(err, ErrNoWork) {
		t.Fatal("cancelled run scheduled")
	}
	next := submitTest(t, ctx, s, "epoch")
	a := startTest(t, ctx, s)
	if err := s.CancelQueued(ctx, "alice", next.ID); !errors.Is(err, ErrConflict) {
		t.Fatal("running cancel disguised as completed")
	}
	if _, err := s.pool.Exec(ctx, `UPDATE app.runs SET epoch=epoch+1 WHERE id=$1`, next.ID); err != nil {
		t.Fatal(err)
	}
	if _, err := s.Authorize(ctx, a.ID, a.Token); !errors.Is(err, ErrUnauthorized) {
		t.Fatal("stale epoch authorized")
	}
}

func TestPostgresCreationIntentRecoveryAndIsolation(t *testing.T) {
	ctx, s := dbStore(t)
	submitTest(t, ctx, s, "intent")
	a, err := s.Claim(ctx)
	if err != nil {
		t.Fatal(err)
	}
	if err = s.ReconcileWorker(ctx, a.ID, "arbitrary", "sha256:arbitrary", "cid"); !errors.Is(err, ErrConflict) {
		t.Fatal("worker without create intent adopted")
	}
	name, image := "finrun-"+a.ID, "sha256:"+digest("worker-image")
	if err = s.PrepareWorker(ctx, a.ID, a.Token, name, image); err != nil {
		t.Fatal(err)
	}
	if err = s.ReconcileWorker(ctx, a.ID, name, "sha256:wrong", "cid"); !errors.Is(err, ErrConflict) {
		t.Fatal("mismatched image adopted")
	}
	if err = s.ReconcileWorker(ctx, a.ID, name, image, "cid"); err != nil {
		t.Fatal(err)
	}
	if err = s.ReconcileWorker(ctx, a.ID, name, image, "other-cid"); !errors.Is(err, ErrConflict) {
		t.Fatal("recorded Docker ID changed")
	}
	a.WorkerID = "cid"
	if err = s.RecoverAttempt(ctx, a.ID, proofTest(a)); err != nil {
		t.Fatal(err)
	}
	other, err := New(s.pool, "other-deployment")
	if err != nil {
		t.Fatal(err)
	}
	if _, err = other.Get(ctx, "alice", a.RunID); !errors.Is(err, ErrNotFound) {
		t.Fatal("deployment task leaked")
	}
	if _, err = other.Authorize(ctx, a.ID, a.Token); !errors.Is(err, ErrUnauthorized) {
		t.Fatal("cross-deployment attempt authorized")
	}
}

func TestPostgresExchangeHintPersistsAndGuardsIdempotency(t *testing.T) {
	ctx, s := dbStore(t)
	r, fresh, err := s.SubmitWithHint(ctx, "alice", "qualified", "600519", "online", "SH")
	if err != nil || !fresh || r.ExchangeHint != "SH" {
		t.Fatal("exchange constraint not stored")
	}
	r2, fresh, err := s.SubmitWithHint(ctx, "alice", "qualified", "600519", "online", "SH")
	if err != nil || fresh || r2.ID != r.ID || r2.ExchangeHint != "SH" {
		t.Fatal("qualified idempotent replay failed")
	}
	for _, hint := range []string{"SZ", ""} {
		if _, _, err = s.SubmitWithHint(ctx, "alice", "qualified", "600519", "online", hint); !errors.Is(err, ErrConflict) {
			t.Fatal("changed exchange constraint reused request key")
		}
	}
	for _, hint := range []string{"HK", "sh", "SH;DROP"} {
		if _, _, err = s.SubmitWithHint(ctx, "alice", "invalid", "600519", "online", hint); !errors.Is(err, ErrInvalid) {
			t.Fatal("invalid exchange constraint accepted")
		}
	}
	if _, _, err = s.Submit(ctx, "alice", "unqualified", "000858", "online"); err != nil {
		t.Fatal(err)
	}
	if _, fresh, err = s.SubmitWithHint(ctx, "alice", "unqualified", "000858", "online", ""); err != nil || fresh {
		t.Fatal("pre-hint unqualified idempotency changed")
	}
	// Conflicting hints are retained for the source adapter to reject; the ledger
	// must not silently erase them based on a code-prefix guess.
	wrong, _, err := s.SubmitWithHint(ctx, "alice", "mismatch", "000858", "online", "SH")
	if err != nil || wrong.ExchangeHint != "SH" {
		t.Fatal("user exchange constraint silently erased")
	}
}
