package runtimeapp

import (
	"context"
	"strings"
	"testing"
	"time"

	"finrun/internal/taskstore"
)

func TestResearch26AdmissionPreservesAllExistingVersionPins(t *testing.T) {
	r := &Runtime{cfg: Config{HistoryWorkerImage: "sha256:" + strings.Repeat("a", 64), ModelName: "deepseek-flash", ModelMode: "mock", ResearchV26Enabled: true}}
	run := taskstore.Run{InputContract: taskstore.HistoryContract, PipelineKind: "history_research"}
	if pins := r.versionsForRun(run); pins.WorkflowVersion != research26Workflow || pins.PromptVersion != research26Prompt {
		t.Fatal("new explicit admission not 2.6")
	}
	for _, version := range []string{"finrun-history-agent.1.0", researchWorkflow, research21Workflow, research22Workflow, research23Workflow, research24Workflow, research25Workflow, research26Workflow} {
		run.VersionPins.WorkflowVersion = version
		if pins := r.versionsForRun(run); pins.WorkflowVersion != version {
			t.Fatalf("rewrote frozen %s", version)
		}
	}
	r.cfg.ResearchV26Enabled = false
	if r.versionsForRun(run).WorkflowVersion != research26Workflow || !research26Run(run) {
		t.Fatal("flag change broke frozen new task")
	}
}

func TestPGResearch26LiveWaitsForNewApprovalWithoutUsingOldLedger(t *testing.T) {
	ctx, r, old := regressionRuntime(t)
	if err := r.tasks.FinishAttempt(ctx, old.ID, old.Token, taskstore.ExitProof{ContainerID: "regression-worker-no-container", WorkerExited: true, WorkerRemoved: true, ExitedAt: time.Now().UTC(), ExitCode: 1}, "failed"); err != nil {
		t.Fatal(err)
	}
	r.cfg.ResearchV26Enabled, r.cfg.HistoryEnabled, r.cfg.AgentEnabled = true, true, true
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

func TestResearch26HasNoWriterModelOrThirdPlannerAttempt(t *testing.T) {
	run := taskstore.Run{InputContract: taskstore.HistoryContract, PipelineKind: "history_research", VersionPins: taskstore.VersionPins{WorkflowVersion: research26Workflow}}
	for _, key := range []string{"r_planner_1", "r_planner_2", "r_analyst_3", "r_reviewer_3"} {
		if !researchModelStepForRun(run, key) {
			t.Fatal(key)
		}
	}
	for _, key := range []string{"r_writer_1", "r_planner_3", "r_analyst_4", "research26_shell"} {
		if researchModelStepForRun(run, key) {
			t.Fatal(key)
		}
	}
}

func TestResearch26ReportCannotUseOldSchemaOrOldPrompt(t *testing.T) {
	run := taskstore.Run{ID: "controlled", InputContract: taskstore.HistoryContract, PipelineKind: "history_research", SnapshotRef: strings.Repeat("a", 64), VersionPins: taskstore.VersionPins{WorkflowVersion: research26Workflow}}
	body := map[string]any{"schema_version": "history-report.2.6", "input_hash": run.SnapshotRef, "metadata": map[string]any{"run_id": run.ID, "workflow_version": research26Workflow, "prompt_version": research26Prompt}}
	if !boundResearchReport(body, run) {
		t.Fatal("valid new report rejected")
	}
	body["schema_version"] = "history-report.2.0"
	if boundResearchReport(body, run) {
		t.Fatal("old schema accepted")
	}
	body["schema_version"] = "history-report.2.6"
	body["metadata"].(map[string]any)["prompt_version"] = researchPrompt
	if boundResearchReport(body, run) {
		t.Fatal("old prompt accepted")
	}
}
