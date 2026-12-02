package taskstore

import (
	"context"
	"errors"
	"strings"

	"github.com/jackc/pgx/v5"
)

var monitorRuleIDs = []string{"R-01", "R-02", "R-03", "R-04"}

func validRuleProjection(states map[string]string, scope string) bool {
	if len(states) != 4 || len(scope) < 1 || len(scope) > 512 || strings.ContainsAny(scope, "\x00\r\n") {
		return false
	}
	for _, id := range monitorRuleIDs {
		state := states[id]
		if state != "triggered" && state != "not_triggered" && state != "unknown" {
			return false
		}
	}
	return true
}

// Mapping is immutable from admission. Read it before taking any run lock,
// then acquire monitor/version/slot before identity's run -> attempt locks.
func (s *Store) lockPublicationMonitor(ctx context.Context, tx pgx.Tx, attemptID string) (*Monitor, error) {
	var mid, vid, contract string
	if err := tx.QueryRow(ctx, `SELECT r.monitor_id,r.monitor_version_id,r.input_contract FROM app.attempts a JOIN app.runs r ON r.id=a.run_id WHERE a.id=$1 AND r.deployment=$2`, attemptID, s.deployment).Scan(&mid, &vid, &contract); err != nil {
		if errors.Is(err, pgx.ErrNoRows) {
			return nil, ErrUnauthorized
		}
		return nil, err
	}
	if contract != "legacy" {
		return nil, nil
	}
	if mid == "" {
		return nil, nil
	}
	m, err := scanMonitor(tx.QueryRow(ctx, `SELECT `+monitorCols+` FROM app.monitors WHERE id=$1 AND deployment=$2 FOR UPDATE`, mid, s.deployment))
	if err != nil {
		return nil, err
	}
	var exists string
	if err = tx.QueryRow(ctx, `SELECT id FROM app.monitor_versions WHERE monitor_id=$1 AND id=$2 FOR UPDATE`, mid, vid).Scan(&exists); err != nil {
		return nil, err
	}
	if err = tx.QueryRow(ctx, `SELECT version_id FROM app.monitor_analysis_slots WHERE monitor_id=$1 AND version_id=$2 AND config_hash=$3 FOR UPDATE`, mid, vid, m.Config.Hash()).Scan(&exists); err != nil {
		return nil, err
	}
	return &m, nil
}

func (s *Store) publishMonitor(ctx context.Context, tx pgx.Tx, m Monitor, a Attempt, report Report) error {
	if a.Run.Origin != "monitor" || m.OwnerID != a.Run.OwnerID || m.CompanyCode != a.Run.CompanyCode || m.SourceMode != a.Run.SourceMode || a.Run.MonitorID != m.ID || !validRuleProjection(report.RuleStates, report.ComparisonScope) || report.ComparisonBaselineReportID != a.Run.ComparisonBaselineReportID {
		return ErrConflict
	}
	tag, err := tx.Exec(ctx, `UPDATE app.monitor_analysis_slots SET successful_report_id=$4 WHERE monitor_id=$1 AND version_id=$2 AND config_hash=$3 AND active_run_id=$4`, m.ID, a.Run.MonitorVersionID, m.Config.Hash(), a.RunID)
	if err != nil {
		return err
	}
	if tag.RowsAffected() != 1 {
		return ErrConflict
	}
	if m.RemovedAt != nil {
		return nil
	}
	newer, err := newerMonitorVersion(ctx, tx, a.Run.MonitorVersionID, m.LatestSuccessfulVersionID)
	if err != nil {
		return err
	}
	if newer {
		if _, err = tx.Exec(ctx, `UPDATE app.monitors SET latest_successful_version_id=$2,updated_at=clock_timestamp() WHERE id=$1`, m.ID, a.Run.MonitorVersionID); err != nil {
			return err
		}
	}
	payload := map[string]any{"report_ref": report.JSONRef, "quality": report.Quality, "generation_baseline_report_id": a.Run.ComparisonBaselineReportID, "publication_baseline_report_id": m.BaselineReportID}
	if report.Quality == "partial" {
		return monitorEvent(ctx, tx, m.ID, "partial_completed", a.Run.MonitorVersionID, a.RunID, m.BaselineReportID, "", payload)
	}
	advance, err := newerMonitorVersion(ctx, tx, a.Run.MonitorVersionID, m.BaselineVersionID)
	if err != nil {
		return err
	}
	if !advance {
		return monitorEvent(ctx, tx, m.ID, "historical_completed", a.Run.MonitorVersionID, a.RunID, m.BaselineReportID, "", payload)
	}
	if m.BaselineReportID == "" {
		if err = monitorEvent(ctx, tx, m.ID, "baseline_established", a.Run.MonitorVersionID, a.RunID, "", "", payload); err != nil {
			return err
		}
	} else {
		baseline, e := scanReport(tx.QueryRow(ctx, `SELECT `+reportCols+` FROM app.reports WHERE run_id=$1`, m.BaselineReportID))
		if e != nil {
			return e
		}
		if !validRuleProjection(baseline.RuleStates, baseline.ComparisonScope) {
			return ErrConflict
		}
		for _, rule := range monitorRuleIDs {
			previous, current := baseline.RuleStates[rule], report.RuleStates[rule]
			kind := ""
			if baseline.ComparisonScope != report.ComparisonScope || previous == "unknown" || current == "unknown" {
				kind = "rule_incomparable"
			} else if previous == "not_triggered" && current == "triggered" {
				kind = "rule_added"
			} else if previous == "triggered" && current == "triggered" {
				kind = "rule_persisted"
			} else if previous == "triggered" && current == "not_triggered" {
				kind = "rule_resolved"
			}
			if kind != "" {
				if err = monitorEvent(ctx, tx, m.ID, kind, a.Run.MonitorVersionID, a.RunID, m.BaselineReportID, rule, map[string]string{"previous_state": previous, "current_state": current, "generation_baseline_report_id": a.Run.ComparisonBaselineReportID, "publication_baseline_report_id": m.BaselineReportID, "comparison_scope": report.ComparisonScope}); err != nil {
					return err
				}
			}
		}
	}
	if err = monitorEvent(ctx, tx, m.ID, "analysis_completed", a.Run.MonitorVersionID, a.RunID, m.BaselineReportID, "", payload); err != nil {
		return err
	}
	_, err = tx.Exec(ctx, `UPDATE app.monitors SET baseline_report_id=$2,baseline_version_id=$3,updated_at=clock_timestamp() WHERE id=$1`, m.ID, a.RunID, a.Run.MonitorVersionID)
	return err
}
