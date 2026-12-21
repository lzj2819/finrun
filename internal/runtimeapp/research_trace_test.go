package runtimeapp

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"finrun/internal/taskapi"
	"finrun/internal/taskstore"
)

func TestTraceProjectionNeverCopiesModelPayloadsOrUntrustedUsage(t *testing.T) {
	start := time.Now().UTC()
	end := start.Add(time.Second)
	item := traceItem(taskstore.Operation{LogicalKey: "secret-custom-key", CreatedAt: start, CompletedAt: &end})
	if item["step"] != "other" || item["duration_ms"] != int64(1000) {
		t.Fatal("invalid projection")
	}
	traceDetails(item, "model", map[string]any{"api_key": "secret", "message": map[string]any{"content": "private prose"}, "usage": map[string]any{"total_tokens": json.Number("12"), "prompt_tokens": json.Number("-1"), "completion_tokens": "secret", "reasoning": "private"}})
	raw, _ := json.Marshal(item)
	if strings.Contains(string(raw), "secret") || strings.Contains(string(raw), "private") || item["usage"].(map[string]int64)["total_tokens"] != 12 {
		t.Fatal("private payload escaped")
	}
	traceDetails(item, "tool", map[string]any{"accepted": true, "document": map[string]any{"schema_version": "research-review.2.0", "status": "revise", "issues": []any{map[string]any{"detail": "private prose"}}}})
	if item["review_status"] != "revise" || item["review_issue_count"] != 1 {
		t.Fatal("missing review summary")
	}
}

func TestTraceModelLedgerDistinguishesSettledFailureAndUnknown(t *testing.T) {
	ops := []taskstore.Operation{
		{Kind: "model", Status: "completed", ExecutionExited: true},
		{Kind: "model", Status: "failed", ExecutionExited: true},
		{Kind: "model", Status: "unknown"},
		{Kind: "model", Status: "failed", ExecutionExited: true, RecoveryBlockReason: "MODEL_RESULT_UNRECORDED"},
		{Kind: "model", Status: "running"},
		{Kind: "tool", Status: "completed", ExecutionExited: true},
	}
	want := traceModelOperations{Recorded: 5, Settled: 2, Completed: 1, Failed: 1, Unknown: 2, Pending: 1, Complete: true}
	if got := summarizeTraceModelOperations(ops, 5, false); got != want {
		t.Fatalf("model ledger %+v; want %+v", got, want)
	}
	reconciled := traceItem(ops[3])
	if reconciled["status"] != "failed" || reconciled["model_result_state"] != "unknown" {
		t.Fatal("confirmed worker exit was mistaken for a known model result", reconciled)
	}
	for _, counters := range []traceModelOperations{
		summarizeTraceModelOperations(ops, 5, true),
		summarizeTraceModelOperations(ops, 6, false),
	} {
		if counters.Complete {
			t.Fatal("incomplete source rows reported as exact", counters)
		}
	}
}

func TestTraceInvestigationDistinguishesFollowUpAndRevision(t *testing.T) {
	base := time.Date(2026, 12, 3, 1, 0, 0, 0, time.UTC)
	op := func(step, kind string, second int) taskstore.Operation {
		start := base.Add(time.Duration(second) * time.Second)
		end := start.Add(time.Second)
		return taskstore.Operation{LogicalKey: step, Kind: kind, Status: "completed", ExecutionExited: true, CreatedAt: start, CompletedAt: &end}
	}
	const secret = "private query, reply or evidence text"
	firstAnalyst := map[string]any{"accepted": true, "document": map[string]any{"response": map[string]any{"action": "search_more", "search": map[string]any{"query": secret}}}}
	firstReviewer := map[string]any{"accepted": true, "document": map[string]any{"decisions": []any{map[string]any{"decision": "revise", "comment": secret}}}}
	for _, tc := range []struct {
		name   string
		ops    []taskstore.Operation
		tools  map[string]map[string]any
		latest string
		want   traceInvestigationCorrections
	}{
		{
			"search_more",
			[]taskstore.Operation{op("i_accept_analyst_1", "tool", 0), op("i_retrieval_2", "tool", 2), op("i_analyst_2", "model", 4), op("i_accept_reviewer_1", "tool", 6)},
			map[string]map[string]any{"i_accept_analyst_1": firstAnalyst, "i_accept_reviewer_1": firstReviewer},
			"search_more",
			traceInvestigationCorrections{SearchMoreRequested: true, SearchMoreRetrievalStatus: "completed", SearchMoreSendsReserved: 1, RevisionRequested: true},
		},
		{
			"revision",
			[]taskstore.Operation{op("i_accept_reviewer_1", "tool", 0), op("i_analyst_2", "model", 2), op("i_reviewer_2", "model", 4)},
			map[string]map[string]any{"i_accept_reviewer_1": firstReviewer},
			"revision",
			traceInvestigationCorrections{SearchMoreRetrievalStatus: "not_started", RevisionRequested: true, RevisionSendsReserved: 2},
		},
		{
			"missing proof",
			[]taskstore.Operation{op("i_accept_reviewer_1", "tool", 0), op("i_analyst_2", "model", 2)},
			nil,
			"unclassified",
			traceInvestigationCorrections{SearchMoreRetrievalStatus: "not_started", UnclassifiedSendsReserved: 1},
		},
	} {
		t.Run(tc.name, func(t *testing.T) {
			items := make([]any, 0, len(tc.ops))
			for _, op := range tc.ops {
				item := traceItem(op)
				if tool := tc.tools[op.LogicalKey]; tool != nil {
					traceDetails(item, "tool", tool)
				}
				items = append(items, item)
			}
			got := projectTraceInvestigationCorrections(tc.ops, items)
			if got != tc.want {
				t.Fatalf("corrections %+v; want %+v", got, tc.want)
			}
			for _, value := range items {
				item := value.(map[string]any)
				if item["step"] == "i_analyst_2" && item["investigation_correction"] != tc.latest {
					t.Fatal("analyst correction mislabeled", item)
				}
			}
			raw, err := json.Marshal(items)
			if err != nil || strings.Contains(string(raw), secret) {
				t.Fatal("private correction content escaped trace", err)
			}
		})
	}
}

func TestPilotSavesRedactedTerminalEvidenceEvenWithoutReport(t *testing.T) {
	output := t.TempDir()
	status := map[string]any{"run_id": "test-failed", "status": "failed", "terminal_error": "REVISION_NO_CHANGE", "model_sends_reserved": 4}
	ops := traceModelOperations{Recorded: 4, Settled: 4, Completed: 4, Complete: true}
	trace := map[string]any{"run_id": "test-failed", "model_operations": ops, "steps": []any{}}
	savePilotTerminalEvidence(t, output, "mock", status, trace, nil)
	savePilotTerminalEvidence(t, output, "isolated", status, nil, errors.New("private database connection"))
	for _, tc := range []struct{ name, fragment string }{
		{"cashflow-mock-status.json", `"settled": 4`},
		{"cashflow-mock-trace.json", `"recorded": 4`},
		{"cashflow-isolated-trace.json", `"reason": "LEDGER_TRACE_UNAVAILABLE"`},
	} {
		raw, err := os.ReadFile(filepath.Join(output, tc.name))
		if err != nil || !strings.Contains(string(raw), tc.fragment) || strings.Contains(string(raw), "private database") {
			t.Fatalf("invalid terminal artifact %s: %v", tc.name, err)
		}
	}
}

func TestV2ReportReadRequiresFrozenRunAndVersionBinding(t *testing.T) {
	run := taskstore.Run{ID: "controlled", InputContract: taskstore.HistoryContract, PipelineKind: "history_research", SnapshotRef: strings.Repeat("a", 64), VersionPins: taskstore.VersionPins{WorkflowVersion: researchWorkflow}}
	body := map[string]any{"schema_version": "history-report.2.0", "input_hash": run.SnapshotRef, "metadata": map[string]any{"run_id": run.ID, "workflow_version": researchWorkflow, "prompt_version": researchPrompt}}
	if !boundResearchReport(body, run) {
		t.Fatal("valid v2 binding rejected")
	}
	for _, key := range []string{"run_id", "workflow_version", "prompt_version"} {
		meta := body["metadata"].(map[string]any)
		old := meta[key]
		meta[key] = "foreign"
		if boundResearchReport(body, run) {
			t.Fatal("foreign v2 report accepted")
		}
		meta[key] = old
	}
	run.SnapshotRef = strings.Repeat("b", 64)
	if boundResearchReport(body, run) {
		t.Fatal("wrong frozen snapshot accepted")
	}
}

func TestPGResearchTraceOwnerAndOperationHistory(t *testing.T) {
	ctx, r, a := regressionRuntime(t)
	r.cfg.HistoryEnabled, r.cfg.AgentEnabled = true, true
	r.historyFiles, _ = r.files.History()
	// Dedicated fixture run: only identity columns change; no source or model dispatch.
	_, err := r.pool.Exec(ctx, `UPDATE app.runs SET input_contract='history.1',pipeline_kind='history_research',market='CN',source_mode='online' WHERE id=$1`, a.RunID)
	if err != nil {
		t.Fatal(err)
	}
	op, _, err := r.tasks.BeginOperation(ctx, a.ID, a.Token, "r_planner_1", "controlled-trace-model", "model", strings.Repeat("a", 64))
	if err != nil {
		t.Fatal(err)
	}
	_, err = r.pool.Exec(ctx, `INSERT INTO app.operation_history(physical_id,operation_id,run_id,attempt_id,execution) SELECT physical_id||'_previous',id,run_id,attempt_id,to_jsonb(o) FROM app.operations o WHERE id=$1`, op.ID)
	if err != nil {
		t.Fatal(err)
	}
	store := controlStore{apiStore: apiStore{tasks: r.tasks, files: r.files}, runtime: r}
	out, err := store.GetHistoryResearch(ctx, a.Run.OwnerID, a.RunID)
	if err != nil {
		t.Fatal(err)
	}
	trace := out.Data.(map[string]any)["trace"].(map[string]any)
	if len(trace["steps"].([]any)) != 2 || trace["model_sends_reserved"] != 1 {
		t.Fatal("ledger history missing")
	}
	if _, err = store.GetHistoryResearch(ctx, "foreign-owner", a.RunID); !errors.Is(err, taskapi.ErrNotFound) {
		t.Fatal("cross owner trace exposed", err)
	}
}
