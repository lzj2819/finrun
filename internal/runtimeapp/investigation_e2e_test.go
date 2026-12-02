package runtimeapp

// Opt-in：真实 Linux Worker/tools + 真实 PostgreSQL；仅合成冻结输入和 Mock。

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"finrun/internal/artifacts"
	"finrun/internal/sandbox"
	"finrun/internal/taskstore"
	"finrun/internal/worker"
	"github.com/moby/moby/client"
)

func TestInvestigationRealContainerFlow(t *testing.T) {
	image, network, cp := os.Getenv("FINRUN_A1_IMAGE"), os.Getenv("FINRUN_A1_NETWORK"), os.Getenv("FINRUN_A1_CP_DSN")
	if image == "" || network == "" || cp == "" {
		t.Skip("investigation isolated Docker/PG environment is not configured")
	}
	for _, mode := range []string{"normal", "pause", "unknown"} {
		t.Run(mode, func(t *testing.T) {
			ctx, r, old := regressionRuntime(t)
			if err := r.tasks.FinishAttempt(ctx, old.ID, old.Token, taskstore.ExitProof{ContainerID: "regression-worker-no-container", WorkerExited: true, WorkerRemoved: true, ExitedAt: time.Now().UTC(), ExitCode: 1}, "failed"); err != nil {
				t.Fatal(err)
			}
			r.active = nil
			engine, err := client.New(client.WithHost(os.Getenv("FINRUN_A1_DOCKER_HOST")))
			if err != nil {
				t.Fatal(err)
			}
			defer engine.Close()
			r.historyFiles, err = r.files.History()
			if err != nil {
				t.Fatal(err)
			}
			workers, err := worker.New(engine, worker.Config{Image: image, DeploymentID: r.cfg.Deployment, NetworkMode: network, AgentEnabled: true})
			if err != nil {
				t.Fatal(err)
			}
			tools, err := sandbox.New(engine, image)
			if err != nil {
				t.Fatal(err)
			}
			r.tools, err = tools.WithHistory(image)
			if err != nil {
				t.Fatal(err)
			}
			r.workers, r.historyWorkers = workers, workers
			r.cfg.AgentEnabled, r.cfg.HistoryEnabled, r.cfg.InvestigationEnabled = true, true, true
			r.cfg.WorkerImage, r.cfg.HistoryWorkerImage, r.cfg.ToolImage = image, image, image
			r.cfg.ModelMode, r.cfg.ModelName, r.cfg.ModelKey, r.cfg.CheckpointDSN = "mock", "deepseek-flash", "controlled-not-real-key", cp
			r.ready = true
			listener, err := net.Listen("tcp", "0.0.0.0:0")
			if err != nil {
				t.Fatal(err)
			}
			port := listener.Addr().(*net.TCPAddr).Port
			r.cfg.WorkerURL = fmt.Sprintf("http://host.docker.internal:%d", port)
			r.cfg.Origin = fmt.Sprintf("http://127.0.0.1:%d", port)
			handler, err := r.Handler(ctx)
			if err != nil {
				t.Fatal(err)
			}
			var intercepted atomic.Bool
			server := httptest.NewUnstartedServer(http.HandlerFunc(func(w http.ResponseWriter, q *http.Request) {
				if strings.Contains(q.URL.Path, "/actions/") {
					if strings.HasSuffix(q.URL.Path, "/model_finish") && mode == "unknown" && intercepted.CompareAndSwap(false, true) {
						http.Error(w, "CONTROLLED_CALLBACK_LOSS", 422)
						return
					}
					if strings.HasSuffix(q.URL.Path, "/permit") && mode == "pause" {
						rawBody, _ := io.ReadAll(q.Body)
						q.Body = io.NopCloser(bytes.NewReader(rawBody))
						var body map[string]any
						if json.Unmarshal(rawBody, &body) == nil && body["step_id"] == "i_analyst_1" && intercepted.CompareAndSwap(false, true) {
							a := r.active.a
							if _, e := r.tasks.RequestPause(q.Context(), a.Run.OwnerID, a.RunID); e != nil {
								http.Error(w, "CONTROLLED_CONTROL_FAILED", 500)
								return
							}
						}
					}
				}
				handler.ServeHTTP(w, q)
			}))
			server.Listener.Close()
			server.Listener = listener
			server.Start()
			defer server.Close()
			fixture := os.Getenv("FINRUN_INVESTIGATION_FIXTURE")
			if fixture == "" {
				fixture = filepath.Join("..", "..", "contracts", "fixtures", "investigation_canary_input.json")
			}
			raw, err := os.ReadFile(fixture)
			if err != nil {
				t.Fatal(err)
			}
			run, err := r.SubmitInvestigationCanary(ctx, old.Run.OwnerID, "investigation-e2e-"+mode, raw)
			if err != nil {
				t.Fatal(err)
			}
			execute := func() {
				a, err := r.tasks.Claim(ctx)
				if err != nil {
					t.Fatal(err)
				}
				runCtx, cancel := context.WithCancel(ctx)
				x := &activeAttempt{a: a, ctx: runCtx, cancel: cancel}
				r.active = x
				r.wg.Add(1)
				r.execute(x)
			}
			execute()
			current, err := r.tasks.Get(ctx, run.OwnerID, run.ID)
			if err != nil {
				t.Fatal(err)
			}
			store := controlStore{apiStore: apiStore{tasks: r.tasks, files: r.files}, runtime: r}
			if mode == "pause" {
				if current.Status != "paused" || current.ModelBudgetUsed != 1 {
					t.Fatalf("pause boundary failed: %s sends=%d", current.Status, current.ModelBudgetUsed)
				}
				checkpoint, err := r.inspectCheckpoint(ctx, current)
				if err != nil || checkpoint["compatible"] != true || checkpoint["phase"] != "analyst" {
					t.Fatal("real PG checkpoint", checkpoint, err)
				}
				if _, _, err = store.HistoryResearchControl(ctx, current.OwnerID, current.ID, "resume", ""); err != nil {
					t.Fatal("owner-scoped resume", err)
				}
				execute()
				current, err = r.tasks.Get(ctx, run.OwnerID, run.ID)
				if err != nil {
					t.Fatal(err)
				}
			}
			if mode == "unknown" {
				if current.ModelBudgetUsed != 1 || current.ReportRef != "" || current.RecoveryBlockReason == "" {
					t.Fatalf("unknown model outcome was not retained: %+v", current)
				}
				if _, _, err = r.tasks.Resume(ctx, current.OwnerID, current.ID, r.versionsForRun(current)); err == nil {
					t.Fatal("unknown model result resumed and could be resent")
				}
				child, created, err := r.tasks.RetryHistory(ctx, current.OwnerID, current.ID, "investigation-e2e-unknown-retry")
				if err != nil || !created || child.ModelBudgetLimit != 5 || child.ModelBudgetUsed != 0 || child.FrozenInputRef != current.SnapshotRef {
					t.Fatal("fresh frozen retry", child, err)
				}
				execute()
				current, err = r.tasks.Get(ctx, child.OwnerID, child.ID)
				if err != nil {
					t.Fatal(err)
				}
			}
			if current.Status != "succeeded" || current.ModelBudgetUsed != 3 || current.ModelBudgetLimit != 5 {
				var terminalCode string
				_ = r.pool.QueryRow(ctx, `SELECT coalesce(exit_proof->>'error_code','') FROM app.attempts WHERE run_id=$1 ORDER BY epoch DESC LIMIT 1`, current.ID).Scan(&terminalCode)
				t.Logf("terminal error code: %s", terminalCode)
				var exitRef string
				var exitSize int
				if r.pool.QueryRow(ctx, `SELECT sha256,size_bytes FROM app.artifacts WHERE run_id=$1 AND kind='worker_exit' LIMIT 1`, current.ID).Scan(&exitRef, &exitSize) == nil {
					if exitRaw, readErr := r.historyFiles.Get(artifacts.Ref{SHA256: exitRef, Size: exitSize}); readErr == nil {
						var exitView map[string]any
						if json.Unmarshal(exitRaw, &exitView) == nil {
							t.Logf("worker exit evidence: %+v", exitView)
						}
					}
				}
				t.Fatalf("workflow failed: status=%s sends=%d", current.Status, current.ModelBudgetUsed)
			}
			report, err := store.HistoryResearchReport(ctx, current.OwnerID, current.ID, "json")
			if err != nil {
				t.Fatal(err)
			}
			var body map[string]any
			if json.Unmarshal(report.Data, &body) != nil || body["formal_report"] != true || body["schema_version"] != "investigation-report.1" || body["reading"].(map[string]any)["schema_version"] != investigationReading {
				t.Fatal("report not formally published with independent reading")
			}
			if _, err = store.HistoryResearchReport(ctx, "foreign", current.ID, "json"); err == nil {
				t.Fatal("foreign owner report access")
			}
			for _, format := range []string{"markdown", "bundle"} {
				artifact, err := store.HistoryResearchReport(ctx, current.OwnerID, current.ID, format)
				if err != nil || len(artifact.Data) == 0 {
					t.Fatal(format, err)
				}
			}
			checkpoint, err := r.inspectCheckpoint(ctx, current)
			if err != nil || checkpoint["phase"] != "done" || checkpoint["compatible"] != true {
				t.Fatal("final checkpoint", checkpoint, err)
			}
			if err = workers.CheckRunQuiescent(ctx, current.ID); err != nil {
				t.Fatal("resources remain", err)
			}
			if output := os.Getenv("FINRUN_A1_OUTPUT"); output != "" {
				if err = os.WriteFile(filepath.Join(output, "investigation-"+mode+"-report.json"), report.Data, 0600); err != nil {
					t.Fatal(err)
				}
			}
			t.Logf("verified %s: real Docker/PG, 5-send ceiling, independent report and quiescent resources", mode)
		})
	}
}
