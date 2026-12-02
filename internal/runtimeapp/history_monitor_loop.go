package runtimeapp

import (
	"context"
	"encoding/json"
	"finrun/internal/history"
	"finrun/internal/taskstore"
)

// Checks use hidden fixed-driver tasks. Source and tool effects therefore have
// the same durable intent, bounded Docker lifetime and recovery as research.
func (r *Runtime) processHistoryMonitoring(ctx context.Context) {
	if !r.cfg.HistoryEnabled {
		return
	}
	pending, err := r.tasks.PendingHistoryMonitors(ctx)
	if err == nil {
		for _, m := range pending {
			if ctx.Err() != nil {
				return
			}
			_, _, _ = r.tasks.BeginHistoryCheck(ctx, m.OwnerID, m.ID, m.PendingTrigger)
		}
	}
	checks, err := r.tasks.OpenHistoryChecks(ctx)
	if err == nil {
		for _, c := range checks {
			if ctx.Err() != nil {
				return
			}
			m, err := r.historyMonitorForCheck(ctx, c)
			if err != nil {
				continue
			}
			run, err := r.tasks.GetHistory(ctx, m.OwnerID, c.RunID)
			if err != nil {
				continue
			}
			if run.Status != "succeeded" && run.Status != "failed" && run.Status != "cancelled" {
				continue
			}
			observation := taskstore.HistoryObservation{}
			if run.Status != "succeeded" {
				observation.ErrorCode = "HISTORY_CHECK_FAILED"
			} else {
				observation, err = r.historyObservation(ctx, run, m)
				if err != nil {
					observation.ErrorCode = "HISTORY_OBSERVATION_INVALID"
				}
			}
			_, _ = r.tasks.FinishHistoryCheck(ctx, c.ID, observation)
		}
	}
	versions, err := r.tasks.PendingHistoryVersions(ctx)
	if err == nil {
		for _, v := range versions {
			if ctx.Err() != nil {
				return
			}
			allowed, err := r.tasks.HistoryMigrationModelAllowed(ctx, v.MonitorID, r.modelMode())
			if err != nil || !allowed {
				continue
			}
			template := taskstore.Run{InputContract: taskstore.HistoryContract, PipelineKind: "history_research", Market: v.Market}
			// Monitor default migration belongs to A3; the A1c flag is manual research only.
			template.VersionPins.WorkflowVersion = "finrun-history-agent.1.0"
			_, _, _ = r.tasks.AdmitHistoryVersion(ctx, v.OwnerID, v.MonitorID, v.VersionID, r.versionsForRun(template))
		}
	}
}
func (r *Runtime) historyMonitorForCheck(ctx context.Context, c taskstore.HistoryCheck) (taskstore.HistoryMonitor, error) {
	var owner string
	err := r.pool.QueryRow(ctx, `SELECT owner_id FROM app.history_monitors WHERE deployment=$1 AND id=$2`, r.cfg.Deployment, c.MonitorID).Scan(&owner)
	if err != nil {
		return taskstore.HistoryMonitor{}, err
	}
	return r.tasks.GetHistoryMonitor(ctx, owner, c.MonitorID)
}
func (r *Runtime) historyObservation(ctx context.Context, run taskstore.Run, m taskstore.HistoryMonitor) (taskstore.HistoryObservation, error) {
	in, err := r.tasks.HistoryInput(ctx, run.OwnerID, run.ID)
	if err != nil {
		return taskstore.HistoryObservation{}, err
	}
	if in.SecurityID != m.SecurityID {
		return taskstore.HistoryObservation{}, taskstore.ErrConflict
	}
	a := taskstore.Attempt{Run: run, RunID: run.ID}
	raw, err := r.load(ctx, a, run.SnapshotRef)
	if err != nil {
		return taskstore.HistoryObservation{}, err
	}
	var plan history.AnalysisInput
	if json.Unmarshal(raw, &plan) != nil || len(plan.DisplayPeriods) == 0 {
		return taskstore.HistoryObservation{}, taskstore.ErrInvalid
	}
	ref, err := r.operationResult(ctx, a, "history_observation", "tool")
	if err != nil {
		return taskstore.HistoryObservation{}, err
	}
	metrics, err := r.toolData(ctx, a, ref)
	if err != nil {
		return taskstore.HistoryObservation{}, err
	}
	state := "ready"
	if plan.Eligibility.State == "financial" {
		state = "financial_display_only"
	} else if plan.Eligibility.State != "nonfinancial" {
		state = "eligibility_unconfirmed"
	}
	var rules json.RawMessage
	if state == "ready" {
		rules, err = json.Marshal(map[string]any{"schema_version": "history-rule-projection.1.0", "rules": metrics["rules"], "analysis_quality": metrics["analysis_quality"], "effective_hash": metrics["effective_hash"], "signal_hash": metrics["signal_hash"]})
		if err != nil {
			return taskstore.HistoryObservation{}, err
		}
	}
	return taskstore.HistoryObservation{PeriodEnd: plan.DisplayPeriods[0], EffectiveHash: str(metrics, "effective_hash"), SignalHash: str(metrics, "signal_hash"), FrozenRef: in.ReceiptRef, FrozenSize: in.ReceiptSize, State: state, Rules: rules}, nil
}
