package runtimeapp

import (
	"context"
	"encoding/json"
	"os"
	"strings"
	"testing"
	"time"

	"finrun/internal/artifacts"
	"finrun/internal/snapshot"
	"finrun/internal/taskstore"
)

func canaryRunFixture() taskstore.Run {
	ref := artifacts.Ref{SHA256: strings.Repeat("a", 64), Size: 128}
	raw, _ := json.Marshal(taskstore.HistoryRequest{Market: "US", Code: "SYNTH", InvestigationInputRef: &ref})
	return taskstore.Run{ID: "controlled-investigation", InputContract: taskstore.HistoryContract,
		PipelineKind: "history_research", Market: "US", CompanyCode: "SYNTH", HistoryRequest: raw,
		SnapshotRef: ref.SHA256}
}

func TestInvestigationCanonicalHashMatchesPython(t *testing.T) {
	cases := []struct{ path, expected string }{
		{"../../contracts/fixtures/investigation_canary_input.json", "d74586e55f987e38a301547309a9eb33e4a0083b042c7832b201f1d1625e1ec3"},
		{"../../artifacts/validation/canary-input-adaptation-20261116/CN.json", "500509246393e4b3320b9a2f3ca3a2949c375abd2bf263e518a4d2454d450b37"},
		{"../../artifacts/validation/canary-input-adaptation-20261116/HK.json", "12d62dd5cce9a5d3c01e78120cead05fa762824677cce744271837919b109f6c"},
		{"../../artifacts/validation/canary-input-adaptation-20261116/US.json", "bb79d062bb878cdcfc0c39ef03e19f87ed0c8492204cfaeb3fcf1e71c6a3116c"},
	}
	for _, item := range cases {
		raw, err := os.ReadFile(item.path)
		if err != nil {
			t.Fatal(err)
		}
		body, err := snapshot.DecodeObject(raw)
		if err != nil {
			t.Fatal(err)
		}
		canonical, err := agentCanonical(body)
		if err != nil || snapshot.Digest(canonical) != item.expected {
			t.Fatal("Go/Python frozen input hash mismatch", item.path, err)
		}
	}
}

func TestInvestigationVersionSelectionIsIndependentAndDefaultOff(t *testing.T) {
	r := &Runtime{cfg: Config{HistoryWorkerImage: "sha256:" + strings.Repeat("a", 64), ModelName: "deepseek-flash", ModelMode: "mock"}}
	run := canaryRunFixture()
	pins := r.versionsForRun(run)
	if pins.WorkflowVersion != investigationWorkflow || pins.PromptVersion != investigationPrompt {
		t.Fatal("frozen canary input did not select investigation versions")
	}
	if researchRun(run) || investigationModelStep.MatchString("r_analyst_1") {
		t.Fatal("canary crossed the existing research workflow")
	}
	old := taskstore.Run{InputContract: taskstore.HistoryContract, PipelineKind: "history_research"}
	if investigationRun(old) || r.versionsForRun(old).WorkflowVersion != "finrun-history-agent.1.0" {
		t.Fatal("default-off canary changed the old chain")
	}
	run.VersionPins = taskstore.VersionPins{WorkflowVersion: investigationWorkflow, PromptVersion: investigationPrompt}
	if r.versionsForRun(run).WorkflowVersion != investigationWorkflow {
		t.Fatal("disabled flag rewrote a frozen canary")
	}
}

func TestInvestigationReportCannotPretendToBeReading5(t *testing.T) {
	run := canaryRunFixture()
	run.VersionPins = taskstore.VersionPins{WorkflowVersion: investigationWorkflow, PromptVersion: investigationPrompt}
	for _, status := range []string{"succeeded", "unresolved"} {
		if !investigationCandidateStatus(run, status) {
			t.Fatal("independent candidate status rejected", status)
		}
	}
	if investigationCandidateStatus(run, "published") {
		t.Fatal("formal publication state accepted as candidate")
	}
	old := taskstore.Run{InputContract: taskstore.HistoryContract, PipelineKind: "history_research"}
	if !investigationCandidateStatus(old, "validated_candidate") || investigationCandidateStatus(old, "succeeded") {
		t.Fatal("old candidate status contract changed")
	}
	body := map[string]any{"schema_version": "investigation-report.1", "input_hash": run.SnapshotRef,
		"reading":  map[string]any{"schema_version": investigationReading},
		"metadata": map[string]any{"run_id": run.ID, "workflow_version": investigationWorkflow, "prompt_version": investigationPrompt}}
	if !boundInvestigationReport(body, run) || boundResearchReport(body, run) {
		t.Fatal("independent investigation binding failed")
	}
	body["reading"] = map[string]any{"schema_version": "research-reading.5.0"}
	if boundInvestigationReport(body, run) {
		t.Fatal("canary impersonated reading5")
	}
	body["reading"] = map[string]any{"schema_version": investigationReading}
	body["schema_version"] = "history-report.2.8"
	if boundInvestigationReport(body, run) {
		t.Fatal("canary impersonated history-report")
	}
}

func TestPGInvestigationDisabledFailsBeforeWorkerOrModel(t *testing.T) {
	ctx, r, old := regressionRuntime(t)
	if err := r.tasks.FinishAttempt(ctx, old.ID, old.Token, taskstore.ExitProof{ContainerID: "regression-worker-no-container", WorkerExited: true, WorkerRemoved: true, ExitedAt: time.Now().UTC(), ExitCode: 1}, "failed"); err != nil {
		t.Fatal(err)
	}
	r.active = nil
	var err error
	r.historyFiles, err = r.files.History()
	if err != nil {
		t.Fatal(err)
	}
	r.cfg.HistoryEnabled, r.cfg.AgentEnabled, r.cfg.InvestigationEnabled = true, true, true
	raw := []byte(`{"schema_version":"investigation-canary-input.1","identity":{"market":"US","code":"SYNTH","company":"Synthetic Co","exchange":"TEST","source_company_id":"controlled"},"provenance":{"source_mode":"sample"},"snapshot":{},"documents":[],"manifests":[]}`)
	run, err := r.SubmitInvestigationCanary(ctx, old.Run.OwnerID, "disabled-investigation", raw)
	if err != nil || run.ModelBudgetLimit != 5 || run.SourceMode != "sample" {
		t.Fatal("controlled admission", run, err)
	}
	r.cfg.InvestigationEnabled = false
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
		t.Fatal("disabled canary executed or published", current, err)
	}
	var operations int
	if err = r.pool.QueryRow(ctx, `SELECT count(*) FROM app.operations WHERE run_id=$1`, run.ID).Scan(&operations); err != nil || operations != 0 {
		t.Fatal("disabled canary began an effect", operations, err)
	}
}
