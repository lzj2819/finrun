package runtimeapp

import (
	"context"
	"strings"
	"testing"
	"time"

	"finrun/internal/taskstore"
)

func TestResearch27ProductionGateCannotBypassValidationApproval(t *testing.T) {
	r := &Runtime{}
	if r.research27LiveAllowed() {
		t.Fatal("production enabled by default")
	}
	r.cfg.ResearchV27ProductionApproved = true
	if !r.research27LiveAllowed() {
		t.Fatal("approved production blocked")
	}
	r.cfg.HistoryLiveValidation = true
	if r.research27LiveAllowed() {
		t.Fatal("production flag bypassed isolated budget approval")
	}
	r.cfg.ResearchV27LiveApproval = taskstore.Research26LiveApproval
	if r.research27LiveAllowed() {
		t.Fatal("old approval accepted")
	}
	r.cfg.ResearchV27LiveApproval = taskstore.Research27LiveApproval
	if !r.research27LiveAllowed() {
		t.Fatal("new isolated approval blocked")
	}
	r.cfg.ResearchV27ProductionApproved = false
	if !r.research27LiveAllowed() {
		t.Fatal("isolated approval needs production flag")
	}
	r.cfg.HistoryLiveValidation = false
	if r.research27LiveAllowed() {
		t.Fatal("validation approval authorized production")
	}
}

func TestResearch27AdmissionPreservesAllExistingVersionPins(t *testing.T) {
	r := &Runtime{cfg: Config{HistoryWorkerImage: "sha256:" + strings.Repeat("a", 64), ModelName: "deepseek-flash", ModelMode: "mock", ResearchV27Enabled: true}}
	run := taskstore.Run{InputContract: taskstore.HistoryContract, PipelineKind: "history_research"}
	if pins := r.versionsForRun(run); pins.WorkflowVersion != research27Workflow || pins.PromptVersion != research27Prompt {
		t.Fatal("new explicit admission not 2.7")
	}
	for _, version := range []string{"finrun-history-agent.1.0", researchWorkflow, research21Workflow, research22Workflow, research23Workflow, research24Workflow, research25Workflow, research27Workflow} {
		run.VersionPins.WorkflowVersion = version
		if pins := r.versionsForRun(run); pins.WorkflowVersion != version {
			t.Fatalf("rewrote frozen %s", version)
		}
	}
	r.cfg.ResearchV27Enabled = false
	if r.versionsForRun(run).WorkflowVersion != research27Workflow || !research27Run(run) {
		t.Fatal("flag change broke frozen new task")
	}
}

func TestPGResearch27LiveWaitsForNewApprovalWithoutUsingOldLedger(t *testing.T) {
	ctx, r, old := regressionRuntime(t)
	if err := r.tasks.FinishAttempt(ctx, old.ID, old.Token, taskstore.ExitProof{ContainerID: "regression-worker-no-container", WorkerExited: true, WorkerRemoved: true, ExitedAt: time.Now().UTC(), ExitCode: 1}, "failed"); err != nil {
		t.Fatal(err)
	}
	r.cfg.ResearchV27Enabled, r.cfg.HistoryEnabled, r.cfg.AgentEnabled = true, true, true
	r.cfg.ModelMode, r.cfg.HistoryLiveValidation = "live", true
	run, _, err := r.tasks.SubmitHistory(ctx, old.Run.OwnerID, "new-approval-required", "history_research", taskstore.HistoryRequest{Market: "CN", Code: "600519"})
	if err != nil {
		t.Fatal(err)
	}
	a, err := r.tasks.Claim(ctx)
	if err != nil {
		t.Fatal(err)
	}
	runCtx, cancel := context.WithCancel(ctx)
	x := &activeAttempt{a: a, ctx: runCtx, cancel: cancel}
	r.active = x
	r.wg.Add(1)
	r.execute(x)
	current, err := r.tasks.Get(ctx, run.OwnerID, run.ID)
	if err != nil || current.Status != "failed" || current.ModelBudgetUsed != 0 || current.ReportRef != "" {
		t.Fatal("unapproved live dispatch", err)
	}
	var operations, reserved int
	if err := r.pool.QueryRow(ctx, `SELECT count(*) FROM app.operations WHERE run_id=$1`, run.ID).Scan(&operations); err != nil {
		t.Fatal(err)
	}
	if err := r.pool.QueryRow(ctx, `SELECT count(*) FROM app.history_live_validation_runs WHERE run_id=$1`, run.ID).Scan(&reserved); err != nil {
		t.Fatal(err)
	}
	if operations != 0 || reserved != 0 {
		t.Fatal("used old approval or began effects")
	}
}

func TestResearch27HasNoWriterModelOrThirdPlannerAttempt(t *testing.T) {
	run := taskstore.Run{InputContract: taskstore.HistoryContract, PipelineKind: "history_research", VersionPins: taskstore.VersionPins{WorkflowVersion: research27Workflow}}
	for _, key := range []string{"r_planner_1", "r_planner_2", "r_analyst_3", "r_reviewer_3"} {
		if !researchModelStepForRun(run, key) {
			t.Fatal(key)
		}
	}
	for _, key := range []string{"r_writer_1", "r_planner_3", "r_analyst_4", "research27_shell"} {
		if researchModelStepForRun(run, key) {
			t.Fatal(key)
		}
	}
}

func TestResearch27ReportCannotUseOldSchemaOrOldPrompt(t *testing.T) {
	run := taskstore.Run{ID: "controlled", InputContract: taskstore.HistoryContract, PipelineKind: "history_research", SnapshotRef: strings.Repeat("a", 64), VersionPins: taskstore.VersionPins{WorkflowVersion: research27Workflow}}
	body := map[string]any{"schema_version": "history-report.2.7", "input_hash": run.SnapshotRef, "metadata": map[string]any{"run_id": run.ID, "workflow_version": research27Workflow, "prompt_version": research27Prompt}}
	if !boundResearchReport(body, run) {
		t.Fatal("valid new report rejected")
	}
	body["schema_version"] = "history-report.2.0"
	if boundResearchReport(body, run) {
		t.Fatal("old schema accepted")
	}
	body["schema_version"] = "history-report.2.7"
	body["metadata"].(map[string]any)["prompt_version"] = researchPrompt
	if boundResearchReport(body, run) {
		t.Fatal("old prompt accepted")
	}
}
