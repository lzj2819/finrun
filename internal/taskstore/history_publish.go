package taskstore

import (
	"context"
	"encoding/json"
	"errors"
	"github.com/jackc/pgx/v5"
)

// Called under admission before run/attempt locks, matching the old lock order.
func (s *Store) lockHistoryPublicationMonitor(ctx context.Context, tx pgx.Tx, attempt string) (*HistoryMonitor, error) {
	var mid, vid, owner string
	err := tx.QueryRow(ctx, `SELECT r.monitor_id,r.monitor_version_id,r.owner_id FROM app.runs r JOIN app.attempts a ON a.run_id=r.id WHERE a.id=$1 AND r.deployment=$2 AND r.input_contract='history.1' AND r.pipeline_kind='history_research'`, attempt, s.deployment).Scan(&mid, &vid, &owner)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	if mid == "" {
		return nil, nil
	}
	m, err := s.historyMonitorForUpdate(ctx, tx, owner, mid)
	if err != nil {
		return nil, err
	}
	var value string
	if err = tx.QueryRow(ctx, `SELECT id FROM app.history_monitor_versions WHERE id=$1 AND monitor_id=$2 FOR UPDATE`, vid, mid).Scan(&value); err != nil {
		return nil, err
	}
	if err = tx.QueryRow(ctx, `SELECT version_id FROM app.history_monitor_analysis_slots WHERE monitor_id=$1 AND version_id=$2 AND config_hash=$3 FOR UPDATE`, mid, vid, m.ConfigHash).Scan(&value); err != nil {
		return nil, err
	}
	return &m, nil
}
func (s *Store) publishHistoryMonitor(ctx context.Context, tx pgx.Tx, m HistoryMonitor, a Attempt, report Report) error {
	projection, err := ParseHistoryRules(report.HistoryRules)
	if err != nil {
		return err
	}
	_, config := HistoryMonitorConfig()
	if m.ConfigHash != config || m.OwnerID != a.Run.OwnerID || m.ID != a.Run.MonitorID || a.Run.SecurityID != m.SecurityID {
		return ErrConflict
	}
	version, err := scanHistoryJSON[HistoryMonitorVersion](tx.QueryRow(ctx, `SELECT to_jsonb(v) FROM app.history_monitor_versions v WHERE id=$1 AND monitor_id=$2`, a.Run.MonitorVersionID, m.ID))
	if err != nil {
		return err
	}
	if version.EffectiveHash != projection.EffectiveHash || !historyRulesEqual(version.Rules, report.HistoryRules) {
		return ErrConflict
	}
	publication := map[string]any{}
	bootstrap, err := migrationBootstrap(ctx, tx, m.ID, version.ID)
	if err != nil {
		return err
	}
	if bootstrap {
		if err = tx.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM app.history_monitor_migrations WHERE monitor_id=$1 AND version_id=$2 AND research_run_id=$3 AND status='researching')`, m.ID, version.ID, a.RunID).Scan(&bootstrap); err != nil {
			return err
		}
	}
	late := false
	if m.LatestDiscovered != "" {
		latest, err := scanHistoryJSON[HistoryMonitorVersion](tx.QueryRow(ctx, `SELECT to_jsonb(v) FROM app.history_monitor_versions v WHERE id=$1`, m.LatestDiscovered))
		if err != nil {
			return err
		}
		late = version.PeriodEnd < latest.PeriodEnd || version.PeriodEnd == latest.PeriodEnd && version.Sequence < latest.Sequence
	}
	for _, rule := range projection.Rules {
		b, readErr := scanHistoryJSON[HistoryBaseline](tx.QueryRow(ctx, `SELECT to_jsonb(b) FROM app.history_rule_baselines b WHERE monitor_id=$1 AND rule_id=$2 AND comparison_scope=$3 AND rules_version=$4 FOR UPDATE`, m.ID, rule.ID, rule.Scope, rule.Version))
		if readErr != nil && !errors.Is(readErr, ErrNotFound) {
			return readErr
		}
		// New scopes retain all older-domain attention; neither an unknown result
		// nor a changed scope may clear a different baseline row.
		var otherScope bool
		if readErr != nil {
			if err = tx.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM app.history_rule_baselines WHERE monitor_id=$1 AND rule_id=$2 AND (comparison_scope<>$3 OR rules_version<>$4))`, m.ID, rule.ID, rule.Scope, rule.Version).Scan(&otherScope); err != nil {
				return err
			}
		}
		input := RuleDecisionInput{
			Disabled:   !m.Enabled && !bootstrap,
			Removed:    m.RemovedAt != nil,
			Late:       late,
			RuleState:  rule.State,
			HasBaseline: readErr == nil,
			OlderVersion: readErr == nil && (version.PeriodEnd < b.PeriodEnd || version.PeriodEnd == b.PeriodEnd && version.Sequence < b.Sequence),
			OtherScopeBaseline: otherScope,
		}
		if input.HasBaseline {
			input.BaselineState = b.State
		}
		decision := DecideRulePublication(input)
		evidence, _ := json.Marshal(rule)
		hash := digest(string(evidence))
		payload := map[string]any{"rule_id": rule.ID, "state": rule.State, "comparison_domain": rule.Scope, "rules_version": rule.Version, "evidence_hash": hash, "analysis_quality": projection.Quality, "generation_baselines": json.RawMessage(a.Run.GenerationRuleBaselines), "publication_baseline": nil, "advanced": decision.Advance}
		if readErr == nil {
			payload["publication_baseline"] = b
		}
		publication[rule.ID] = payload
		if decision.Advance {
			_, err = tx.Exec(ctx, `INSERT INTO app.history_rule_baselines(monitor_id,rule_id,comparison_scope,rules_version,version_id,run_id,period_end,period_seq,state,evidence_hash) VALUES($1,$2,$3,$4,$5,$6,$7::date,$8,$9,$10) ON CONFLICT(monitor_id,rule_id,comparison_scope,rules_version) DO UPDATE SET version_id=$5,run_id=$6,period_end=$7::date,period_seq=$8,state=$9,evidence_hash=$10,updated_at=clock_timestamp()`, m.ID, rule.ID, rule.Scope, rule.Version, version.ID, a.RunID, version.PeriodEnd, version.Sequence, rule.State, hash)
			if err != nil {
				return err
			}
		}
		if err = historyMonitorEvent(ctx, tx, m.ID, "rule:"+a.RunID+":"+rule.ID, decision.Kind, version.ID, a.RunID, rule.ID, payload); err != nil {
			return err
		}
	}
	_, err = tx.Exec(ctx, `UPDATE app.history_monitor_analysis_slots SET successful_report_id=$4 WHERE monitor_id=$1 AND version_id=$2 AND config_hash=$3 AND active_run_id=$5`, m.ID, version.ID, m.ConfigHash, report.JSONRef, a.RunID)
	if err != nil {
		return err
	}
	if (m.Enabled || bootstrap) && m.RemovedAt == nil {
		_, err = tx.Exec(ctx, `UPDATE app.history_monitors m SET latest_successful_version_id=$2 WHERE id=$1 AND (latest_successful_version_id='' OR EXISTS(SELECT 1 FROM app.history_monitor_versions old WHERE old.id=m.latest_successful_version_id AND (old.period_end<$3::date OR old.period_end=$3::date AND old.period_seq<=$4)))`, m.ID, version.ID, version.PeriodEnd, version.Sequence)
		if err != nil {
			return err
		}
	}
	if bootstrap {
		if _, err = tx.Exec(ctx, `UPDATE app.history_monitor_migrations SET status='completed',updated_at=clock_timestamp() WHERE monitor_id=$1 AND research_run_id=$2 AND status='researching'`, m.ID, a.RunID); err != nil {
			return err
		}
	}
	return historyMonitorEvent(ctx, tx, m.ID, "published:"+a.RunID, "analysis_published", version.ID, a.RunID, "", map[string]any{"report_ref": report.JSONRef, "quality": report.Quality, "publication_rules": publication})
}
