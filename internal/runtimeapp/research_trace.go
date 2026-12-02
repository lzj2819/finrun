package runtimeapp

import (
	"context"
	"encoding/json"
	"regexp"

	"finrun/internal/taskstore"
)

var traceStep = regexp.MustCompile(`^(fetch_history|history_metrics|research_validate_candidate|investigation_validate_input|investigation_validate_candidate|i_fetch|i_retrieval_[12]|i_(accept_)?(planner_1|analyst_[12]|reviewer_[12])|publisher|r_tool_([1-9]|[12][0-9]|3[0-2])|r_(accept_)?(planner|analyst|reviewer|interpreter|writer)_[1-3]|decide_[12](_retry)?|explain(_retry)?|tool_history_(cashflow|debt)_analysis|history_validate_report)$`)

// Explicit projection only: never serialize operations or sandbox/model bodies.
func traceItem(op taskstore.Operation) map[string]any {
	step := op.LogicalKey
	if !traceStep.MatchString(step) {
		step = "other"
	}
	item := map[string]any{"step": step, "attempt_id": op.AttemptID, "kind": op.Kind,
		"status": op.Status, "execution_exited": op.ExecutionExited, "started_at": op.CreatedAt,
		"completed_at": op.CompletedAt, "duration_ms": nil, "input_hash": op.InputHash,
		"result_ref": op.ResultRef, "details_state": "not_available"}
	if op.CompletedAt != nil && !op.CompletedAt.Before(op.CreatedAt) {
		item["duration_ms"] = op.CompletedAt.Sub(op.CreatedAt).Milliseconds()
	}
	return item
}

func traceDetails(item map[string]any, kind string, value map[string]any) {
	if kind == "model" {
		usage, ok := value["usage"].(map[string]any)
		if !ok {
			return
		}
		safe := map[string]int64{}
		for _, key := range []string{"prompt_tokens", "completion_tokens", "total_tokens"} {
			n, ok := usage[key].(json.Number)
			if !ok {
				continue
			}
			i, err := n.Int64()
			if err == nil && i >= 0 && i <= 1_000_000_000 {
				safe[key] = i
			}
		}
		if len(safe) > 0 {
			item["usage"], item["details_state"] = safe, "available"
		}
		return
	}
	if accepted, ok := value["accepted"].(bool); ok {
		item["accepted"], item["details_state"] = accepted, "available"
		if !accepted {
			item["validation_code"] = "RESEARCH_NODE_REJECTED"
			if code := str(value, "error_code"); research23ErrorCodes[code] || research24ErrorCodes[code] || research25ErrorCodes[code] || research26ErrorCodes[code] || research27ErrorCodes[code] || research28ErrorCodes[code] {
				item["validation_code"] = code
			}
			if diagnostic, ok := value["validation_report"].(map[string]any); ok && (str(diagnostic, "schema_version") == "research-validation.2.3" || str(diagnostic, "schema_version") == "research-validation.2.4" || str(diagnostic, "schema_version") == "research-validation.2.5" || str(diagnostic, "schema_version") == "research-validation.2.6" || str(diagnostic, "schema_version") == "research-validation.2.7" || str(diagnostic, "schema_version") == "research-validation.2.8") {
				if count, ok := diagnostic["total_count"].(json.Number); ok {
					n, e := count.Int64()
					if e == nil && n >= 0 && n <= 1000000 {
						item["validation_issue_count"] = n
					}
				}
			}
			return
		}
		doc, _ := value["document"].(map[string]any)
		switch doc["schema_version"] {
		case "research-plan.2.0", "research-plan-compiled.2.1", "research-plan-compiled.2.2", "research-plan-compiled.2.3", "research-plan-compiled.2.4", "research-plan-compiled.2.5", "research-plan-compiled.2.6", "research-plan-compiled.2.7", "research-plan-compiled.2.8":
			if intents, ok := doc["tool_intents"].([]any); ok {
				item["planned_tools"] = len(intents)
			}
		case "research-review.2.0", "research-review.2.1", "research-review.2.2", "research-review.2.3", "research-review.2.4", "research-review.2.5", "research-review.2.6", "research-review.2.7", "research-review.2.8":
			if status := str(doc, "status"); status == "pass" || status == "revise" || status == "stop" {
				item["review_status"] = status
			}
			if decisions, ok := doc["decisions"].([]any); ok && (doc["schema_version"] == "research-review.2.3" || doc["schema_version"] == "research-review.2.4" || doc["schema_version"] == "research-review.2.5" || doc["schema_version"] == "research-review.2.6" || doc["schema_version"] == "research-review.2.7" || doc["schema_version"] == "research-review.2.8") {
				count := 0
				for _, value := range decisions {
					d, ok := value.(map[string]any)
					if ok && (d["decision"] == "repair" || d["decision"] == "stop") {
						count++
					}
				}
				item["review_issue_count"] = count
			}
			if issues, ok := doc["issues"].([]any); ok {
				item["review_issue_count"] = len(issues)
				codes := []any{}
				for _, raw := range issues {
					issue, ok := raw.(map[string]any)
					if !ok {
						continue
					}
					code, action, target := str(issue, "code"), str(issue, "action"), str(issue, "target_id")
					if regexp.MustCompile(`^(unsupported_interpretation|unknown_reference|wrong_period|wrong_currency|hypothesis_forbidden|duplicate_finding|missing_limitation|insufficient_coverage)$`).MatchString(code) && (action == "remove" || action == "repair") && agentID.MatchString(target) {
						codes = append(codes, map[string]any{"code": code, "action": action, "target_id": target})
					}
				}
				item["review_issues"] = codes
			}
		}
	}
	if name := str(value, "tool_name"); name == "financial_context" || name == "compare_period_metrics" || name == "analyze_cashflow_quality" || name == "analyze_debt_liquidity" {
		item["tool_name"], item["details_state"] = name, "available"
	}
}

func (s controlStore) researchTrace(ctx context.Context, run taskstore.Run) (map[string]any, error) {
	// Caller must first use researchRun(owner,id). Keep both run and deployment
	// predicates here; historical retries remain separate entries.
	rows, err := s.runtime.pool.Query(ctx, `SELECT id,attempt_id,logical_key,kind,input_hash,status,result_ref,execution_exited,created_at,completed_at FROM (
 SELECT o.* FROM app.operations o JOIN app.runs r ON r.id=o.run_id WHERE r.id=$1 AND r.owner_id=$2 AND r.deployment=$3
 UNION ALL SELECT (jsonb_populate_record(NULL::app.operations,h.execution)).* FROM app.operation_history h JOIN app.runs r ON r.id=h.run_id WHERE r.id=$1 AND r.owner_id=$2 AND r.deployment=$3
 ) ledger ORDER BY created_at,id LIMIT 129`, run.ID, run.OwnerID, s.runtime.cfg.Deployment)
	if err != nil {
		return nil, err
	}
	ops := []taskstore.Operation{}
	for rows.Next() {
		var op taskstore.Operation
		if err = rows.Scan(&op.ID, &op.AttemptID, &op.LogicalKey, &op.Kind, &op.InputHash, &op.Status, &op.ResultRef, &op.ExecutionExited, &op.CreatedAt, &op.CompletedAt); err != nil {
			rows.Close()
			return nil, err
		}
		ops = append(ops, op)
	}
	err = rows.Err()
	rows.Close()
	if err != nil {
		return nil, err
	}
	truncated := len(ops) > 128
	if truncated {
		ops = ops[:128]
	}
	items := []any{}
	repairs := 0
	a := taskstore.Attempt{RunID: run.ID, Run: run}
	for _, op := range ops {
		item := traceItem(op)
		if researchModelStep.MatchString(op.LogicalKey) && op.Status != "" && op.LogicalKey[len(op.LogicalKey)-1] != '1' {
			repairs++
		}
		if op.Status == "completed" && op.ExecutionExited && op.ResultRef != "" {
			if op.Kind == "tool" {
				if value, e := s.runtime.toolData(ctx, a, op.ResultRef); e == nil {
					traceDetails(item, op.Kind, value)
				} else {
					item["details_state"] = "unreadable"
				}
			} else if op.Kind == "model" {
				if raw, e := s.runtime.load(ctx, a, op.ResultRef); e == nil {
					if value, e := decodeHistoryObject(raw); e == nil {
						traceDetails(item, op.Kind, value)
					}
				}
			}
		}
		items = append(items, item)
	}
	return map[string]any{"schema_version": "research-trace.1.0", "run_id": run.ID, "versions": run.VersionPins,
		"snapshot_hash": run.SnapshotRef, "model_sends_reserved": run.ModelBudgetUsed, "max_model_sends": run.ModelBudgetLimit,
		"active_elapsed_us": run.ActiveElapsedUS, "max_active_seconds": run.ActiveBudgetUS / 1000000, "repair_sends_reserved": repairs,
		"steps": items, "truncated": truncated}, nil
}
