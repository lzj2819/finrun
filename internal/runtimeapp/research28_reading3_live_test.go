package runtimeapp

// Explicitly approved opt-in acceptance. Never enable this in ordinary tests.
// Persistent DB + fixed request keys preserve the three-run/eighteen-send cap
// even when the runner or Go process is restarted. No financial-source fetch.
import (
	"archive/zip"
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"finrun/internal/artifacts"
	"finrun/internal/history"
	"finrun/internal/sandbox"
	"finrun/internal/taskstore"
	"finrun/internal/worker"
	"github.com/jackc/pgx/v5/pgxpool"
	"github.com/moby/moby/client"
)

func TestResearchV28Reading3ApprovedLive(t *testing.T) {
	if os.Getenv("FINRUN_A28_READING3_APPROVED_LIVE") != "agent-a28-reading3-live-20261026" {
		t.Skip("No explicit live A1 approval bound")
	}
	// A marker alone is insufficient: bind image, data review and immutable approval.
	rawApproval, err := os.ReadFile(filepath.Join("..", "..", taskstore.Research28Reading3LiveApproval))
	if err != nil {
		t.Fatal("2.8 approval missing")
	}
	var approval struct {
		Approved        bool   `json:"approved"`
		Scope           string `json:"scope"`
		Review          string `json:"review"`
		ReviewHash      string `json:"review_sha256"`
		Endpoint        string `json:"endpoint"`
		Model           string `json:"model"`
		Image           string `json:"image_id"`
		MaxRuns         int    `json:"max_runs"`
		MaxSends        int    `json:"max_sends_reserved"`
		MaxOutputTokens int    `json:"max_output_tokens"`
	}
	if json.Unmarshal(rawApproval, &approval) != nil || !approval.Approved || approval.Scope != taskstore.Research28Reading3LiveValidationScope || approval.Endpoint != "https://api.deepseek.com/chat/completions" || approval.Model != "deepseek-flash" || approval.Image != os.Getenv("FINRUN_A1_IMAGE") || approval.MaxRuns != 3 || approval.MaxSends != 18 || approval.MaxOutputTokens != 393216 {
		t.Fatal("2.8 approval mismatch")
	}
	reviewBytes, err := os.ReadFile(filepath.Join("..", "..", approval.Review))
	reviewHash := sha256.Sum256(reviewBytes)
	if err != nil || hex.EncodeToString(reviewHash[:]) != approval.ReviewHash {
		t.Fatal("2.8 review changed")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 32*time.Minute)
	defer cancel()
	pool, err := pgxpool.New(ctx, os.Getenv("FINRUN_TEST_DSN"))
	if err != nil {
		t.Fatal("private PG configuration invalid")
	}
	defer pool.Close()
	tasks, err := taskstore.New(pool, "agent-a28-reading3-live-20261026")
	if err != nil {
		t.Fatal(err)
	}
	if err = tasks.Migrate(ctx); err != nil {
		t.Fatal(err)
	}
	files, err := artifacts.New(os.Getenv("FINRUN_A1_ARTIFACTS"))
	if err != nil {
		t.Fatal(err)
	}
	image, network := os.Getenv("FINRUN_A1_IMAGE"), os.Getenv("FINRUN_A1_NETWORK")
	engine, err := client.New(client.WithHost(os.Getenv("FINRUN_A1_DOCKER_HOST")))
	if err != nil {
		t.Fatal("Docker unavailable")
	}
	defer engine.Close()
	workers, err := worker.New(engine, worker.Config{Image: image, DeploymentID: "agent-a28-reading3-live-20261026", NetworkMode: network, AgentEnabled: true})
	if err != nil {
		t.Fatal(err)
	}
	tools, err := sandbox.New(engine, image)
	if err != nil {
		t.Fatal(err)
	}
	listener, err := net.Listen("tcp", "0.0.0.0:0")
	if err != nil {
		t.Fatal(err)
	}
	port := listener.Addr().(*net.TCPAddr).Port
	cfg := Config{Deployment: "agent-a28-reading3-live-20261026", AgentEnabled: true, HistoryEnabled: true, ResearchV28Enabled: true, HistoryLiveValidation: true, ResearchV28LiveApproval: taskstore.Research28Reading3LiveApproval,
		WorkerImage: image, HistoryWorkerImage: image, ToolImage: image, ModelMode: "live", ModelName: "deepseek-flash", ModelKey: os.Getenv("DEEPSEEK_API_KEY"),
		CheckpointDSN: os.Getenv("FINRUN_A1_CP_DSN"), WorkerURL: fmt.Sprintf("http://host.docker.internal:%d", port), Origin: fmt.Sprintf("http://127.0.0.1:%d", port),
		DataURL: "http://127.0.0.1:1", UserAToken: strings.Repeat("a", 40), UserBToken: strings.Repeat("b", 40), ModelProxy: os.Getenv("FINRUN_A1_MODEL_PROXY")}
	if cfg.ModelKey == "" {
		t.Fatal("approved model key not configured")
	}
	r, err := New(cfg, pool, tasks, files, workers, tools)
	if err != nil {
		t.Fatal(err)
	}
	handler, err := r.Handler(ctx)
	if err != nil {
		t.Fatal(err)
	}
	server := httptest.NewUnstartedServer(handler)
	server.Listener.Close()
	server.Listener = listener
	server.Start()
	defer server.Close()
	if err = r.reconcile(ctx); err != nil {
		t.Fatal("prior run reconciliation is not safe", err)
	}
	r.ready = true
	defer func() { cancel(); r.wg.Wait() }()
	store := controlStore{apiStore: apiStore{tasks: tasks, files: files}, runtime: r}
	for _, market := range []string{"CN", "HK", "US"} {
		raw, err := os.ReadFile(filepath.Join(os.Getenv("FINRUN_A1_FIXTURES"), market+".json"))
		if err != nil {
			t.Fatal(err)
		}
		input, err := decodeHistoryObject(raw)
		if err != nil {
			t.Fatal(err)
		}
		raw, err = history.Canonical(input)
		if err != nil {
			t.Fatal(err)
		}
		c := input["company"].(map[string]any)
		code := str(c, "code")
		if market == "CN" {
			code += ".SH"
		}
		// Submit with a stable owner/key. A restart reuses the original run, not budget.
		run, created, err := tasks.SubmitHistory(ctx, "approved-a28-reading3-owner", "approved-a28-reading3-"+market, "history_research", taskstore.HistoryRequest{Market: market, Code: code})
		if err != nil {
			t.Fatal("frozen run admission failed", err)
		}
		if created || run.Status == "queued" {
			a, e := tasks.Claim(ctx)
			if e != nil || a.RunID != run.ID {
				t.Fatal("durable run could not be claimed", e)
			}
			var ref artifacts.Ref
			ref, err = r.historyFiles.Put(raw)
			if err == nil {
				err = tasks.RegisterArtifacts(ctx, a.ID, a.Token, []taskstore.Artifact{{SHA256: ref.SHA256, Size: ref.Size, Kind: "approved_frozen_input"}})
			}
			if err == nil {
				_, err = pool.Exec(ctx, `UPDATE app.runs SET snapshot_ref=$2 WHERE id=$1`, run.ID, ref.SHA256)
			}
			if err != nil {
				t.Fatal("frozen input registration failed", err)
			}
			token := a.Token
			a, err = tasks.Authorize(ctx, a.ID, token)
			if err != nil {
				t.Fatal(err)
			}
			a.Token = token
			runCtx, stop := context.WithCancel(ctx)
			x := &activeAttempt{a: a, ctx: runCtx, cancel: stop}
			r.mu.Lock()
			r.active = x
			r.mu.Unlock()
			r.wg.Add(1)
			go r.execute(x)
		}
		if err != nil {
			t.Fatal("frozen run admission failed", err)
		}
		var last string
		for {
			current, e := tasks.Get(ctx, run.OwnerID, run.ID)
			if e != nil {
				t.Fatal(e)
			}
			run = current
			status := fmt.Sprintf("%s/%d", run.Status, run.ModelBudgetUsed)
			if status != last {
				t.Logf("%s run %s %s", market, run.ID, status)
				last = status
			}
			if run.Status == "succeeded" || run.Status == "failed" || run.Status == "cancelled" || run.Status == "interrupted" {
				break
			}
			select {
			case <-ctx.Done():
				t.Fatal("live validation active-time limit reached")
			case <-time.After(300 * time.Millisecond):
			}
		}
		detail, e := store.GetHistoryResearch(ctx, run.OwnerID, run.ID)
		if e != nil {
			t.Fatal(e)
		}
		evidence, _ := json.MarshalIndent(detail, "", "  ")
		if e = os.WriteFile(filepath.Join(os.Getenv("FINRUN_A1_OUTPUT"), market+"-detail.json"), evidence, 0600); e != nil {
			t.Fatal(e)
		}
		if run.Status != "succeeded" {
			t.Errorf("%s live validation ended %s after %d charged reservations; code %s", market, run.Status, run.ModelBudgetUsed, detail.ErrorCode)
			// A shared provider/transport failure should not consume the other markets.
			if strings.Contains(detail.ErrorCode, "MODEL_") && !strings.Contains(detail.ErrorCode, "CORRECTION") {
				break
			}
			continue
		}
		for _, format := range []string{"json", "markdown", "bundle"} {
			artifact, e := store.HistoryResearchReport(ctx, run.OwnerID, run.ID, format)
			if e != nil {
				t.Fatal(e)
			}
			if format == "json" {
				var body map[string]any
				if json.Unmarshal(artifact.Data, &body) != nil {
					t.Fatal("invalid report JSON")
				}
				reading, ok := body["reading"].(map[string]any)
				if !ok || str(reading, "schema_version") != "research-reading.3.0" || body["formal_report"] != true {
					t.Fatal("requires formal reading3 report")
				}
			}
			extension := format
			if format == "bundle" {
				extension = "zip"
				z, err := zip.NewReader(bytes.NewReader(artifact.Data), int64(len(artifact.Data)))
				if err != nil {
					t.Fatal("invalid actual ZIP", err)
				}
				md, err := store.HistoryResearchReport(ctx, run.OwnerID, run.ID, "markdown")
				if err != nil {
					t.Fatal(err)
				}
				foundMD := false
				for _, entry := range z.File {
					f, err := entry.Open()
					if err != nil {
						t.Fatal(err)
					}
					raw, err := io.ReadAll(f)
					f.Close()
					if err != nil {
						t.Fatal(err)
					}
					if entry.Name == "report.md" {
						foundMD = true
						if !bytes.Equal(raw, md.Data) {
							t.Fatal("ZIP Markdown mismatch")
						}
					} else if !strings.HasSuffix(entry.Name, ".svg") {
						t.Fatal("unexpected reader ZIP entry")
					}
				}
				if !foundMD {
					t.Fatal("ZIP lacks report.md")
				}
				if _, err := store.HistoryResearchReport(ctx, "foreign-owner", run.ID, "bundle"); err == nil {
					t.Fatal("foreign-owner bundle exposed")
				}
			}
			if e = os.WriteFile(filepath.Join(os.Getenv("FINRUN_A1_OUTPUT"), market+"-report."+extension), artifact.Data, 0600); e != nil {
				t.Fatal(e)
			}
		}
		cp, e := r.inspectCheckpoint(ctx, run)
		if e != nil || cp["phase"] != "done" {
			t.Fatal("published checkpoint is not done", e)
		}
		if e = r.workersForRun(run).CheckRunQuiescent(ctx, run.ID); e != nil {
			t.Fatal("run resources remain", e)
		}
	}
	var sends, runs int
	if err = pool.QueryRow(ctx, `SELECT sends_reserved,(SELECT count(*) FROM app.history_live_validation_runs WHERE scope=$1) FROM app.history_live_validation_budget WHERE scope=$1 AND approval_ref=$2`, taskstore.Research28Reading3LiveValidationScope, taskstore.Research28Reading3LiveApproval).Scan(&sends, &runs); err != nil {
		t.Fatal(err)
	}
	if sends > 18 || runs > 3 {
		t.Fatal("approved budget exceeded")
	}
	t.Logf("LIVE_BUDGET runs=%d sends_reserved=%d", runs, sends)
}
