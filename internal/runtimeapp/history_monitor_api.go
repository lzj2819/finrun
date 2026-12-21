package runtimeapp

import (
	"context"
	"encoding/json"
	"errors"
	"finrun/internal/taskapi"
	"finrun/internal/taskstore"
)

func historyMonitorAPIError(err error) error {
	if errors.Is(err, taskstore.ErrCheckCooldown) {
		return taskapi.ErrMonitorCooldown
	}
	if errors.Is(err, taskstore.ErrMonitorLimit) {
		return taskapi.ErrMonitorLimit
	}
	if errors.Is(err, taskstore.ErrMonitorDisabled) {
		return taskapi.ErrMonitorPaused
	}
	return apiError(err)
}
func publicHistoryMonitor(m taskstore.HistoryMonitor) map[string]any {
	_, policy := taskstore.HistoryMonitorConfig()
	return map[string]any{"id": m.ID, "market": m.Market, "code": m.Code, "exchange": m.Exchange, "security_id": m.SecurityID, "enabled": m.Enabled, "removed_at": m.RemovedAt, "pending_trigger": m.PendingTrigger, "latest_discovered_version_id": m.LatestDiscovered, "latest_successful_version_id": m.LatestSuccessful, "last_checked_at": m.LastChecked, "last_success_at": m.LastSuccess, "last_error_code": m.LastError, "created_at": m.CreatedAt, "updated_at": m.UpdatedAt, "compatible": m.ConfigHash == policy}
}
func (s controlStore) CreateHistoryMonitor(ctx context.Context, owner string, in taskapi.HistoryMonitorSubmit) (any, bool, error) {
	if !s.runtime.cfg.HistoryEnabled || !s.runtime.cfg.MonitorEnabled {
		return nil, false, taskapi.ErrNotFound
	}
	if in.ReportRunID != "" {
		if in.QueryID != "" {
			return nil, false, taskapi.ErrInvalidInput
		}
		return s.followReport(ctx, owner, in.ReportRunID, in.RequestKey)
	}
	run, err := s.historyRun(ctx, owner, in.QueryID)
	if err != nil {
		return nil, false, err
	}
	if run.Status != "succeeded" {
		return nil, false, taskapi.ErrConflict
	}
	m, created, err := s.tasks.CreateHistoryMonitor(ctx, owner, in.RequestKey, in.QueryID)
	return publicHistoryMonitor(m), !created, historyMonitorAPIError(err)
}
func (s controlStore) ListHistoryMonitors(ctx context.Context, owner string, removed bool) (any, error) {
	if !s.runtime.cfg.HistoryEnabled {
		return nil, taskapi.ErrNotFound
	}
	rows, err := s.tasks.ListHistoryMonitors(ctx, owner, removed)
	if err != nil {
		return nil, apiError(err)
	}
	var used int
	if err = s.runtime.pool.QueryRow(ctx, `SELECT count(*) FROM app.history_monitors WHERE deployment=$1 AND owner_id=$2 AND removed_at IS NULL`, s.runtime.cfg.Deployment, owner).Scan(&used); err != nil {
		return nil, err
	}
	out := []map[string]any{}
	names, err := s.monitorNames(ctx, owner, rows)
	if err != nil {
		return nil, err
	}
	for _, m := range rows {
		item := publicHistoryMonitor(m)
		item["company_name"] = names[m.SecurityID]
		out = append(out, item)
	}
	migrations, err := s.tasks.HistoryMonitorMigrations(ctx, owner)
	if err != nil {
		return nil, apiError(err)
	}
	return map[string]any{"monitors": out, "capacity_used": used, "capacity_limit": 10, "migrations": migrations}, nil
}
func (s controlStore) GetHistoryMonitor(ctx context.Context, owner, id string) (any, error) {
	if !s.runtime.cfg.HistoryEnabled {
		return nil, taskapi.ErrNotFound
	}
	m, err := s.tasks.GetHistoryMonitor(ctx, owner, id)
	if err != nil {
		return nil, apiError(err)
	}
	versions, err := s.tasks.HistoryMonitorVersions(ctx, owner, id)
	if err != nil {
		return nil, apiError(err)
	}
	// Active attempts may change after publication. Link successful reports by
	// their immutable reference within this monitor, version and owner.
	ids := []string{m.LatestSuccessful}
	for _, v := range versions {
		ids = append(ids, v.ID)
	}
	slots, err := s.runtime.pool.Query(ctx, `SELECT a.version_id,coalesce(r.id,''),coalesce(r.status,''),a.successful_report_id,
 coalesce(p.id,''),v.period_end::text
 FROM app.history_monitor_analysis_slots a JOIN app.history_monitor_versions v ON v.monitor_id=a.monitor_id AND v.id=a.version_id
 LEFT JOIN app.runs r ON r.id=a.active_run_id AND r.monitor_id=a.monitor_id AND r.monitor_version_id=a.version_id AND r.owner_id=$4 AND r.deployment=$5
 LEFT JOIN app.runs p ON p.monitor_id=a.monitor_id AND p.monitor_version_id=a.version_id AND p.owner_id=$4 AND p.deployment=$5
 AND p.status='succeeded' AND p.report_ref=a.successful_report_id AND a.successful_report_id<>''
 WHERE a.monitor_id=$1 AND a.version_id=ANY($2) AND a.config_hash=$3`, id, ids, m.ConfigHash, owner, s.runtime.cfg.Deployment)
	if err != nil {
		return nil, err
	}
	type link struct{ active, status, ref, published, period string }
	links := map[string]link{}
	for slots.Next() {
		var vid string
		var l link
		if err = slots.Scan(&vid, &l.active, &l.status, &l.ref, &l.published, &l.period); err != nil {
			slots.Close()
			return nil, err
		}
		links[vid] = l
	}
	slots.Close()
	if err = slots.Err(); err != nil {
		return nil, err
	}
	last := links[m.LatestSuccessful]
	out := []map[string]any{}
	for _, v := range versions {
		l := links[v.ID]
		out = append(out, map[string]any{"id": v.ID, "period_end": v.PeriodEnd, "period_seq": v.Sequence, "effective_hash": v.EffectiveHash, "state": v.State, "discovered_at": v.DiscoveredAt, "run_id": l.active, "report_run_id": l.published, "report_ref": l.ref, "analysis_status": l.status})
	}
	baselineRows, err := s.runtime.pool.Query(ctx, `SELECT to_jsonb(b)||jsonb_build_object('comparison_details',(SELECT x->'domain' FROM jsonb_array_elements(p.history_rule_projection->'rules') x WHERE x->>'rule_id'=b.rule_id AND x->>'comparison_domain'=b.comparison_scope LIMIT 1)) FROM app.history_rule_baselines b LEFT JOIN app.reports p ON p.run_id=b.run_id WHERE b.monitor_id=$1 ORDER BY b.rule_id,b.comparison_scope,b.rules_version`, id)
	if err != nil {
		return nil, err
	}
	baselines := []any{}
	for baselineRows.Next() {
		var raw []byte
		if err = baselineRows.Scan(&raw); err != nil {
			baselineRows.Close()
			return nil, err
		}
		var v any
		if err = json.Unmarshal(raw, &v); err != nil {
			baselineRows.Close()
			return nil, err
		}
		baselines = append(baselines, v)
	}
	baselineRows.Close()
	if err = baselineRows.Err(); err != nil {
		return nil, err
	}
	checks, err := s.runtime.pool.Query(ctx, `SELECT id,trigger,status,started_at,finished_at,version_id,error_code FROM app.history_monitor_checks WHERE monitor_id=$1 ORDER BY started_at DESC,id DESC LIMIT 20`, id)
	if err != nil {
		return nil, err
	}
	recent := []any{}
	for checks.Next() {
		values, err := checks.Values()
		if err != nil {
			checks.Close()
			return nil, err
		}
		recent = append(recent, map[string]any{"id": values[0], "trigger": values[1], "status": values[2], "started_at": values[3], "finished_at": values[4], "version_id": values[5], "error_code": values[6]})
	}
	checks.Close()
	if err = checks.Err(); err != nil {
		return nil, err
	}
	migrations, err := s.tasks.HistoryMonitorMigrations(ctx, owner)
	if err != nil {
		return nil, apiError(err)
	}
	linked := []taskstore.HistoryMonitorMigration{}
	for _, j := range migrations {
		if j.MonitorID == id {
			linked = append(linked, j)
		}
	}
	return map[string]any{"monitor": publicHistoryMonitor(m), "published_run_id": last.published, "published_period": last.period, "versions": out, "rule_baselines": baselines, "checks": recent, "migrations": linked}, nil
}
func (s controlStore) MutateHistoryMonitor(ctx context.Context, owner, id, action string) (any, error) {
	if !s.runtime.cfg.HistoryEnabled {
		return nil, taskapi.ErrNotFound
	}
	if action == "check" {
		c, _, err := s.tasks.BeginHistoryCheck(ctx, owner, id, "manual")
		if err != nil {
			return nil, historyMonitorAPIError(err)
		}
		return map[string]any{"check": c}, nil
	}
	m, err := s.tasks.MutateHistoryMonitor(ctx, owner, id, action)
	return map[string]any{"monitor": publicHistoryMonitor(m)}, historyMonitorAPIError(err)
}
func (s controlStore) HistoryMonitorEvents(ctx context.Context, owner, id string, after int64, limit int) (any, error) {
	if !s.runtime.cfg.HistoryEnabled {
		return nil, taskapi.ErrNotFound
	}
	if _, err := s.tasks.GetHistoryMonitor(ctx, owner, id); err != nil {
		return nil, apiError(err)
	}
	rows, err := s.runtime.pool.Query(ctx, `SELECT id,kind,version_id,run_id,rule_id,payload,created_at FROM app.history_monitor_events WHERE monitor_id=$1 AND id>$2 ORDER BY id LIMIT $3`, id, after, limit)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []any{}
	for rows.Next() {
		values, err := rows.Values()
		if err != nil {
			return nil, err
		}
		out = append(out, map[string]any{"seq": values[0], "kind": values[1], "version_id": values[2], "run_id": values[3], "rule_id": values[4], "payload": values[5], "created_at": values[6]})
	}
	return out, rows.Err()
}
