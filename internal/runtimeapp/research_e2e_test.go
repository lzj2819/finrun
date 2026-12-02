package runtimeapp

// Opt-in only: real Linux Worker/tools + real PostgreSQL checkpoint saver.
// The runner supplies isolated resources and explicitly synthetic frozen inputs.
import (
	"context"
	"encoding/json"
	"fmt"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"finrun/internal/history"
	"finrun/internal/sandbox"
	"finrun/internal/taskstore"
	"finrun/internal/worker"
	"github.com/moby/moby/api/types/mount"
	"github.com/moby/moby/client"
)

func TestResearchV2RealContainerFlow(t *testing.T) {
	testResearchRealContainerFlow(t, false, false, false)
}

func TestResearchV21RealContainerFlow(t *testing.T) {
	testResearchRealContainerFlow(t, true, false, false)
}

func TestResearchV22RealContainerFlow(t *testing.T) {
	testResearchRealContainerFlow(t, false, true, false)
}

func TestResearchV23RealContainerFlow(t *testing.T) {
	testResearchRealContainerFlow(t, false, false, true)
}

func TestResearchV24RealContainerFlow(t *testing.T) {
	testResearchRealContainerFlow(t, false, false, false, true)
}

type localResearchProviderEngine struct {
	*client.Client
	script   string
	scenario string
}

func (e localResearchProviderEngine) ContainerCreate(ctx context.Context, options client.ContainerCreateOptions) (client.ContainerCreateResult, error) {
	if strings.Join(options.Config.Entrypoint, " ") == "python -m finrun_agent.research_v28" && len(options.Config.Cmd) == 0 {
		options.Config.Entrypoint = []string{"python", "/tmp/research28_local_provider.py"}
		options.Config.Env = append(options.Config.Env, "FINRUN_LOCAL_PROVIDER_SCENARIO="+e.scenario)
		options.HostConfig.Mounts = append(options.HostConfig.Mounts, mount.Mount{Type: mount.TypeBind, Source: e.script, Target: "/tmp/research28_local_provider.py", ReadOnly: true})
	}
	return e.Client.ContainerCreate(ctx, options)
}
func testResearchRealContainerFlow(t *testing.T, v21, v22, v23 bool, versions24 ...bool) {
	v24 := len(versions24) >= 1 && versions24[0]
	v25 := len(versions24) >= 2 && versions24[1]
	v26 := len(versions24) >= 3 && versions24[2]
	v27 := len(versions24) >= 4 && versions24[3]
	v28 := len(versions24) >= 5 && versions24[4]
	image, network, cp := os.Getenv("FINRUN_A1_IMAGE"), os.Getenv("FINRUN_A1_NETWORK"), os.Getenv("FINRUN_A1_CP_DSN")
	if image == "" || network == "" || cp == "" {
		t.Skip("A1 isolated Docker/PG environment is not configured")
	}
	modes := []string{"CN-pause", "HK", "US", "CN-unknown", "CN-cancel"}
	liveGate := len(versions24) >= 6 && versions24[5]
	if liveGate {
		modes = []string{"CN-live-validation", "CN-live-recovery", "CN-live-production", "CN-live-unapproved", "CN-live-reading3", "HK-live-repair", "US-live-repair", "CN-live-oversized", "CN-live-no-feedback"}
	}
	for _, mode := range modes {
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
			var workerEngine worker.Engine = engine
			if liveGate {
				script, err := filepath.Abs(filepath.Join("..", "..", "scripts", "research28_local_provider.py"))
				if err != nil {
					t.Fatal(err)
				}
				scenario := ""
				if strings.HasSuffix(mode, "-repair") {
					scenario = "repair"
				}
				if strings.HasSuffix(mode, "-oversized") {
					scenario = "oversized"
				}
				if strings.HasSuffix(mode, "-no-feedback") {
					scenario = "no-feedback"
				}
				workerEngine = localResearchProviderEngine{engine, script, scenario}
			}
			workers, err := worker.New(workerEngine, worker.Config{Image: image, DeploymentID: r.cfg.Deployment, NetworkMode: network, AgentEnabled: true})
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
			r.cfg.AgentEnabled, r.cfg.HistoryEnabled, r.cfg.ResearchV2Enabled = true, true, true
			r.cfg.ResearchV21Enabled = v21
			r.cfg.ResearchV22Enabled = v22
			r.cfg.ResearchV23Enabled = v23
			r.cfg.ResearchV24Enabled = v24
			r.cfg.ResearchV25Enabled = v25
			r.cfg.ResearchV26Enabled = v26
			r.cfg.ResearchV27Enabled = v27
			r.cfg.ResearchV28Enabled = v28
			r.cfg.WorkerImage, r.cfg.HistoryWorkerImage, r.cfg.ToolImage = image, image, image
			r.cfg.ModelMode, r.cfg.ModelName, r.cfg.ModelKey, r.cfg.CheckpointDSN = "mock", "deepseek-flash", "controlled-not-real-key", cp
			if liveGate {
				r.cfg.ModelMode = "live"
				if mode == "CN-live-production" {
					r.cfg.ResearchV28ProductionApproved = true
				} else {
					r.cfg.HistoryLiveValidation = true
					if mode == "CN-live-recovery" {
						r.cfg.ResearchV28LiveApproval = taskstore.Research28RecoveryLiveApproval
					}
					if mode == "CN-live-reading3" || strings.HasSuffix(mode, "-repair") || strings.HasSuffix(mode, "-oversized") || strings.HasSuffix(mode, "-no-feedback") {
						r.cfg.ResearchV28LiveApproval = taskstore.Research28Reading3LiveApproval
					}
					if mode == "CN-live-validation" {
						r.cfg.ResearchV28LiveApproval = taskstore.Research28LiveApproval
					}
				}
				t.Cleanup(func() {
					r.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_runs WHERE scope=$1`, taskstore.Research28Reading3LiveValidationScope)
					r.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_budget WHERE scope=$1`, taskstore.Research28Reading3LiveValidationScope)
					r.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_runs WHERE scope=$1`, taskstore.Research28RecoveryLiveValidationScope)
					r.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_budget WHERE scope=$1`, taskstore.Research28RecoveryLiveValidationScope)
					r.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_runs WHERE scope=$1`, taskstore.Research28LiveValidationScope)
					r.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_budget WHERE scope=$1`, taskstore.Research28LiveValidationScope)
				})
			}
			r.cfg.UserAToken, r.cfg.UserBToken = strings.Repeat("a", 40), strings.Repeat("b", 40)
			r.cfg.DataURL = "http://127.0.0.1:1" // A fetch attempt fails, never contacts a source.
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
					if strings.HasSuffix(q.URL.Path, "/model_finish") && mode == "CN-unknown" && intercepted.CompareAndSwap(false, true) {
						http.Error(w, "CONTROLLED_CALLBACK_LOSS", 422)
						return
					}
					if strings.HasSuffix(q.URL.Path, "/permit") && (mode == "CN-pause" || mode == "CN-cancel") {
						// A completed planner reservation is a deterministic boundary before Analyst.
						a := r.active.a
						current, e := r.tasks.Get(q.Context(), a.Run.OwnerID, a.RunID)
						if e == nil && current.ModelBudgetUsed >= 1 && intercepted.CompareAndSwap(false, true) {
							if mode == "CN-pause" {
								_, e = r.tasks.RequestPause(q.Context(), a.Run.OwnerID, a.RunID)
							} else {
								_, e = r.tasks.RequestCancel(q.Context(), a.Run.OwnerID, a.RunID)
							}
							if e != nil {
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
			market := strings.Split(mode, "-")[0]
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
			company := input["company"].(map[string]any)
			code := str(company, "code")
			if market == "CN" {
				code += ".SH"
			}
			run, _, err := r.tasks.SubmitHistory(ctx, old.Run.OwnerID, "e2e-"+mode, "history_research", taskstore.HistoryRequest{Market: market, Code: code})
			if err != nil {
				t.Fatal(err)
			}
			a, err := r.tasks.Claim(ctx)
			if err != nil {
				t.Fatal(err)
			}
			ref, err := r.historyFiles.Put(raw)
			if err != nil {
				t.Fatal(err)
			}
			if err = r.tasks.RegisterArtifacts(ctx, a.ID, a.Token, []taskstore.Artifact{{SHA256: ref.SHA256, Size: ref.Size, Kind: "controlled_synthetic_input"}}); err != nil {
				t.Fatal(err)
			}
			if _, err = r.pool.Exec(ctx, `UPDATE app.runs SET snapshot_ref=$2 WHERE id=$1`, run.ID, ref.SHA256); err != nil {
				t.Fatal(err)
			}
			token := a.Token
			a, err = r.tasks.Authorize(ctx, a.ID, token)
			if err != nil {
				t.Fatal(err)
			}
			a.Token = token
			execute := func(a taskstore.Attempt) {
				runCtx, cancel := context.WithCancel(ctx)
				x := &activeAttempt{a: a, ctx: runCtx, cancel: cancel}
				r.active = x
				r.wg.Add(1)
				r.execute(x)
			}
			execute(a)
			current, err := r.tasks.Get(ctx, run.OwnerID, run.ID)
			if err != nil {
				t.Fatal(err)
			}
			if liveGate {
				store := controlStore{apiStore: apiStore{tasks: r.tasks, files: r.files}, runtime: r}
				detail, detailErr := store.GetHistoryResearch(ctx, current.OwnerID, current.ID)
				if detailErr != nil {
					t.Fatal("live-mode evidence detail", detailErr)
				}
				raw, marshalErr := json.MarshalIndent(detail, "", "  ")
				if marshalErr != nil {
					t.Fatal(marshalErr)
				}
				if writeErr := os.WriteFile(filepath.Join(os.Getenv("FINRUN_A1_OUTPUT"), mode+"-detail.json"), raw, 0600); writeErr != nil {
					t.Fatal(writeErr)
				}
				t.Logf("local live evidence: status=%s reservations=%d terminal_code=%s", current.Status, current.ModelBudgetUsed, detail.ErrorCode)
				if mode == "CN-live-oversized" || mode == "CN-live-no-feedback" {
					if detail.ErrorCode != "RESEARCH_NODE_ATTEMPT_LIMIT" {
						t.Fatal("unexpected terminal code", detail.ErrorCode)
					}
					var recorded struct {
						Data struct {
							Trace struct {
								Steps []struct {
									Step     string `json:"step"`
									Code     string `json:"validation_code"`
									Accepted *bool  `json:"accepted"`
								} `json:"steps"`
							} `json:"trace"`
						} `json:"data"`
					}
					if json.Unmarshal(raw, &recorded) != nil {
						t.Fatal("invalid saved detail")
					}
					codes := []string{}
					for _, step := range recorded.Data.Trace.Steps {
						if step.Accepted != nil && !*step.Accepted {
							codes = append(codes, step.Step+":"+step.Code)
						}
					}
					second := "RESEARCH_TOOL_TOPIC_MISMATCH"
					if mode == "CN-live-oversized" {
						second = "RESEARCH_NODE_SCHEMA"
					}
					if strings.Join(codes, ",") != "r_accept_planner_1:RESEARCH_TOOL_TOPIC_MISMATCH,r_accept_planner_2:"+second {
						t.Fatal("wrong rejection trace", codes)
					}
				}
			}

			if mode == "CN-live-unapproved" {
				if current.Status != "failed" || current.ModelBudgetUsed != 0 || current.ReportRef != "" {
					t.Fatal("unapproved live escaped gate")
				}
				var n int
				if err = r.pool.QueryRow(ctx, `SELECT count(*) FROM app.operations WHERE run_id=$1 AND kind='model'`, current.ID).Scan(&n); err != nil || n != 0 {
					t.Fatal("unapproved model operation", err)
				}
				return
			}
			if mode == "CN-live-oversized" || mode == "CN-live-no-feedback" {
				if current.Status != "failed" || current.ModelBudgetUsed != 2 || current.ReportRef != "" {
					t.Fatalf("planner failure escaped: %s sends %d", current.Status, current.ModelBudgetUsed)
				}
				var sends, runs int
				if err = r.pool.QueryRow(ctx, `SELECT sends_reserved,(SELECT count(*) FROM app.history_live_validation_runs WHERE scope=$1) FROM app.history_live_validation_budget WHERE scope=$1`, taskstore.Research28Reading3LiveValidationScope).Scan(&sends, &runs); err != nil || sends != 2 || runs != 1 {
					t.Fatal("failed planner persistent budget", err)
				}
				t.Logf("verified %s: two local SDK replies, persistent sends=2, no report, no external requests", mode)
				return
			}

			if mode == "CN-unknown" || mode == "CN-cancel" {
				want := "failed"
				if mode == "CN-cancel" {
					want = "cancelled"
				}
				if current.Status != want || current.ModelBudgetUsed != 1 || current.ReportRef != "" {
					t.Fatalf("unsafe terminal: %s sends %d", current.Status, current.ModelBudgetUsed)
				}
				t.Logf("verified %s: one charged reservation, no report", mode)
				return
			}
			if mode == "CN-pause" {
				if current.Status != "paused" {
					t.Fatalf("pause failed: %s", current.Status)
				}
				cpView, err := r.inspectCheckpoint(ctx, current)
				if err != nil || cpView["compatible"] != true {
					t.Fatal("pause checkpoint incompatible", err)
				}
				// New attempt/context with the durable PG checkpoint, same original snapshot.
				if _, _, err = r.tasks.Resume(ctx, current.OwnerID, current.ID, r.versionsForRun(current)); err != nil {
					t.Fatal(err)
				}
				next, err := r.tasks.Claim(ctx)
				if err != nil {
					t.Fatal(err)
				}
				execute(next)
				current, err = r.tasks.Get(ctx, run.OwnerID, run.ID)
				if err != nil {
					t.Fatal(err)
				}
			}
			wantSends, wantSchema := 4, "history-report.2.0"
			if v21 {
				wantSends, wantSchema = 3, "history-report.2.1"
			}
			if v22 {
				wantSends, wantSchema = 3, "history-report.2.2"
			}
			if v23 {
				wantSends, wantSchema = 3, "history-report.2.3"
			}
			if v24 {
				wantSends, wantSchema = 3, "history-report.2.4"
			}
			if v28 {
				wantSends, wantSchema = 4, "history-report.2.8"
			}
			if v27 {
				wantSends, wantSchema = 3, "history-report.2.7"
			}
			if v26 {
				wantSends, wantSchema = 3, "history-report.2.6"
			}
			if v25 {
				wantSends, wantSchema = 3, "history-report.2.5"
			}
			if strings.HasSuffix(mode, "-repair") {
				wantSends = 4
			}
			if current.Status != "succeeded" || current.ModelBudgetUsed != wantSends || current.SnapshotRef != ref.SHA256 {
				t.Fatalf("workflow failed: %s sends %d", current.Status, current.ModelBudgetUsed)
			}
			if mode == "CN-live-validation" || mode == "CN-live-recovery" || mode == "CN-live-reading3" || strings.HasSuffix(mode, "-repair") {
				expectedScope := taskstore.Research28LiveValidationScope
				if mode == "CN-live-recovery" {
					expectedScope = taskstore.Research28RecoveryLiveValidationScope
				}
				if mode == "CN-live-reading3" || strings.HasSuffix(mode, "-repair") {
					expectedScope = taskstore.Research28Reading3LiveValidationScope
				}
				var sends, runs int
				var scope string
				if err = r.pool.QueryRow(ctx, `SELECT b.scope,b.sends_reserved,(SELECT count(*) FROM app.history_live_validation_runs vr WHERE vr.scope=b.scope) FROM app.history_live_validation_budget b WHERE b.scope=$1`, expectedScope).Scan(&scope, &sends, &runs); err != nil || scope != expectedScope || sends != wantSends || runs != 1 {
					t.Fatal("live-mode durable scope mismatch", err)
				}
				t.Logf("live-mode Planner/Analyst/Reviewer: %d local SDK stub replies, persistent scope accurate, external requests=0", wantSends)
			}
			store := controlStore{apiStore: apiStore{tasks: r.tasks, files: r.files}, runtime: r}
			report, err := store.HistoryResearchReport(ctx, current.OwnerID, current.ID, "json")
			if err != nil {
				t.Fatal(err)
			}
			var body map[string]any
			if json.Unmarshal(report.Data, &body) != nil || body["formal_report"] != true || body["schema_version"] != wantSchema {
				t.Fatal("report not formally published")
			}
			if _, err = store.HistoryResearchReport(ctx, "foreign", current.ID, "json"); err == nil {
				t.Fatal("foreign owner report access")
			}
			if v28 {
				reading, ok := body["reading"].(map[string]any)
				if !ok || str(reading, "schema_version") != "research-reading.5.0" {
					t.Fatal("requires current formal reading5")
				}
				packed, zipErr := store.HistoryResearchReport(ctx, current.OwnerID, current.ID, "bundle")
				if zipErr != nil || packed.ContentType != "application/zip" || len(packed.Data) == 0 {
					t.Fatal("reading bundle", zipErr)
				}
				if _, zipErr = store.HistoryResearchReport(ctx, "foreign", current.ID, "bundle"); zipErr == nil {
					t.Fatal("foreign reading bundle access")
				}
				if err = os.WriteFile(filepath.Join(os.Getenv("FINRUN_A1_OUTPUT"), mode+"-reading.zip"), packed.Data, 0600); err != nil {
					t.Fatal(err)
				}
			}
			checkpoint, err := r.inspectCheckpoint(ctx, current)
			if err != nil || checkpoint["phase"] != "done" || checkpoint["compatible"] != true {
				t.Fatal("final checkpoint", err)
			}
			if err = workers.CheckRunQuiescent(ctx, current.ID); err != nil {
				t.Fatal("resources remain", err)
			}
			// Preserve report evidence outside the owned ephemeral DB.
			out := filepath.Join(os.Getenv("FINRUN_A1_OUTPUT"), mode+"-report.json")
			if err = os.WriteFile(out, report.Data, 0600); err != nil {
				t.Fatal(err)
			}
			if _, err = store.HistoryResearchReport(ctx, current.OwnerID, current.ID, "markdown"); err != nil {
				t.Fatal(err)
			}
			t.Logf("verified %s: PG checkpoint, %d reservations, formal %s report and quiescent resources", mode, wantSends, wantSchema)
		})
	}
}

func TestResearchV25RealContainerFlow(t *testing.T) {
	testResearchRealContainerFlow(t, false, false, false, false, true)
}

func TestResearchV26RealContainerFlow(t *testing.T) {
	testResearchRealContainerFlow(t, false, false, false, false, false, true)
}

func TestResearchV27RealContainerFlow(t *testing.T) {
	testResearchRealContainerFlow(t, false, false, false, false, false, false, true)
}
