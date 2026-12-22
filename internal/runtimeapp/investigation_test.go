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
	check := func(raw []byte, expected, label string) {
		t.Helper()
		body, err := snapshot.DecodeObject(raw)
		if err != nil {
			t.Fatal(err)
		}
		canonical, err := agentCanonical(body)
		if err != nil || snapshot.Digest(canonical) != expected {
			t.Fatal("Go/Python frozen input hash mismatch", label, err)
		}
	}
	file := func(path, expected string) {
		t.Helper()
		raw, err := os.ReadFile(path)
		if err != nil {
			t.Fatal(err)
		}
		check(raw, expected, path)
	}
	file("../../contracts/fixtures/investigation_canary_input.json", "d74586e55f987e38a301547309a9eb33e4a0083b042c7832b201f1d1625e1ec3")
	vectors := exportVectors(t)
	for _, market := range []string{"CN", "HK", "US"} {
		sample := vectors.Canary[market]
		check(sample.Document, sample.Digest, market)
	}
	if hasLegacyArchive(t, "canary-input-adaptation-20261116") {
		for _, item := range []struct{ path, expected string }{
			{"../../artifacts/validation/canary-input-adaptation-20261116/CN.json", "500509246393e4b3320b9a2f3ca3a2949c375abd2bf263e518a4d2454d450b37"},
			{"../../artifacts/validation/canary-input-adaptation-20261116/HK.json", "12d62dd5cce9a5d3c01e78120cead05fa762824677cce744271837919b109f6c"},
			{"../../artifacts/validation/canary-input-adaptation-20261116/US.json", "bb79d062bb878cdcfc0c39ef03e19f87ed0c8492204cfaeb3fcf1e71c6a3116c"},
		} {
			file(item.path, item.expected)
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

func TestAnchoredInvestigationReportBindingAndQuality(t *testing.T) {
	run := canaryRunFixture()
	anchor := map[string]any{"parent_run_id": "h_parent", "parent_report_hash": strings.Repeat("b", 64),
		"parent_snapshot_hash": strings.Repeat("c", 64), "question_id": "cashflow_r03", "report_period": "2026-06-30"}
	question := map[string]any{"question_id": "cashflow_r03", "status": "partially_answered"}
	body := map[string]any{"schema_version": "investigation-report.2", "input_hash": run.SnapshotRef,
		"reading": map[string]any{"schema_version": anchoredInvestigationReading}, "model_mode": "live",
		"metadata": map[string]any{"run_id": run.ID, "workflow_version": investigationWorkflow, "prompt_version": investigationPrompt},
		"status":   "succeeded", "report_anchor": anchor, "questions": []any{question}, "evidence_index": map[string]any{}}
	input := map[string]any{"report_anchor": anchor}
	if !boundInvestigationReport(body, run) || !investigationReportMatchesInput(body, input) || investigationReportQuality(body) != "partial" {
		t.Fatal("a partially answered real-mode report lost its anchor or advertised full coverage")
	}
	question["status"] = "answered"
	if investigationReportQuality(body) != "complete" {
		t.Fatal("a fully answered result was not complete")
	}
	otherInput := map[string]any{"report_anchor": map[string]any{"parent_run_id": "h_other"}}
	if investigationReportMatchesInput(body, otherInput) || investigationReportMatchesInput(body, nil) {
		t.Fatal("version 2 report could be published without its matching frozen anchor")
	}
	body["schema_version"] = "investigation-report.1"
	body["reading"] = map[string]any{"schema_version": investigationReading}
	delete(body, "report_anchor")
	if investigationReportMatchesInput(body, input) || !investigationReportMatchesInput(body, nil) {
		t.Fatal("anchored input fell back to standalone publication, or standalone compatibility broke")
	}
}

func TestSameInvestigationRevisionBindsExactClaimsAndReview(t *testing.T) {
	for _, name := range []string{"unchanged", "changed", "other plan", "other retrieval", "other reviewer retrieval", "other reviewer hash", "no revise", "nonfinal"} {
		t.Run(name, func(t *testing.T) {
			analyst := func(statement string) map[string]any {
				return map[string]any{"provenance": map[string]any{"plan_ref": "plan", "retrieval_ref": "retrieval"},
					"document": map[string]any{"response": map[string]any{"action": "final"},
						"claims": []any{map[string]any{"claim_id": "one", "statement": statement}}}}
			}
			prior, latest := analyst("Frozen claim."), analyst("Frozen claim.")
			claimsHash, err := agentHash(prior["document"].(map[string]any)["claims"])
			if err != nil {
				t.Fatal(err)
			}
			review := map[string]any{"provenance": map[string]any{"retrieval_ref": "retrieval"},
				"document": map[string]any{"claims_hash": claimsHash,
					"decisions": []any{map[string]any{"claim_id": "one", "decision": "revise"}}}}
			switch name {
			case "changed":
				latest = analyst("Modified claim.")
			case "other plan":
				latest["provenance"].(map[string]any)["plan_ref"] = "another"
			case "other retrieval":
				latest["provenance"].(map[string]any)["retrieval_ref"] = "another"
			case "other reviewer retrieval":
				review["provenance"].(map[string]any)["retrieval_ref"] = "another"
			case "other reviewer hash":
				review["document"].(map[string]any)["claims_hash"] = "another"
			case "no revise":
				review["document"].(map[string]any)["decisions"] = []any{map[string]any{"claim_id": "one", "decision": "accept"}}
			case "nonfinal":
				latest["document"].(map[string]any)["response"] = map[string]any{"action": "search_more"}
			}
			if got := sameInvestigationRevision(prior, latest, review, "plan", "retrieval"); got != (name == "unchanged") {
				t.Fatal("unexpected same-revision decision", got)
			}
		})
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
