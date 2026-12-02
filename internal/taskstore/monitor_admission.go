package taskstore

import (
	"context"
	"encoding/json"
	"time"

	"github.com/jackc/pgx/v5"
)

func (s *Store) AdmitMonitorVersion(ctx context.Context, owner, monitorID, versionID string, in MonitorRunInput) (Run, bool, error) {
	if !in.Pins.valid() || !in.Config.valid() || in.Pins.WorkflowVersion != in.Config.WorkflowVersion || in.Pins.RulesVersion != in.Config.RulesVersion {
		return Run{}, false, ErrInvalid
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return Run{}, false, err
	}
	defer tx.Rollback(ctx)
	if _, err = s.lockMeta(ctx, tx); err != nil {
		return Run{}, false, err
	}
	m, err := s.monitorForUpdate(ctx, tx, owner, monitorID)
	if err != nil {
		return Run{}, false, err
	}
	if !m.Enabled || m.RemovedAt != nil {
		return Run{}, false, ErrMonitorDisabled
	}
	if m.Config != in.Config {
		return Run{}, false, ErrIncompatible
	}
	v, err := scanMonitorVersion(tx.QueryRow(ctx, `SELECT `+monitorVersionCols+` FROM app.monitor_versions WHERE id=$1 AND monitor_id=$2 FOR UPDATE`, versionID, monitorID))
	if err != nil {
		return Run{}, false, err
	}
	if v.State != "ready" {
		return Run{}, false, ErrConflict
	}
	if _, err = tx.Exec(ctx, `INSERT INTO app.monitor_analysis_slots(monitor_id,version_id,config_hash) VALUES($1,$2,$3) ON CONFLICT DO NOTHING`, monitorID, versionID, in.Config.Hash()); err != nil {
		return Run{}, false, err
	}
	var runID, successful, lastCheck string
	if err = tx.QueryRow(ctx, `SELECT active_run_id,successful_report_id,last_check_id FROM app.monitor_analysis_slots WHERE monitor_id=$1 AND version_id=$2 AND config_hash=$3 FOR UPDATE`, monitorID, versionID, in.Config.Hash()).Scan(&runID, &successful, &lastCheck); err != nil {
		return Run{}, false, err
	}
	checkID := ""
	var checkFinished time.Time
	err = tx.QueryRow(ctx, `SELECT id,finished_at FROM app.monitor_checks WHERE monitor_id=$1 AND version_id=$2 AND status='succeeded' ORDER BY finished_at DESC,id DESC LIMIT 1`, monitorID, versionID).Scan(&checkID, &checkFinished)
	if err != nil && err != pgx.ErrNoRows {
		return Run{}, false, err
	}
	if runID != "" {
		old, e := scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE id=$1 AND deployment=$2 AND owner_id=$3 FOR UPDATE`, runID, s.deployment, owner))
		if e != nil {
			return Run{}, false, e
		}
		if successful != "" || old.Status == "succeeded" {
			if !in.ForceRetry || old.ReportQuality != "partial" {
				return old, false, nil
			}
		} else if old.Status != "failed" && old.Status != "cancelled" {
			return old, false, nil
		}
		if !in.ForceRetry && (checkID == "" || checkID == lastCheck || !checkFinished.After(old.UpdatedAt)) {
			return old, false, nil
		}
		if err = quiescent(ctx, tx, runID); err != nil {
			return Run{}, false, err
		}
	}
	if !hashPattern.MatchString(v.FrozenInputRef) || v.FrozenInputSize <= 0 {
		return Run{}, false, ErrConflict
	}
	var queued int
	if err = tx.QueryRow(ctx, `SELECT count(*) FROM app.runs WHERE deployment=$1 AND status='queued'`, s.deployment).Scan(&queued); err != nil {
		return Run{}, false, err
	}
	if queued >= QueueCapacity {
		return Run{}, false, ErrQueueFull
	}
	id, err := newID("r_")
	if err != nil {
		return Run{}, false, err
	}
	pins, _ := json.Marshal(in.Pins)
	inputHash := digest(monitorID + "\x00" + versionID + "\x00" + in.Config.Hash() + "\x00" + v.FrozenInputRef + "\x00" + m.BaselineReportID)
	if _, err = tx.Exec(ctx, `INSERT INTO app.runs(id,deployment,owner_id,request_key,input_hash,company_code,exchange_hint,source_mode,status,version_pins,origin,monitor_id,monitor_version_id,frozen_input_ref,frozen_input_size,comparison_baseline_report_id) VALUES($1,$2,$3,$4,$5,$6,$7,$8,'queued',$9::jsonb,'monitor',$10,$11,$12,$13,$14)`, id, s.deployment, owner, "monitor:"+id, inputHash, m.CompanyCode, m.ExchangeHint, m.SourceMode, string(pins), monitorID, versionID, v.FrozenInputRef, v.FrozenInputSize, m.BaselineReportID); err != nil {
		return Run{}, false, err
	}
	if _, err = tx.Exec(ctx, `UPDATE app.monitor_analysis_slots SET active_run_id=$4,successful_report_id='',last_check_id=$5 WHERE monitor_id=$1 AND version_id=$2 AND config_hash=$3`, monitorID, versionID, in.Config.Hash(), id, checkID); err != nil {
		return Run{}, false, err
	}
	if err = event(ctx, tx, id, "queued", map[string]string{"source_mode": m.SourceMode, "origin": "monitor", "monitor_id": monitorID, "monitor_version_id": versionID, "comparison_baseline_report_id": m.BaselineReportID}); err != nil {
		return Run{}, false, err
	}
	r, err := scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE id=$1`, id))
	if err != nil {
		return Run{}, false, err
	}
	return r, true, tx.Commit(ctx)
}

func (s *Store) seedMonitor(ctx context.Context, tx pgx.Tx, m Monitor, in MonitorSeed) error {
	v, err := observeVersion(ctx, tx, m, in.Version)
	if err != nil {
		return err
	}
	r, err := scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE deployment=$1 AND owner_id=$2 AND id=$3 FOR UPDATE`, s.deployment, m.OwnerID, in.ReportRunID))
	if err != nil {
		return err
	}
	if r.Status != "succeeded" || r.ReportQuality != "complete" || r.ReportRef != in.ReportRef || r.CompanyCode != m.CompanyCode || r.SourceMode != m.SourceMode {
		return ErrConflict
	}
	if r.VersionPins != (VersionPins{}) && (r.VersionPins.RulesVersion != m.Config.RulesVersion || r.VersionPins.WorkflowVersion != m.Config.WorkflowVersion) {
		return ErrIncompatible
	}
	report, err := scanReport(tx.QueryRow(ctx, `SELECT `+reportCols+` FROM app.reports WHERE run_id=$1`, r.ID))
	if err != nil {
		return err
	}
	if report.JSONRef != in.ReportRef || report.Quality != "complete" {
		return ErrConflict
	}
	if len(report.RuleStates) > 0 && (report.ComparisonScope != in.ComparisonScope || !sameRuleStates(report.RuleStates, in.RuleStates)) {
		return ErrConflict
	}
	rules, _ := json.Marshal(in.RuleStates)
	if _, err = tx.Exec(ctx, `UPDATE app.reports SET rule_states=$2::jsonb,comparison_scope=$3 WHERE run_id=$1`, r.ID, string(rules), in.ComparisonScope); err != nil {
		return err
	}
	if _, err = tx.Exec(ctx, `INSERT INTO app.monitor_analysis_slots(monitor_id,version_id,config_hash,active_run_id,successful_report_id) VALUES($1,$2,$3,$4,$4)`, m.ID, v.ID, m.Config.Hash(), r.ID); err != nil {
		return err
	}
	_, err = tx.Exec(ctx, `UPDATE app.monitors SET latest_discovered_version_id=$2,latest_successful_version_id=$2,baseline_version_id=$2,baseline_report_id=$3 WHERE id=$1`, m.ID, v.ID, r.ID)
	return err
}

// GetMonitorVersion is a trusted immutable-input lookup; public callers use
// MonitorVersions, which applies owner checks before returning any metadata.
func (s *Store) GetMonitorVersion(ctx context.Context, owner, monitorID, versionID string) (MonitorVersion, error) {
	if _, err := s.GetMonitor(ctx, owner, monitorID); err != nil {
		return MonitorVersion{}, err
	}
	return scanMonitorVersion(s.pool.QueryRow(ctx, `SELECT `+monitorVersionCols+` FROM app.monitor_versions WHERE monitor_id=$1 AND id=$2`, monitorID, versionID))
}
