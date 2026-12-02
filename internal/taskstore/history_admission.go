package taskstore

import (
	"context"
	"encoding/json"
	"errors"
	"github.com/jackc/pgx/v5"
)

func (s *Store) AdmitHistoryVersion(ctx context.Context, owner, monitorID, versionID string, pins VersionPins) (Run, bool, error) {
	if !pins.valid() || pins.WorkflowVersion != "finrun-history-agent.1.0" {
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
	m, err := s.historyMonitorForUpdate(ctx, tx, owner, monitorID)
	if err != nil {
		return Run{}, false, err
	}
	bootstrap, err := migrationBootstrap(ctx, tx, monitorID, versionID)
	if err != nil {
		return Run{}, false, err
	}
	var blocked bool
	if err = tx.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM app.history_monitor_migrations WHERE monitor_id=$1 AND (status IN ('checking','awaiting_model_approval','failed') OR status IN ('baseline_pending','researching') AND NOT $2))`, monitorID, migrationPinsAllowed(pins)).Scan(&blocked); err != nil {
		return Run{}, false, err
	}
	if blocked {
		return Run{}, false, ErrIncompatible
	}
	if (!m.Enabled && !bootstrap) || m.RemovedAt != nil {
		return Run{}, false, ErrMonitorDisabled
	}
	_, expected := HistoryMonitorConfig()
	if m.ConfigHash != expected {
		return Run{}, false, ErrIncompatible
	}
	v, err := scanHistoryJSON[HistoryMonitorVersion](tx.QueryRow(ctx, `SELECT to_jsonb(v) FROM app.history_monitor_versions v WHERE id=$1 AND monitor_id=$2 FOR UPDATE`, versionID, monitorID))
	if err != nil {
		return Run{}, false, err
	}
	if v.State != "ready" {
		return Run{}, false, ErrConflict
	}
	projection, err := ParseHistoryRules(v.Rules)
	if err != nil {
		return Run{}, false, err
	}
	var existing string
	err = tx.QueryRow(ctx, `SELECT active_run_id FROM app.history_monitor_analysis_slots WHERE monitor_id=$1 AND version_id=$2 AND config_hash=$3 FOR UPDATE`, monitorID, versionID, m.ConfigHash).Scan(&existing)
	if err == nil && existing != "" {
		old, err := scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE id=$1 AND owner_id=$2 AND deployment=$3`, existing, owner, s.deployment))
		return old, false, err
	}
	if err != nil && !errors.Is(err, pgx.ErrNoRows) {
		return Run{}, false, err
	}
	var queued int
	if err = tx.QueryRow(ctx, `SELECT count(*) FROM app.runs WHERE deployment=$1 AND status='queued'`, s.deployment).Scan(&queued); err != nil {
		return Run{}, false, err
	}
	if queued >= QueueCapacity {
		return Run{}, false, ErrQueueFull
	}
	baselines := map[string]any{}
	for _, rule := range projection.Rules {
		b, err := scanHistoryJSON[HistoryBaseline](tx.QueryRow(ctx, `SELECT to_jsonb(b) FROM app.history_rule_baselines b WHERE monitor_id=$1 AND rule_id=$2 AND comparison_scope=$3 AND rules_version=$4 FOR UPDATE`, monitorID, rule.ID, rule.Scope, rule.Version))
		if err == nil {
			baselines[rule.ID] = b
		} else if !errors.Is(err, ErrNotFound) {
			return Run{}, false, err
		}
	}
	rawBaseline, _ := json.Marshal(baselines)
	rawPins, _ := json.Marshal(pins)
	request := HistoryRequest{Market: m.Market, Code: m.Code}
	hint := ""
	if m.Market == "CN" {
		hint = m.Exchange
		request.Code += "." + hint
	}
	rawRequest, _ := json.Marshal(request)
	id, err := newID("h_")
	if err != nil {
		return Run{}, false, err
	}
	researchBudget := BudgetFor("history_research")
	_, err = tx.Exec(ctx, `INSERT INTO app.runs(id,deployment,owner_id,request_key,input_hash,company_code,exchange_hint,source_mode,status,input_contract,pipeline_kind,market,security_id,history_request,version_pins,origin,monitor_id,monitor_version_id,frozen_input_ref,frozen_input_size,generation_rule_baselines,active_budget_us,model_budget_limit) VALUES($1,$2,$3,$4,$5,$6,$7,'online','queued','history.1','history_research',$8,$9,$10::jsonb,$11::jsonb,'monitor',$12,$13,$14,$15,$16::jsonb,$17,$18)`, id, s.deployment, owner, "history-monitor:"+id, digest(monitorID+"\x00"+versionID+"\x00"+m.ConfigHash), m.Code, hint, m.Market, m.SecurityID, string(rawRequest), string(rawPins), monitorID, versionID, v.FrozenRef, v.FrozenSize, string(rawBaseline), researchBudget.ActiveUS, researchBudget.ModelSends)
	if err != nil {
		return Run{}, false, err
	}
	_, err = tx.Exec(ctx, `INSERT INTO app.history_monitor_analysis_slots(monitor_id,version_id,config_hash,active_run_id) VALUES($1,$2,$3,$4) ON CONFLICT(monitor_id,version_id,config_hash) DO UPDATE SET active_run_id=$4`, monitorID, versionID, m.ConfigHash, id)
	if err != nil {
		return Run{}, false, err
	}
	if bootstrap {
		if _, err = tx.Exec(ctx, `UPDATE app.history_monitor_migrations SET status='researching',research_run_id=$3,updated_at=clock_timestamp() WHERE monitor_id=$1 AND version_id=$2 AND status='baseline_pending'`, monitorID, versionID, id); err != nil {
			return Run{}, false, err
		}
	}
	if err = event(ctx, tx, id, "queued", map[string]any{"monitor_id": monitorID, "version_id": versionID, "input_contract": HistoryContract, "generation_rule_baselines": baselines}); err != nil {
		return Run{}, false, err
	}
	if err = historyMonitorEvent(ctx, tx, monitorID, "analysis:"+versionID, "analysis_queued", versionID, id, "", baselines); err != nil {
		return Run{}, false, err
	}
	run, err := scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE id=$1`, id))
	if err != nil {
		return Run{}, false, err
	}
	return run, true, tx.Commit(ctx)
}

type HistoryPendingVersion struct{ OwnerID, MonitorID, VersionID, Market string }

func (s *Store) PendingHistoryVersions(ctx context.Context) ([]HistoryPendingVersion, error) {
	rows, err := s.pool.Query(ctx, `SELECT m.owner_id,m.id,v.id,m.market FROM app.history_monitors m JOIN app.history_monitor_versions v ON v.monitor_id=m.id LEFT JOIN app.history_monitor_analysis_slots s ON s.monitor_id=m.id AND s.version_id=v.id AND s.config_hash=m.config_hash WHERE m.deployment=$1 AND (m.enabled OR EXISTS(SELECT 1 FROM app.history_monitor_migrations j WHERE j.monitor_id=m.id AND j.version_id=v.id AND j.status='baseline_pending')) AND m.removed_at IS NULL AND v.state='ready' AND (s.active_run_id IS NULL OR s.active_run_id='') ORDER BY v.discovered_at,v.id LIMIT 100`, s.deployment)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []HistoryPendingVersion{}
	for rows.Next() {
		var v HistoryPendingVersion
		if err = rows.Scan(&v.OwnerID, &v.MonitorID, &v.VersionID, &v.Market); err != nil {
			return nil, err
		}
		out = append(out, v)
	}
	return out, rows.Err()
}
