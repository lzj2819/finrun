package taskstore

import (
	"context"
	"encoding/json"
	"errors"
	"strings"
	"time"

	"github.com/jackc/pgx/v5"
)

const monitorCols = `id,owner_id,company_code,exchange_hint,source_mode,enabled,removed_at,workflow_version,rules_version,analysis_version,latest_discovered_version_id,latest_successful_version_id,baseline_report_id,baseline_version_id,last_checked_at,last_success_at,last_check_state,last_check_version_id,last_error_code,last_error_at,created_at,updated_at`
const monitorVersionCols = `id,monitor_id,to_char(period_end,'YYYY-MM-DD'),announcement_identity,announcement_revision,effective_hash,frozen_input_ref,frozen_input_size,state,period_seq,discovered_at`

func scanMonitor(row pgx.Row) (Monitor, error) {
	var m Monitor
	err := row.Scan(&m.ID, &m.OwnerID, &m.CompanyCode, &m.ExchangeHint, &m.SourceMode, &m.Enabled, &m.RemovedAt, &m.Config.WorkflowVersion, &m.Config.RulesVersion, &m.Config.AnalysisVersion, &m.LatestDiscoveredVersionID, &m.LatestSuccessfulVersionID, &m.BaselineReportID, &m.BaselineVersionID, &m.LastCheckedAt, &m.LastSuccessAt, &m.LastCheckState, &m.LastCheckVersionID, &m.LastErrorCode, &m.LastErrorAt, &m.CreatedAt, &m.UpdatedAt)
	if errors.Is(err, pgx.ErrNoRows) {
		err = ErrNotFound
	}
	return m, err
}

func scanMonitorVersion(row pgx.Row) (MonitorVersion, error) {
	var v MonitorVersion
	err := row.Scan(&v.ID, &v.MonitorID, &v.PeriodEnd, &v.AnnouncementIdentity, &v.AnnouncementRevision, &v.EffectiveHash, &v.FrozenInputRef, &v.FrozenInputSize, &v.State, &v.PeriodSeq, &v.DiscoveredAt)
	if errors.Is(err, pgx.ErrNoRows) {
		err = ErrNotFound
	}
	return v, err
}

func (c MonitorConfig) valid() bool {
	return idPattern.MatchString(c.WorkflowVersion) && idPattern.MatchString(c.RulesVersion) && idPattern.MatchString(c.AnalysisVersion)
}
func (c MonitorConfig) Hash() string {
	return digest(c.WorkflowVersion + "\x00" + c.RulesVersion + "\x00" + c.AnalysisVersion)
}

func validObservation(in MonitorObservation, seed bool) bool {
	date, err := time.Parse("2006-01-02", in.PeriodEnd)
	if err != nil || date.Format("2006-01-02") != in.PeriodEnd || len(in.AnnouncementIdentity) < 1 || len(in.AnnouncementIdentity) > 512 || len(in.AnnouncementRevision) > 256 || strings.ContainsAny(in.AnnouncementIdentity+in.AnnouncementRevision, "\x00\r\n") {
		return false
	}
	if in.State == "ready" {
		return hashPattern.MatchString(in.EffectiveHash) && ((seed && in.FrozenInputRef == "" && in.FrozenInputSize == 0) || (hashPattern.MatchString(in.FrozenInputRef) && in.FrozenInputSize > 0 && in.FrozenInputSize <= 33554432))
	}
	return (in.State == "waiting_data" || in.State == "revision_unconfirmed") && in.EffectiveHash == "" && in.FrozenInputRef == "" && in.FrozenInputSize == 0
}

func (s *Store) monitorForUpdate(ctx context.Context, tx pgx.Tx, owner, id string) (Monitor, error) {
	return scanMonitor(tx.QueryRow(ctx, `SELECT `+monitorCols+` FROM app.monitors WHERE deployment=$1 AND owner_id=$2 AND id=$3 FOR UPDATE`, s.deployment, owner, id))
}

func (s *Store) CreateMonitor(ctx context.Context, owner string, in MonitorInput, seed *MonitorSeed) (Monitor, bool, error) {
	if !validInput(owner, "monitor", in.CompanyCode, in.SourceMode) || (in.ExchangeHint != "" && in.ExchangeHint != "SH" && in.ExchangeHint != "SZ") || !in.Config.valid() || (in.RequestKey != "" && !idPattern.MatchString(in.RequestKey)) {
		return Monitor{}, false, ErrInvalid
	}
	if seed != nil && (!idPattern.MatchString(seed.ReportRunID) || !hashPattern.MatchString(seed.ReportRef) || !validObservation(seed.Version, true) || seed.Version.State != "ready" || !validRuleProjection(seed.RuleStates, seed.ComparisonScope)) {
		return Monitor{}, false, ErrInvalid
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return Monitor{}, false, err
	}
	defer tx.Rollback(ctx)
	if _, err = s.lockMeta(ctx, tx); err != nil {
		return Monitor{}, false, err
	}
	inputHash := digest(in.CompanyCode + "\x00" + in.SourceMode + "\x00" + in.ExchangeHint + "\x00" + in.Config.Hash())
	if in.RequestKey != "" {
		var savedHash, savedID string
		err = tx.QueryRow(ctx, `SELECT input_hash,monitor_id FROM app.monitor_submissions WHERE deployment=$1 AND owner_id=$2 AND request_key=$3`, s.deployment, owner, in.RequestKey).Scan(&savedHash, &savedID)
		if err == nil {
			if savedHash != inputHash {
				return Monitor{}, false, ErrConflict
			}
			m, e := s.monitorForUpdate(ctx, tx, owner, savedID)
			return m, false, e
		}
		if !errors.Is(err, pgx.ErrNoRows) {
			return Monitor{}, false, err
		}
	}
	existing, err := scanMonitor(tx.QueryRow(ctx, `SELECT `+monitorCols+` FROM app.monitors WHERE deployment=$1 AND owner_id=$2 AND company_code=$3 AND source_mode=$4 AND removed_at IS NULL FOR UPDATE`, s.deployment, owner, in.CompanyCode, in.SourceMode))
	if err == nil {
		if existing.Config != in.Config || existing.ExchangeHint != in.ExchangeHint {
			return Monitor{}, false, ErrConflict
		}
		if in.RequestKey != "" {
			if _, err = tx.Exec(ctx, `INSERT INTO app.monitor_submissions(deployment,owner_id,request_key,input_hash,monitor_id) VALUES($1,$2,$3,$4,$5)`, s.deployment, owner, in.RequestKey, inputHash, existing.ID); err != nil {
				return Monitor{}, false, err
			}
		}
		return existing, false, tx.Commit(ctx)
	}
	if !errors.Is(err, ErrNotFound) {
		return Monitor{}, false, err
	}
	var count int
	if err = tx.QueryRow(ctx, `SELECT count(*) FROM app.monitors WHERE deployment=$1 AND owner_id=$2 AND removed_at IS NULL`, s.deployment, owner).Scan(&count); err != nil {
		return Monitor{}, false, err
	}
	if count >= MonitorLimit {
		return Monitor{}, false, ErrMonitorLimit
	}
	id, err := newID("m_")
	if err != nil {
		return Monitor{}, false, err
	}
	if _, err = tx.Exec(ctx, `INSERT INTO app.monitors(id,deployment,owner_id,company_code,exchange_hint,source_mode,workflow_version,rules_version,analysis_version) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9)`, id, s.deployment, owner, in.CompanyCode, in.ExchangeHint, in.SourceMode, in.Config.WorkflowVersion, in.Config.RulesVersion, in.Config.AnalysisVersion); err != nil {
		return Monitor{}, false, err
	}
	m, err := s.monitorForUpdate(ctx, tx, owner, id)
	if err != nil {
		return Monitor{}, false, err
	}
	if seed != nil {
		if err = s.seedMonitor(ctx, tx, m, *seed); err != nil {
			return Monitor{}, false, err
		}
	}
	if in.RequestKey != "" {
		if _, err = tx.Exec(ctx, `INSERT INTO app.monitor_submissions(deployment,owner_id,request_key,input_hash,monitor_id) VALUES($1,$2,$3,$4,$5)`, s.deployment, owner, in.RequestKey, inputHash, id); err != nil {
			return Monitor{}, false, err
		}
	}
	m, err = s.monitorForUpdate(ctx, tx, owner, id)
	if err != nil {
		return Monitor{}, false, err
	}
	return m, true, tx.Commit(ctx)
}

func (s *Store) GetMonitor(ctx context.Context, owner, id string) (Monitor, error) {
	m, err := scanMonitor(s.pool.QueryRow(ctx, `SELECT `+monitorCols+` FROM app.monitors WHERE deployment=$1 AND owner_id=$2 AND id=$3`, s.deployment, owner, id))
	if err != nil {
		return m, err
	}
	err = s.pool.QueryRow(ctx, `SELECT COALESCE((SELECT id FROM app.monitor_checks WHERE monitor_id=$1 AND finished_at IS NULL),''),(SELECT max(c.started_at)+interval '60 seconds' FROM app.monitor_checks c JOIN app.monitors m ON m.id=c.monitor_id WHERE m.deployment=$2 AND m.owner_id=$3 AND m.company_code=$4 AND c.trigger='manual')`, id, s.deployment, owner, m.CompanyCode).Scan(&m.CurrentCheckID, &m.NextManualCheckAt)
	return m, err
}

func (s *Store) ListMonitors(ctx context.Context, owner string) ([]Monitor, error) {
	rows, err := s.pool.Query(ctx, `SELECT id FROM app.monitors WHERE deployment=$1 AND owner_id=$2 ORDER BY (removed_at IS NOT NULL),created_at DESC,id LIMIT 100`, s.deployment, owner)
	if err != nil {
		return nil, err
	}
	ids := []string{}
	for rows.Next() {
		var id string
		if err = rows.Scan(&id); err != nil {
			rows.Close()
			return nil, err
		}
		ids = append(ids, id)
	}
	rows.Close()
	if err = rows.Err(); err != nil {
		return nil, err
	}
	out := []Monitor{}
	for _, id := range ids {
		m, e := s.GetMonitor(ctx, owner, id)
		if e != nil {
			return nil, e
		}
		out = append(out, m)
	}
	return out, nil
}

func (s *Store) ListEnabledMonitors(ctx context.Context) ([]Monitor, error) {
	rows, err := s.pool.Query(ctx, `SELECT `+monitorCols+` FROM app.monitors WHERE deployment=$1 AND enabled AND removed_at IS NULL ORDER BY created_at,id`, s.deployment)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []Monitor{}
	for rows.Next() {
		m, e := scanMonitor(rows)
		if e != nil {
			return nil, e
		}
		out = append(out, m)
	}
	return out, rows.Err()
}

func (s *Store) SetMonitorEnabled(ctx context.Context, owner, id string, enabled bool) (Monitor, error) {
	return s.changeMonitor(ctx, owner, id, &enabled)
}
func (s *Store) RemoveMonitor(ctx context.Context, owner, id string) (Monitor, error) {
	return s.changeMonitor(ctx, owner, id, nil)
}
func (s *Store) changeMonitor(ctx context.Context, owner, id string, enabled *bool) (Monitor, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return Monitor{}, err
	}
	defer tx.Rollback(ctx)
	m, err := s.monitorForUpdate(ctx, tx, owner, id)
	if err != nil {
		return m, err
	}
	if m.RemovedAt != nil {
		if enabled == nil {
			return m, nil
		}
		return Monitor{}, ErrMonitorDisabled
	}
	if enabled == nil {
		_, err = tx.Exec(ctx, `UPDATE app.monitors SET enabled=false,removed_at=clock_timestamp(),updated_at=clock_timestamp() WHERE id=$1`, id)
	} else {
		_, err = tx.Exec(ctx, `UPDATE app.monitors SET enabled=$2,updated_at=clock_timestamp() WHERE id=$1`, id, *enabled)
	}
	if err != nil {
		return Monitor{}, err
	}
	m, err = s.monitorForUpdate(ctx, tx, owner, id)
	if err != nil {
		return m, err
	}
	return m, tx.Commit(ctx)
}

func (s *Store) MonitorVersions(ctx context.Context, owner, id string) ([]MonitorVersion, error) {
	m, err := s.GetMonitor(ctx, owner, id)
	if err != nil {
		return nil, err
	}
	refs := []string{m.LatestDiscoveredVersionID, m.LatestSuccessfulVersionID, m.LastCheckVersionID, m.BaselineVersionID}
	rows, err := s.pool.Query(ctx, `SELECT `+monitorVersionCols+` FROM app.monitor_versions WHERE monitor_id=$1 AND (id IN (SELECT id FROM app.monitor_versions WHERE monitor_id=$1 ORDER BY period_end DESC,period_seq DESC,discovered_at DESC,id LIMIT 100) OR id=ANY($2::text[])) ORDER BY period_end DESC,period_seq DESC,discovered_at DESC,id`, id, refs)
	if err != nil {
		return nil, err
	}
	out := []MonitorVersion{}
	for rows.Next() {
		v, e := scanMonitorVersion(rows)
		if e != nil {
			rows.Close()
			return nil, e
		}
		out = append(out, v)
	}
	rows.Close()
	if err = rows.Err(); err != nil {
		return nil, err
	}
	for i := range out {
		err = s.pool.QueryRow(ctx, `SELECT COALESCE(r.id,''),COALESCE(r.report_ref,''),COALESCE(r.report_quality,''),COALESCE(r.status,''),COALESCE(r.comparison_baseline_report_id,'') FROM app.monitor_analysis_slots sl LEFT JOIN app.runs r ON r.id=sl.active_run_id WHERE sl.monitor_id=$1 AND sl.version_id=$2 AND sl.config_hash=$3`, id, out[i].ID, m.Config.Hash()).Scan(&out[i].LatestRunID, &out[i].ReportRef, &out[i].ReportQuality, &out[i].AnalysisStatus, &out[i].ComparisonBaselineReportID)
		if err != nil && !errors.Is(err, pgx.ErrNoRows) {
			return nil, err
		}
	}
	return out, nil
}

func (s *Store) MonitorEvents(ctx context.Context, owner, id string, after int64, limit int) ([]MonitorEvent, error) {
	if _, err := s.GetMonitor(ctx, owner, id); err != nil {
		return nil, err
	}
	if after < 0 {
		return nil, ErrInvalid
	}
	if limit < 1 || limit > 200 {
		limit = 200
	}
	rows, err := s.pool.Query(ctx, `SELECT id,monitor_id,kind,version_id,run_id,baseline_report_id,rule_id,payload,created_at FROM app.monitor_events WHERE monitor_id=$1 AND id>$2 ORDER BY id LIMIT $3`, id, after, limit)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []MonitorEvent{}
	for rows.Next() {
		var e MonitorEvent
		if err = rows.Scan(&e.ID, &e.MonitorID, &e.Kind, &e.VersionID, &e.RunID, &e.BaselineReportID, &e.RuleID, &e.Payload, &e.CreatedAt); err != nil {
			return nil, err
		}
		out = append(out, e)
	}
	return out, rows.Err()
}

func monitorEvent(ctx context.Context, tx pgx.Tx, monitorID, kind, versionID, runID, baseline, rule string, payload any, identity ...string) error {
	raw, err := json.Marshal(payload)
	if err != nil {
		return err
	}
	keyRaw, _ := json.Marshal(append([]string{kind, versionID, baseline, rule}, identity...))
	_, err = tx.Exec(ctx, `INSERT INTO app.monitor_events(monitor_id,event_key,kind,version_id,run_id,baseline_report_id,rule_id,payload) VALUES($1,$2,$3,$4,$5,$6,$7,$8::jsonb) ON CONFLICT(monitor_id,event_key) DO NOTHING`, monitorID, digest(string(keyRaw)), kind, versionID, runID, baseline, rule, string(raw))
	return err
}

func observeVersion(ctx context.Context, tx pgx.Tx, m Monitor, in MonitorObservation) (MonitorVersion, error) {
	query := `SELECT ` + monitorVersionCols + ` FROM app.monitor_versions WHERE monitor_id=$1 AND period_end=$2::date AND state='ready' AND effective_hash=$3`
	args := []any{m.ID, in.PeriodEnd, in.EffectiveHash}
	if in.State != "ready" {
		query = `SELECT ` + monitorVersionCols + ` FROM app.monitor_versions WHERE monitor_id=$1 AND period_end=$2::date AND announcement_identity=$3 AND announcement_revision=$4 AND state=$5`
		args = []any{m.ID, in.PeriodEnd, in.AnnouncementIdentity, in.AnnouncementRevision, in.State}
	}
	v, err := scanMonitorVersion(tx.QueryRow(ctx, query, args...))
	if err == nil {
		return v, nil
	}
	if !errors.Is(err, ErrNotFound) {
		return v, err
	}
	seq := int64(0)
	if in.State == "ready" {
		if err = tx.QueryRow(ctx, `SELECT COALESCE(max(period_seq),0)+1 FROM app.monitor_versions WHERE monitor_id=$1 AND period_end=$2::date`, m.ID, in.PeriodEnd).Scan(&seq); err != nil {
			return v, err
		}
	}
	id, err := newID("mv_")
	if err != nil {
		return v, err
	}
	_, err = tx.Exec(ctx, `INSERT INTO app.monitor_versions(id,monitor_id,period_end,announcement_identity,announcement_revision,effective_hash,frozen_input_ref,frozen_input_size,state,period_seq) VALUES($1,$2,$3::date,$4,$5,$6,$7,$8,$9,$10)`, id, m.ID, in.PeriodEnd, in.AnnouncementIdentity, in.AnnouncementRevision, in.EffectiveHash, in.FrozenInputRef, in.FrozenInputSize, in.State, seq)
	if err != nil {
		return v, err
	}
	return scanMonitorVersion(tx.QueryRow(ctx, `SELECT `+monitorVersionCols+` FROM app.monitor_versions WHERE id=$1`, id))
}

func newerMonitorVersion(ctx context.Context, tx pgx.Tx, newID, oldID string) (bool, error) {
	if oldID == "" {
		return true, nil
	}
	var newer bool
	err := tx.QueryRow(ctx, `SELECT (n.period_end,n.period_seq)>(o.period_end,o.period_seq) FROM app.monitor_versions n,app.monitor_versions o WHERE n.id=$1 AND o.id=$2 AND n.monitor_id=o.monitor_id`, newID, oldID).Scan(&newer)
	return newer, err
}
