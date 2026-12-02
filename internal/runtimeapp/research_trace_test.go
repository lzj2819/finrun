package runtimeapp

import (
	"encoding/json"
	"errors"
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
