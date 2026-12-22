package runtimeapp

import (
	"context"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"finrun/internal/snapshot"
	"finrun/internal/taskapi"
	"finrun/internal/taskstore"
)

func TestInvestigationParentUsesPublishedRuleAndExactFacts(t *testing.T) {
	raw, err := os.ReadFile("../../contracts/fixtures/research-reader5-controlled.json")
	if err != nil {
		t.Fatal(err)
	}
	body, err := snapshot.DecodeObject(raw)
	if err != nil {
		t.Fatal(err)
	}
	meta := body["metadata"].(map[string]any)
	run := taskstore.Run{ID: str(meta, "run_id"), Market: "CN", CompanyCode: "600519",
		SourceMode: str(body, "source_mode"), ReportRef: snapshot.Digest(raw), SnapshotRef: str(body, "input_hash")}
	projection := func() []byte {
		raw, err := json.Marshal(map[string]any{"schema_version": "history-rule-projection.1.0",
			"rules": body["rules"], "effective_hash": body["effective_hash"], "signal_hash": body["signal_hash"],
			"analysis_quality": body["analysis_quality"]})
		if err != nil {
			t.Fatal(err)
		}
		return raw
	}
	published := taskstore.Report{RunID: run.ID, SnapshotRef: run.SnapshotRef, JSONRef: run.ReportRef,
		PublishedAt: time.Now(), HistoryRules: projection()}
	if out := investigationParentFacts(run, published, body); out.permission.Reason != "r03_not_triggered" {
		t.Fatalf("untriggered R03: %+v", out.permission)
	}
	rule := body["rules"].([]any)[2].(map[string]any)
	rule["state"] = "triggered"
	if out := investigationParentFacts(run, published, body); out.permission.Reason != "parent_not_eligible" {
		t.Fatalf("raw-only rule mutation: %+v", out.permission)
	}
	published.HistoryRules = projection()
	if out := investigationParentFacts(run, published, body); out.permission.Reason != "parent_not_eligible" {
		t.Fatalf("contradictory positive cashflow: %+v", out.permission)
	}
	// Simulate exact string evidence from a triggered report for the unit test.
	// The source fixture remains immutable and does not depict an R03 incident.
	cashID := rule["dependencies"].([]any)[1].(string)
	body["field_evidence"].(map[string]any)[cashID].(map[string]any)["value_decimal"] = "-70690750119.06"
	out := investigationParentFacts(run, published, body)
	if out.permission.Status != "ready" || out.permission.ReportPeriod != "2026-06-30" ||
		str(out.metrics["operating_cash_flow"].(map[string]any), "value_decimal") != "-70690750119.06" ||
		str(out.metrics["net_profit"].(map[string]any), "value_decimal") != "46033330566.78" {
		t.Fatalf("canonical operands not preserved: %+v", out)
	}
}

func TestInvestigationRegistryFreezesServerOwnedParentAndRejectsMismatches(t *testing.T) {
	raw, err := os.ReadFile("../../contracts/fixtures/investigation_canary_input.json")
	if err != nil {
		t.Fatal(err)
	}
	body, err := snapshot.DecodeObject(raw)
	if err != nil {
		t.Fatal(err)
	}
	run := taskstore.Run{ID: "history-parent", Market: "US", CompanyCode: "SYNTH", SourceMode: "sample",
		ReportRef: strings.Repeat("a", 64), SnapshotRef: strings.Repeat("b", 64)}
	parent := investigationParent{identity: body["identity"].(map[string]any),
		metrics:    map[string]any{"operating_cash_flow": map[string]any{"value_decimal": "-200.120"}},
		permission: unavailableInvestigation("")}
	parent.permission.Status = "ready"
	parent.permission.ReportPeriod = "2026-06-30"
	dir := t.TempDir()
	path := filepath.Join(dir, "US-SYNTH-2026-06-30-"+run.SnapshotRef+".json")
	if out, _, _ := loadRegisteredInvestigation(dir, run, parent); out.Reason != "evidence_unavailable" {
		t.Fatalf("missing registry file: %+v", out)
	}
	if err := os.WriteFile(path, raw, 0600); err != nil {
		t.Fatal(err)
	}
	differentVersion := run
	differentVersion.SnapshotRef = strings.Repeat("c", 64)
	if check, _, _ := loadRegisteredInvestigation(dir, differentVersion, parent); check.Reason != "evidence_unavailable" {
		t.Fatalf("registry matched an earlier version of the same date: %+v", check)
	}
	out, frozen, err := loadRegisteredInvestigation(dir, run, parent)
	if err != nil || out.Status != "ready" {
		t.Fatalf("registry resolution: %+v %v", out, err)
	}
	result, err := snapshot.DecodeObject(frozen)
	if err != nil {
		t.Fatal(err)
	}
	anchor := result["report_anchor"].(map[string]any)
	period := result["snapshot"].(map[string]any)["periods"].([]any)[0].(map[string]any)
	metric := period["metrics"].(map[string]any)["operating_cash_flow"].(map[string]any)
	if str(anchor, "parent_run_id") != run.ID || str(anchor, "parent_report_hash") != run.ReportRef ||
		str(anchor, "parent_snapshot_hash") != run.SnapshotRef || str(anchor, "question_id") != "cashflow_r03" ||
		str(period, "period_end") != "2026-06-30" || str(metric, "value_decimal") != "-200.120" {
		t.Fatalf("server-owned inputs lost: %v %v", anchor, period)
	}
	for _, edit := range []func(map[string]any){
		func(b map[string]any) { b["report_anchor"] = anchor },
		func(b map[string]any) { b["provenance"].(map[string]any)["source_mode"] = "online" },
		func(b map[string]any) { b["manifests"].([]any)[0].(map[string]any)["report_period"] = "2025-12-31" },
		func(b map[string]any) { b["manifests"].([]any)[0].(map[string]any)["market"] = "CN" },
	} {
		changed, err := snapshot.DecodeObject(raw)
		if err != nil {
			t.Fatal(err)
		}
		edit(changed)
		if compatibleRegisteredEvidence(changed, parent, run.SourceMode) {
			t.Fatalf("registry accepted incompatible evidence: %v", changed["manifests"])
		}
	}
}

// seedReportBoundInvestigation publishes a synthetic reading5 parent using
// the real taskstore, under an isolated deployment with no external sends.
func seedReportBoundInvestigation(t *testing.T, ctx context.Context, r *Runtime, owner string, evidenceRaw []byte) taskstore.Run {
	t.Helper()
	return seedReportBoundVersion(t, ctx, r, owner, evidenceRaw, research28Prompt)
}

func seedReportBoundVersion(t *testing.T, ctx context.Context, r *Runtime, owner string, evidenceRaw []byte, prompt string) taskstore.Run {
	t.Helper()
	check := func(err error) {
		t.Helper()
		if err != nil {
			t.Fatal(err)
		}
	}
	input, err := snapshot.DecodeObject(evidenceRaw)
	check(err)
	identity := input["identity"].(map[string]any)
	market, code := str(identity, "market"), str(identity, "code")
	period := str(input["manifests"].([]any)[0].(map[string]any), "report_period")
	if str(input["provenance"].(map[string]any), "source_mode") != "sample" || period != "2026-06-30" {
		t.Fatal("seed requires the controlled sample input for 2026-06-30")
	}
	r.cfg.InvestigationEvidenceDir = t.TempDir()

	// The normal history schema permits sample provenance only with a frozen
	// input reference. Retain it in this controlled reading5 parent fixture.
	sampleRef, err := r.historyFiles.Put(evidenceRaw)
	check(err)
	parent, _, err := r.tasks.SubmitHistory(ctx, owner, "synthetic-reading5-parent", "history_research", taskstore.HistoryRequest{
		Market: market, Code: code, InvestigationInputRef: &sampleRef, InvestigationSourceMode: "sample"})
	check(err)
	a, err := r.tasks.Claim(ctx)
	check(err)
	if a.RunID != parent.ID {
		t.Fatal("fixture did not claim its own parent")
	}
	image := "sha256:" + strings.Repeat("f", 64)
	pins := taskstore.VersionPins{WorkerImage: image, ToolImage: image, InputContract: taskstore.HistoryContract,
		AnalysisVersion: "history-analysis.1.0", MappingVersion: "controlled-mapping.1", WorkflowVersion: research28Workflow,
		PromptVersion: prompt, RulesVersion: "history-demo.1.0", RuntimeVersion: "controlled-runtime.1", ModelName: "controlled"}
	check(r.tasks.PinVersions(ctx, a.ID, a.Token, pins))
	check(r.tasks.PrepareWorker(ctx, a.ID, a.Token, "synthetic-reading5-worker", image))
	check(r.tasks.ConfirmWorker(ctx, a.ID, a.Token, "synthetic-reading5-container"))
	check(r.tasks.StartAttempt(ctx, a.ID, a.Token, time.Now().UTC()))
	snapRef, err := r.save(ctx, a, []byte(`{"fixture":"synthetic-reading5"}`), "snapshot")
	check(err)
	check(r.tasks.FreezeSnapshot(ctx, a.ID, a.Token, snapRef.SHA256))
	path := filepath.Join(r.cfg.InvestigationEvidenceDir, market+"-"+code+"-"+period+"-"+snapRef.SHA256+".json")
	check(os.WriteFile(path, evidenceRaw, 0600))
	model, err := r.save(ctx, a, []byte(`{"fixture":"controlled-model"}`), "model")
	check(err)
	op, _, err := r.tasks.BeginOperation(ctx, a.ID, a.Token, "r_analyst_1", "synthetic-model-"+parent.ID, "model", model.SHA256)
	check(err)
	check(r.tasks.CompleteOperation(ctx, a.ID, a.Token, op.ID, model.SHA256))

	reportRaw, err := os.ReadFile("../../contracts/fixtures/research-reader5-controlled.json")
	check(err)
	body, err := snapshot.DecodeObject(reportRaw)
	check(err)
	body["source_mode"], body["input_hash"] = "sample", snapRef.SHA256
	body["company"] = map[string]any{"market": market, "code": code, "exchange": identity["exchange"],
		"name": identity["company"], "source_company_id": identity["source_company_id"]}
	body["metadata"].(map[string]any)["run_id"] = parent.ID
	body["metadata"].(map[string]any)["prompt_version"] = prompt
	body["reading"].(map[string]any)["snapshot_hash"] = snapRef.SHA256
	rule := body["rules"].([]any)[2].(map[string]any)
	rule["state"] = "triggered"
	cashID := rule["dependencies"].([]any)[1].(string)
	body["field_evidence"].(map[string]any)[cashID].(map[string]any)["value_decimal"] = "-70690750119.06"
	reportRaw, err = json.Marshal(body)
	check(err)
	reportRef, err := r.save(ctx, a, reportRaw, "report_json_candidate")
	check(err)
	mdRef, err := r.save(ctx, a, []byte("# Synthetic reading5 fixture"), "report_markdown_candidate")
	check(err)
	rules, err := json.Marshal(map[string]any{"schema_version": "history-rule-projection.1.0", "rules": body["rules"],
		"effective_hash": body["effective_hash"], "signal_hash": body["signal_hash"], "analysis_quality": body["analysis_quality"]})
	check(err)
	check(r.tasks.StageReport(ctx, a.ID, a.Token, taskstore.ReportInput{JSONRef: reportRef.SHA256, MarkdownRef: mdRef.SHA256,
		SnapshotRef: snapRef.SHA256, Quality: "complete", ModelRef: model.SHA256, HistoryRules: rules}))
	check(r.tasks.CompleteReportAttempt(ctx, a.ID, a.Token, taskstore.ExitProof{ContainerID: "synthetic-reading5-container",
		WorkerExited: true, WorkerRemoved: true, ExitedAt: time.Now().UTC()}))
	parent, err = r.tasks.GetHistory(ctx, owner, parent.ID)
	check(err)
	return parent
}

func TestPGReportBoundInvestigationAdmission(t *testing.T) {
	for _, prompt := range []string{"research-nodes.3.2", research28Prompt} {
		t.Run(prompt, func(t *testing.T) { checkReportBoundInvestigationAdmission(t, prompt) })
	}
}

func checkReportBoundInvestigationAdmission(t *testing.T, prompt string) {
	ctx, r, old := regressionRuntime(t)
	err := r.tasks.FinishAttempt(ctx, old.ID, old.Token, taskstore.ExitProof{ContainerID: "regression-worker-no-container",
		WorkerExited: true, WorkerRemoved: true, ExitedAt: time.Now().UTC(), ExitCode: 1}, "failed")
	if err != nil {
		t.Fatal(err)
	}
	r.active = nil
	r.historyFiles, err = r.files.History()
	if err != nil {
		t.Fatal(err)
	}
	r.cfg.AgentEnabled, r.cfg.HistoryEnabled, r.ready = true, true, true
	raw, err := os.ReadFile("../../contracts/fixtures/investigation_canary_input.json")
	if err != nil {
		t.Fatal(err)
	}
	owner := old.Run.OwnerID
	parent := seedReportBoundVersion(t, ctx, r, owner, raw, prompt)
	store := controlStore{apiStore: apiStore{tasks: r.tasks, files: r.files}, runtime: r}
	in := taskapi.InvestigationSubmit{RequestKey: "scoped-start", QuestionID: taskapi.CashflowInvestigationQuestion}
	if _, disabled, err := store.StartInvestigation(ctx, owner, parent.ID, in); err != nil || disabled.Reason != "investigation_disabled" {
		t.Fatalf("disabled submission: %+v %v", disabled, err)
	}
	r.cfg.InvestigationEnabled = true
	if _, err := store.InvestigationAvailability(ctx, "foreign-owner", parent.ID); !errors.Is(err, taskapi.ErrNotFound) {
		t.Fatal("foreign parent availability", err)
	}
	if _, _, err := store.StartInvestigation(ctx, "foreign-owner", parent.ID, in); !errors.Is(err, taskapi.ErrNotFound) {
		t.Fatal("foreign parent submission", err)
	}
	ready, err := store.InvestigationAvailability(ctx, owner, parent.ID)
	if err != nil || ready.Status != "ready" || ready.ReportPeriod != "2026-06-30" {
		t.Fatalf("eligible parent: %+v %v", ready, err)
	}
	type submissionResult struct {
		key   string
		start taskapi.InvestigationStart
		err   error
	}
	results := make(chan submissionResult, 2)
	for _, key := range []string{in.RequestKey, "new-tab-b"} {
		go func(key string) {
			start, _, err := store.StartInvestigation(ctx, owner, parent.ID, taskapi.InvestigationSubmit{
				RequestKey: key, QuestionID: taskapi.CashflowInvestigationQuestion,
			})
			results <- submissionResult{key, start, err}
		}(key)
	}
	first, second := <-results, <-results
	if first.err != nil || second.err != nil || first.start.RunID == "" || first.start.RunID == parent.ID ||
		first.start.RunID != second.start.RunID || first.start.Created == second.start.Created {
		t.Fatalf("concurrent browser tabs did not share a single newly created investigation: %+v %+v", first, second)
	}
	in.RequestKey = first.key
	if !first.start.Created {
		in.RequestKey = second.key
	}
	associated, err := store.InvestigationAvailability(ctx, owner, parent.ID)
	if err != nil || associated.Existing == nil || associated.Existing.RunID != first.start.RunID || associated.Existing.Status != "queued" {
		t.Fatalf("parent lost its existing investigation: %+v %v", associated, err)
	}
	run, err := r.tasks.GetHistory(ctx, owner, first.start.RunID)
	if err != nil || run.ModelBudgetLimit != 5 || run.SourceMode != "sample" || run.Status != "queued" {
		t.Fatalf("child admission: %+v %v", run, err)
	}
	request, ok := investigationRequest(run)
	if !ok {
		t.Fatal("frozen investigation request missing")
	}
	roots, err := r.tasks.HistoryArtifactRoots(ctx)
	if err != nil || !slices.Contains(roots, parent.ReportRef) || !slices.Contains(roots, request.InvestigationInputRef.SHA256) {
		t.Fatal("parent and queued child not protected from GC", err)
	}
	r.cfg.InvestigationEvidenceDir = t.TempDir() // Registration can rotate after admission.
	found, err := store.InvestigationAvailability(ctx, owner, parent.ID)
	if err != nil || found.Existing == nil || found.Existing.RunID != first.start.RunID {
		t.Fatalf("parent lost the existing investigation after registration rotated: %+v %v", found, err)
	}
	replay, _, err := store.StartInvestigation(ctx, owner, parent.ID, in)
	if err != nil || replay.Created || replay.RunID != first.start.RunID {
		t.Fatalf("idempotent replay: %+v %v", replay, err)
	}
}

func TestInvestigationCashflowComparisonSelectsOnlyComparableFiscalIntervals(t *testing.T) {
	current := map[string]any{"evidence_id": "current", "field": "operating_cash_flow", "state": "available",
		"period_start": "2026-01-01", "period_end": "2026-09-30", "basis": "year_to_date",
		"scope": "consolidated", "currency": "CNY", "unit": "native_currency_unit", "value_decimal": "-45393152000"}
	previous := map[string]any{"evidence_id": "prior", "field": "operating_cash_flow", "state": "available",
		"period_start": "2025-01-01", "period_end": "2025-09-30", "basis": "year_to_date",
		"scope": "consolidated", "currency": "CNY", "unit": "native_currency_unit", "value_decimal": "-69591487000",
		"source_ref": strings.Repeat("b", 64)}
	body := map[string]any{"field_evidence": map[string]any{"prior": previous}}
	comparison := investigationCashflowComparison(body, current)
	if comparison == nil || comparison["previous"].(map[string]any)["value_decimal"] != "-69591487000" {
		t.Fatal("same-period consolidated cash flow was not selected", comparison)
	}
	if _, err := agentCanonical(map[string]any{"cashflow_comparison": comparison}); err != nil {
		t.Fatal("comparable cash flow cannot be frozen by the actual tool canonicalizer", err)
	}
	for key, wrong := range map[string]string{"period_start": "2025-07-01", "period_end": "2025-06-30",
		"basis": "single_quarter", "scope": "parent_only", "currency": "USD", "value_decimal": "unknown"} {
		value := previous[key]
		previous[key] = wrong
		if investigationCashflowComparison(body, current) != nil {
			t.Fatalf("mismatched %s was treated as a same-period comparison", key)
		}
		previous[key] = value
	}
}
