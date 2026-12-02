package runtimeapp

import (
	"encoding/json"
	"regexp"
	"strings"

	"finrun/internal/snapshot"
	"finrun/internal/taskstore"
)

// Bind to the exact request and completed parents before model_begin may dispatch.
// Era 3.1 (ADR-0033) generalizes the reviewer binding to the interpreter step:
// both carry a dispatch request; the interpreter additionally requires the
// completed reviewer parent and emits its own source schema.
func (r *Runtime) prepareResearch28Review(x *activeAttempt, a taskstore.Attempt, p taskstore.StepInfo, obj map[string]any) error {
	stepKind := regexp.MustCompile(`^r_(reviewer_[1-3]|interpreter_[12])$`)
	if !only(obj, "logical_key", "input_hash", "review_request", "node_refs", "tool_refs") || p.StepID != str(obj, "logical_key") || p.InputHash != str(obj, "input_hash") || !stepKind.MatchString(p.StepID) {
		return reviewContextError()
	}
	interpreter := strings.HasPrefix(p.StepID, "r_interpreter_")
	parents := 2
	sourceSchema := "research-review-source.3.0"
	if interpreter {
		parents = 3
		sourceSchema = "research-interpret-source.1.0"
	}
	refs, ok := obj["node_refs"].(map[string]any)
	tools, toolsOK := obj["tool_refs"].(map[string]any)
	request, requestOK := obj["review_request"].(map[string]any)
	if !ok || !toolsOK || !requestOK {
		return reviewContextError()
	}
	if _, _, err := r.researchDocuments(x.ctx, a, refs, parents); err != nil {
		return reviewContextError()
	}
	if _, err := r.researchResults(x.ctx, a, tools); err != nil {
		return reviewContextError()
	}
	hash, err := agentHash(map[string]any{"snapshot_hash": a.Run.SnapshotRef, "request": request, "node_refs": refs, "tool_refs": tools})
	if err != nil || hash != p.InputHash {
		return reviewContextError()
	}
	source := map[string]any{"schema_version": sourceSchema, "binding": map[string]any{"snapshot_id": a.RunID, "input_hash": a.Run.SnapshotRef}, "model_step": p.StepID, "request": request, "node_refs": refs, "tool_refs": tools}
	raw, err := json.Marshal(source)
	if err != nil {
		return reviewContextError()
	}
	ref, err := r.save(x.ctx, a, raw, "research_review_dispatch_context")
	if err != nil {
		return err
	}
	if err = r.tasks.BindResearchModelContext(x.ctx, a.ID, a.Token, p.StepID, p.InputHash, ref.SHA256); err != nil {
		return reviewContextError()
	}
	return nil
}

func (r *Runtime) research28ReviewSource(x *activeAttempt, a taskstore.Attempt, key, modelRef string, refs, tools map[string]any) (map[string]any, error) {
	var ref, inputHash, opID, attemptID string
	err := r.pool.QueryRow(x.ctx, `SELECT c.context_ref,c.input_hash,o.id,o.attempt_id FROM app.research_model_contexts c JOIN app.operations o ON o.run_id=c.run_id AND o.logical_key=c.model_step AND o.input_hash=c.input_hash WHERE c.run_id=$1 AND c.model_step=$2 AND o.kind='model' AND o.status='completed' AND o.execution_exited AND o.result_ref=$3`, a.RunID, key, modelRef).Scan(&ref, &inputHash, &opID, &attemptID)
	if err != nil {
		return nil, reviewContextError()
	}
	raw, err := r.load(x.ctx, a, ref)
	if err != nil {
		return nil, err
	}
	value, err := snapshot.DecodeObject(raw)
	if err != nil {
		return nil, reviewContextError()
	}
	expectedParents, _ := agentHash(map[string]any{"node_refs": refs, "tool_refs": tools})
	actualParents, _ := agentHash(map[string]any{"node_refs": value["node_refs"], "tool_refs": value["tool_refs"]})
	if actualParents != expectedParents {
		return nil, reviewContextError()
	}
	return map[string]any{"context": value, "context_ref": ref, "input_hash": inputHash, "operation_id": opID, "attempt_id": attemptID, "model_step": key, "model_ref": modelRef}, nil
}
