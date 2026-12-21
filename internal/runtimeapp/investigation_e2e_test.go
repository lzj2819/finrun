package runtimeapp

// Opt-in：真实 Linux Worker/tools + 真实 PostgreSQL；仅合成冻结输入和 Mock。

import (
	"archive/zip"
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
	"finrun/internal/taskapi"
	"finrun/internal/taskstore"
	"finrun/internal/worker"
	"github.com/moby/moby/client"
)

// The Linux/PG regression uses the real worker graph with deterministic
// local model responses. The same draft is returned after the one revision.
type unchangedRevisionInvestigationEngine struct{ *client.Client }

func (e unchangedRevisionInvestigationEngine) ContainerCreate(ctx context.Context, options client.ContainerCreateOptions) (client.ContainerCreateResult, error) {
	if strings.Join(options.Config.Entrypoint, " ") == "python -m finrun_agent.investigation_v1" && len(options.Config.Cmd) == 0 {
		options.Config.Entrypoint = []string{"python", "-c", `
import json
from finrun_agent.investigation_v1 import __main__ as worker

class UnchangedRevision(worker.MockModel):
    async def complete(self, request):
        response = await super().complete(request)
        data = worker.strict_json(request['messages'][1]['content'].split('INPUT_DATA\n', 1)[1].split('\nOUTPUT_SCHEMA\n', 1)[0].encode())
        value = json.loads(response['message']['content'])
        if data['node'] == 'analyst':
            kept = value['claims'][0]
            assert kept['claim_type'] == 'company_explanation'
            value['claims'].append(dict(kept, claim_type='observation',
                                        answered_aspect='profit_divergence',
                                        statement='现有片段还提供了一项待核实的观察。'))
        elif data['node'] == 'reviewer':
            ids = {claim['claim_id'] for claim in data['claims'] if claim['answered_aspect'] == 'profit_divergence'}
            for decision in value['decisions']:
                if decision['claim_id'] in ids:
                    decision.update(decision='revise', reason_code='unsupported_or_incomplete')
        response['message']['content'] = json.dumps(value, ensure_ascii=False)
        return response

worker.MockModel = UnchangedRevision
raise SystemExit(worker.main())
`}
	}
	return e.Client.ContainerCreate(ctx, options)
}

func TestInvestigationRealContainerFlow(t *testing.T) {
	image, network, cp := os.Getenv("FINRUN_A1_IMAGE"), os.Getenv("FINRUN_A1_NETWORK"), os.Getenv("FINRUN_A1_CP_DSN")
	if image == "" || network == "" || cp == "" {
		t.Skip("investigation isolated Docker/PG environment is not configured")
	}
	for _, mode := range []string{"normal", "pause", "unknown", "cashflow-CN", "cashflow-HK", "cashflow-US", "cashflow-US-revise-unchanged"} {
		t.Run(mode, func(t *testing.T) {
			anchored := strings.HasPrefix(mode, "cashflow-")
			unchangedRevision := mode == "cashflow-US-revise-unchanged"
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
			if unchangedRevision {
				workerEngine = unchangedRevisionInvestigationEngine{engine}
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
			if anchored {
				folder := os.Getenv("FINRUN_A1_FIXTURES")
				if folder == "" {
					t.Skip("report-bound investigation fixtures are not configured")
				}
				fixture = filepath.Join(folder, mode+".json")
				if unchangedRevision {
					fixture = filepath.Join(folder, "cashflow-US.json")
				}
			} else if fixture == "" {
				fixture = filepath.Join("..", "..", "contracts", "fixtures", "investigation_canary_input.json")
			}
			raw, err := os.ReadFile(fixture)
			if err != nil {
				t.Fatal(err)
			}
			store := controlStore{apiStore: apiStore{tasks: r.tasks, files: r.files}, runtime: r}
			key := "investigation-e2e-" + mode
			var runID, parentID string
			if anchored {
				parent := seedReportBoundInvestigation(t, ctx, r, old.Run.OwnerID, raw)
				parentID = parent.ID
				start, availability, err := store.StartInvestigation(ctx, parent.OwnerID, parent.ID,
					taskapi.InvestigationSubmit{QuestionID: taskapi.CashflowInvestigationQuestion, RequestKey: key})
				if err != nil || !start.Created || start.RunID == "" {
					t.Fatal("anchored report did not queue", availability, err)
				}
				runID = start.RunID
			} else {
				run, err := r.SubmitInvestigationCanary(ctx, old.Run.OwnerID, key, raw)
				if err != nil {
					t.Fatal(err)
				}
				runID = run.ID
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
			current, err := r.tasks.Get(ctx, old.Run.OwnerID, runID)
			if err != nil {
				t.Fatal(err)
			}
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
				current, err = r.tasks.Get(ctx, old.Run.OwnerID, runID)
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
			expectedSends := 3
			if unchangedRevision {
				expectedSends = 4
			}
			if current.Status != "succeeded" || current.ModelBudgetUsed != expectedSends || current.ModelBudgetLimit != 5 {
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
			if output := os.Getenv("FINRUN_A1_OUTPUT"); output != "" {
				if err = os.WriteFile(filepath.Join(output, "investigation-"+mode+"-report.json"), report.Data, 0600); err != nil {
					t.Fatal(err)
				}
			}
			var body map[string]any
			version, readingVersion := "investigation-report.1", investigationReading
			if anchored {
				version, readingVersion = "investigation-report.2", anchoredInvestigationReading
			}
			if err = json.Unmarshal(report.Data, &body); err != nil {
				t.Fatal("decode investigation report", err)
			}
			reading, _ := body["reading"].(map[string]any)
			if body["formal_report"] != true || body["schema_version"] != version || str(reading, "schema_version") != readingVersion {
				t.Fatal("report not formally published with independent reading")
			}
			if unchangedRevision {
				steps, _ := body["model_steps"].([]any)
				claims, _ := body["claims"].([]any)
				fallbacks, _ := body["review_fallbacks"].([]any)
				var aspect, reason string
				if len(claims) == 1 {
					claim, _ := claims[0].(map[string]any)
					aspect = str(claim, "answered_aspect")
				}
				if len(fallbacks) == 1 {
					fallback, _ := fallbacks[0].(map[string]any)
					reason = str(fallback, "reason")
				}
				if len(steps) != 4 || len(claims) != 1 || len(fallbacks) != 1 || aspect != "cashflow_change" || reason != "revision_budget_exhausted_reject" {
					t.Fatalf("unchanged revision report: model_steps=%d claims=%d kept_aspect=%q fallbacks=%d fallback_reason=%q",
						len(steps), len(claims), aspect, len(fallbacks), reason)
				}
			}
			if anchored {
				anchor, _ := body["report_anchor"].(map[string]any)
				question, _ := anchoredInvestigationQuestion(body)
				index, _ := body["evidence_index"].(map[string]any)
				if str(anchor, "parent_run_id") != parentID || str(question, "status") != "partially_answered" || len(index) == 0 || current.SourceMode != "sample" {
					t.Fatal("anchored report lost parent, evidence, partial coverage, or sample provenance", anchor, question, current.SourceMode)
				}
			}
			if _, err = store.HistoryResearchReport(ctx, "foreign", current.ID, "json"); err == nil {
				t.Fatal("foreign owner report access")
			}
			for _, format := range []string{"markdown", "bundle"} {
				artifact, err := store.HistoryResearchReport(ctx, current.OwnerID, current.ID, format)
				if err != nil || len(artifact.Data) == 0 {
					t.Fatal(format, err)
				}
				if anchored && format == "bundle" {
					zipped, err := zip.NewReader(bytes.NewReader(artifact.Data), int64(len(artifact.Data)))
					if err != nil || len(zipped.File) != 2 {
						t.Fatal("anchored reading bundle is incomplete", err)
					}
				}
			}
			checkpoint, err := r.inspectCheckpoint(ctx, current)
			if err != nil || checkpoint["phase"] != "done" || checkpoint["compatible"] != true {
				t.Fatal("final checkpoint", checkpoint, err)
			}
			if err = workers.CheckRunQuiescent(ctx, current.ID); err != nil {
				t.Fatal("resources remain", err)
			}
			t.Logf("verified %s: real Docker/PG, 5-send ceiling, independent report and quiescent resources", mode)
		})
	}
}
