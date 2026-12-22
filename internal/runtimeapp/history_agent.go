package runtimeapp

import (
	"context"
	"encoding/json"
	"errors"
	"finrun/internal/history"
	"finrun/internal/snapshot"
	"finrun/internal/taskstore"
)

func decodeHistoryObject(raw []byte) (map[string]any, error) { return snapshot.DecodeObject(raw) }

func (r *Runtime) dispatchHistoryAgent(x *activeAttempt, a taskstore.Attempt, action string, p taskstore.StepInfo, obj map[string]any) (any, error) {
	switch action {
	case "fetch":
		if !only(obj) || p.StepID != "fetch" {
			return nil, agentError()
		}
		expected, _ := agentHash(map[string]any{})
		if p.InputHash != expected {
			return nil, agentError()
		}
		if _, err := r.fetch(x, a); err != nil {
			return nil, err
		}
		current, err := r.tasks.Authorize(x.ctx, a.ID, a.Token)
		if err != nil {
			return nil, err
		}
		current.Token = a.Token
		raw, err := r.load(x.ctx, current, current.Run.SnapshotRef)
		if err != nil {
			return nil, err
		}
		var plan history.AnalysisInput
		if json.Unmarshal(raw, &plan) != nil || plan.Version != history.AnalysisVersion {
			return nil, agentError()
		}
		if plan.Eligibility.State != "nonfinancial" {
			return nil, codedFailure("HISTORY_DISPLAY_ONLY")
		}
		input, err := decodeHistoryObject(raw)
		if err != nil {
			return nil, err
		}
		frozen := map[string]any{"snapshot_id": a.RunID, "snapshot_hash": current.Run.SnapshotRef, "snapshot": input}
		if research28Run(current.Run) {
			frozen["model_budget_limit"] = current.Run.ModelBudgetLimit
		}
		return frozen, nil
	case "metrics":
		expected, _ := agentHash(map[string]any{"snapshot_hash": a.Run.SnapshotRef})
		if !only(obj) || p.StepID != "metrics" || p.InputHash != expected {
			return nil, agentError()
		}
		ref, data, err := r.runAgentTool(x, a, "history_metrics", "history_metrics", nil)
		return map[string]any{"metrics_ref": ref, "result": data}, err
	case "tool":
		name := str(obj, "tool_name")
		reason := "cashflow_quality"
		if name == "history_debt_analysis" {
			reason = "leverage_structure"
		} else if name != "history_cashflow_analysis" {
			return nil, agentError()
		}
		args, ok := obj["arguments"].(map[string]any)
		if !only(obj, "tool_name", "arguments") || !ok || !only(args, "reason_code", "evidence_ids") || str(args, "reason_code") != reason || p.StepID != "tool_"+name {
			return nil, agentError()
		}
		expected, _ := agentHash(map[string]any{"snapshot_hash": a.Run.SnapshotRef, "name": name, "args": args})
		if p.InputHash != expected {
			return nil, agentError()
		}
		ref, err := r.operationResult(x.ctx, a, "history_metrics", "tool")
		if err != nil {
			return nil, err
		}
		basics, err := r.toolData(x.ctx, a, ref)
		if err != nil {
			return nil, err
		}
		periods, ok := basics["periods"].([]any)
		if !ok || len(periods) == 0 {
			return nil, agentError()
		}
		row, ok := periods[0].(map[string]any)
		if !ok {
			return nil, agentError()
		}
		metrics, ok := row["metrics"].(map[string]any)
		if !ok {
			return nil, agentError()
		}
		ids, ok := args["evidence_ids"].([]any)
		if !ok || len(ids) < 1 || len(ids) > 12 {
			return nil, agentError()
		}
		seen := map[string]bool{}
		for _, id := range ids {
			sid, ok := id.(string)
			if !ok || seen[sid] {
				return nil, agentError()
			}
			seen[sid] = true
			valid := false
			for metric := range metrics {
				if sid == str(row, "period_end")+":"+metric {
					valid = true
				}
			}
			if !valid {
				return nil, agentError()
			}
		}
		ref, data, err := r.runAgentTool(x, a, name, "tool_"+name, nil)
		return map[string]any{"tool_ref": ref, "result": data}, err
	}
	return nil, errors.New("unsupported history action")
}
func (r *Runtime) inspectCheckpoint(ctx context.Context, run taskstore.Run) (map[string]any, error) {
	manager := r.workersForRun(run)
	if investigationRun(run) {
		return manager.InspectInvestigationCheckpoint(ctx, r.cfg.CheckpointDSN, run.ID)
	}
	if research28Run(run) {
		return manager.InspectResearch28Checkpoint(ctx, r.cfg.CheckpointDSN, run.ID)
	}
	if research27Run(run) {
		return manager.InspectResearch27Checkpoint(ctx, r.cfg.CheckpointDSN, run.ID)
	}
	if research26Run(run) {
		return manager.InspectResearch26Checkpoint(ctx, r.cfg.CheckpointDSN, run.ID)
	}
	if research25Run(run) {
		return manager.InspectResearch25Checkpoint(ctx, r.cfg.CheckpointDSN, run.ID)
	}
	if research24Run(run) {
		return manager.InspectResearch24Checkpoint(ctx, r.cfg.CheckpointDSN, run.ID)
	}
	if research23Run(run) {
		return manager.InspectResearch23Checkpoint(ctx, r.cfg.CheckpointDSN, run.ID)
	}
	if research22Run(run) {
		return manager.InspectResearch22Checkpoint(ctx, r.cfg.CheckpointDSN, run.ID)
	}
	if research21Run(run) {
		return manager.InspectResearch21Checkpoint(ctx, r.cfg.CheckpointDSN, run.ID)
	}
	if researchRun(run) {
		return manager.InspectResearchCheckpoint(ctx, r.cfg.CheckpointDSN, run.ID)
	}
	if run.InputContract == taskstore.HistoryContract {
		return manager.InspectHistoryCheckpoint(ctx, r.cfg.CheckpointDSN, run.ID)
	}
	return manager.InspectCheckpoint(ctx, r.cfg.CheckpointDSN, run.ID)
}
