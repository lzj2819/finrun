package taskstore

import (
	"context"
	"encoding/json"
	"errors"
	"finrun/internal/history"
	"github.com/jackc/pgx/v5"
	"time"
)

type HistoryMonitor struct {
	ID               string          `json:"id"`
	Deployment       string          `json:"deployment"`
	OwnerID          string          `json:"owner_id"`
	Market           string          `json:"market"`
	Code             string          `json:"code"`
	Exchange         string          `json:"exchange"`
	SecurityID       string          `json:"security_id"`
	Config           json.RawMessage `json:"config"`
	ConfigHash       string          `json:"config_hash"`
	Enabled          bool            `json:"enabled"`
	RemovedAt        *time.Time      `json:"removed_at"`
	PendingTrigger   string          `json:"pending_trigger"`
	LatestDiscovered string          `json:"latest_discovered_version_id"`
	LatestSuccessful string          `json:"latest_successful_version_id"`
	LastChecked      *time.Time      `json:"last_checked_at"`
	LastSuccess      *time.Time      `json:"last_success_at"`
	LastError        string          `json:"last_error_code"`
	CreatedAt        time.Time       `json:"created_at"`
	UpdatedAt        time.Time       `json:"updated_at"`
}
type HistoryCheck struct {
	ID         string     `json:"id"`
	MonitorID  string     `json:"monitor_id"`
	Trigger    string     `json:"trigger"`
	Status     string     `json:"status"`
	StartedAt  time.Time  `json:"started_at"`
	FinishedAt *time.Time `json:"finished_at"`
	RunID      string     `json:"check_run_id"`
	VersionID  string     `json:"version_id"`
	ErrorCode  string     `json:"error_code"`
}
type HistoryMonitorVersion struct {
	ID              string          `json:"id"`
	MonitorID       string          `json:"monitor_id"`
	PeriodEnd       string          `json:"period_end"`
	Sequence        int             `json:"period_seq"`
	ObservationHash string          `json:"observation_hash"`
	EffectiveHash   string          `json:"effective_hash"`
	SignalHash      string          `json:"signal_hash"`
	FrozenRef       string          `json:"frozen_input_ref"`
	FrozenSize      int             `json:"frozen_input_size"`
	State           string          `json:"state"`
	DiscoveredAt    time.Time       `json:"discovered_at"`
	Rules           json.RawMessage `json:"rule_projection"`
}
type HistoryBaseline struct {
	MonitorID    string `json:"monitor_id"`
	RuleID       string `json:"rule_id"`
	Scope        string `json:"comparison_scope"`
	RulesVersion string `json:"rules_version"`
	VersionID    string `json:"version_id"`
	RunID        string `json:"run_id"`
	PeriodEnd    string `json:"period_end"`
	Sequence     int    `json:"period_seq"`
	State        string `json:"state"`
	EvidenceHash string `json:"evidence_hash"`
}

func scanHistoryJSON[T any](row pgx.Row) (T, error) {
	var out T
	var raw []byte
	err := row.Scan(&raw)
	if errors.Is(err, pgx.ErrNoRows) {
		return out, ErrNotFound
	}
	if err != nil {
		return out, err
	}
	err = json.Unmarshal(raw, &out)
	return out, err
}
func HistoryMonitorConfig() (json.RawMessage, string) {
	raw, _ := json.Marshal(map[string]string{"workflow_version": "finrun-history-agent.1.0", "rules_version": "history-demo.1.0", "analysis_version": "history-analysis.1.0", "mapping_version": history.MappingSetVersion, "monitor_projection": "history-effective.1.0"})
	obj, _ := historyObject(raw)
	hash, _ := history.Hash(obj)
	return raw, hash
}
func historyObject(raw []byte) (map[string]any, error) {
	var obj map[string]any
	err := json.Unmarshal(raw, &obj)
	return obj, err
}
func historyMonitorEvent(ctx context.Context, tx pgx.Tx, id, key, kind, version, run, rule string, payload any) error {
	raw, err := json.Marshal(payload)
	if err != nil {
		return err
	}
	_, err = tx.Exec(ctx, `INSERT INTO app.history_monitor_events(monitor_id,event_key,kind,version_id,run_id,rule_id,payload) VALUES($1,$2,$3,$4,$5,$6,$7::jsonb) ON CONFLICT(monitor_id,event_key) DO NOTHING`, id, key, kind, version, run, rule, string(raw))
	return err
}

// ReconcileHistoryMonitorStaleness surfaces a discovery/publication
// divergence that survived at least two completed checks. It never repairs
// anything: the event makes a missed update visible. Deliberately paused or
// removed monitors are not flagged.
func (s *Store) ReconcileHistoryMonitorStaleness(ctx context.Context) error {
	rows, err := s.pool.Query(ctx, `SELECT m.id,m.owner_id,m.latest_discovered_version_id,m.latest_successful_version_id,later.checks FROM app.history_monitors m CROSS JOIN LATERAL (SELECT count(*) AS checks FROM app.history_monitor_checks c JOIN app.history_monitor_versions v ON v.id=m.latest_discovered_version_id WHERE c.monitor_id=m.id AND c.finished_at IS NOT NULL AND c.finished_at>v.discovered_at) later WHERE m.deployment=$1 AND m.enabled AND m.removed_at IS NULL AND m.latest_discovered_version_id<>'' AND m.latest_discovered_version_id<>m.latest_successful_version_id AND later.checks>=2`, s.deployment)
	if err != nil {
		return err
	}
	type stale struct {
		id, owner, discovered, successful string
		checks                            int
	}
	pending := []stale{}
	for rows.Next() {
		var row stale
		if err = rows.Scan(&row.id, &row.owner, &row.discovered, &row.successful, &row.checks); err != nil {
			rows.Close()
			return err
		}
		pending = append(pending, row)
	}
	rows.Close()
	if err = rows.Err(); err != nil {
		return err
	}
	for _, row := range pending {
		tx, err := s.pool.Begin(ctx)
		if err != nil {
			return err
		}
		eventErr := historyMonitorEvent(ctx, tx, row.id, "stale:"+row.discovered, "monitor_stale", row.discovered, "", "", map[string]any{"code": "MONITOR_STALE", "discovered_version_id": row.discovered, "successful_version_id": row.successful, "completed_checks_since_discovery": row.checks})
		if eventErr != nil {
			tx.Rollback(ctx)
			return eventErr
		}
		if err = tx.Commit(ctx); err != nil {
			return err
		}
	}
	return nil
}
func (s *Store) historyMonitorForUpdate(ctx context.Context, tx pgx.Tx, owner, id string) (HistoryMonitor, error) {
	return scanHistoryJSON[HistoryMonitor](tx.QueryRow(ctx, `SELECT to_jsonb(m) FROM app.history_monitors m WHERE deployment=$1 AND owner_id=$2 AND id=$3 FOR UPDATE`, s.deployment, owner, id))
}
func (s *Store) GetHistoryMonitor(ctx context.Context, owner, id string) (HistoryMonitor, error) {
	return scanHistoryJSON[HistoryMonitor](s.pool.QueryRow(ctx, `SELECT to_jsonb(m) FROM app.history_monitors m WHERE deployment=$1 AND owner_id=$2 AND id=$3`, s.deployment, owner, id))
}
func (s *Store) ListHistoryMonitors(ctx context.Context, owner string, includeRemoved bool) ([]HistoryMonitor, error) {
	rows, err := s.pool.Query(ctx, `SELECT to_jsonb(m) FROM app.history_monitors m WHERE deployment=$1 AND owner_id=$2 AND ($3 OR removed_at IS NULL) ORDER BY created_at DESC,id LIMIT 100`, s.deployment, owner, includeRemoved)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []HistoryMonitor{}
	for rows.Next() {
		m, err := scanHistoryJSON[HistoryMonitor](rows)
		if err != nil {
			return nil, err
		}
		out = append(out, m)
	}
	return out, rows.Err()
}
func (s *Store) CreateHistoryMonitor(ctx context.Context, owner, key, queryID string) (HistoryMonitor, bool, error) {
	if !idPattern.MatchString(owner) || !idPattern.MatchString(key) {
		return HistoryMonitor{}, false, ErrInvalid
	}
	in, err := s.HistoryInput(ctx, owner, queryID)
	if err != nil {
		return HistoryMonitor{}, false, err
	}
	return s.createMonitor(ctx, owner, key, queryID, in, "query_id")
}

// The caller checks the published report and eligibility. Reload the owner-scoped
// input here so no user-supplied identity or financial baseline can be stored.
func (s *Store) CreateReportMonitor(ctx context.Context, owner, key, id, hash string) (HistoryMonitor, bool, error) {
	in, err := s.HistoryInput(ctx, owner, id)
	if err != nil {
		return HistoryMonitor{}, false, err
	}
	if in.InputHash != hash || !idPattern.MatchString(owner) || !idPattern.MatchString(key) {
		return HistoryMonitor{}, false, ErrInvalid
	}
	var published bool
	err = s.pool.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM app.runs r JOIN app.reports p ON p.run_id=r.id AND p.json_ref=r.report_ref AND p.snapshot_ref=r.snapshot_ref
 WHERE r.deployment=$1 AND r.owner_id=$2 AND r.id=$3 AND r.status='succeeded' AND r.pipeline_kind='history_research' AND r.source_mode='online' AND r.security_id=$4)`, s.deployment, owner, id, in.SecurityID).Scan(&published)
	if err != nil {
		return HistoryMonitor{}, false, err
	}
	if !published {
		return HistoryMonitor{}, false, ErrConflict
	}
	return s.createMonitor(ctx, owner, key, id, in, "report_run_id")
}
func (s *Store) createMonitor(ctx context.Context, owner, key, source string, in HistoryInput, field string) (HistoryMonitor, bool, error) {
	cfg, configHash := HistoryMonitorConfig()
	binding := source
	if field == "report_run_id" {
		binding = "report\x00" + source
	}
	inputHash := digest(binding + "\x00" + in.SecurityID + "\x00" + configHash)
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return HistoryMonitor{}, false, err
	}
	defer tx.Rollback(ctx)
	if _, err = s.lockMeta(ctx, tx); err != nil {
		return HistoryMonitor{}, false, err
	}
	var previousID, previousHash string
	err = tx.QueryRow(ctx, `SELECT monitor_id,input_hash FROM app.history_monitor_submissions WHERE deployment=$1 AND owner_id=$2 AND request_key=$3`, s.deployment, owner, key).Scan(&previousID, &previousHash)
	if err == nil {
		if previousHash != inputHash {
			return HistoryMonitor{}, false, ErrConflict
		}
		m, err := s.historyMonitorForUpdate(ctx, tx, owner, previousID)
		return m, false, err
	}
	if !errors.Is(err, pgx.ErrNoRows) {
		return HistoryMonitor{}, false, err
	}
	m, err := scanHistoryJSON[HistoryMonitor](tx.QueryRow(ctx, `SELECT to_jsonb(m) FROM app.history_monitors m WHERE deployment=$1 AND owner_id=$2 AND market=$3 AND security_id=$4 AND config_hash=$5 AND removed_at IS NULL FOR UPDATE`, s.deployment, owner, in.Market, in.SecurityID, configHash))
	created := false
	if errors.Is(err, ErrNotFound) {
		var count int
		if err = tx.QueryRow(ctx, `SELECT count(*) FROM app.history_monitors WHERE deployment=$1 AND owner_id=$2 AND removed_at IS NULL`, s.deployment, owner).Scan(&count); err != nil {
			return m, false, err
		}
		if count >= 10 {
			return m, false, ErrMonitorLimit
		}
		var cooling bool
		if err = tx.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM app.history_monitors m WHERE deployment=$1 AND owner_id=$2 AND market=$3 AND security_id=$4 AND (created_at>clock_timestamp()-interval '60 seconds' OR EXISTS(SELECT 1 FROM app.history_monitor_checks c WHERE c.monitor_id=m.id AND c.trigger IN ('manual','create') AND c.started_at>clock_timestamp()-interval '60 seconds')))`, s.deployment, owner, in.Market, in.SecurityID).Scan(&cooling); err != nil {
			return m, false, err
		}
		if cooling {
			return m, false, ErrCheckCooldown
		}
		id, e := newID("hm_")
		if e != nil {
			return m, false, e
		}
		_, err = tx.Exec(ctx, `INSERT INTO app.history_monitors(id,deployment,owner_id,market,code,exchange,security_id,config,config_hash,pending_trigger) VALUES($1,$2,$3,$4,$5,$6,$7,$8::jsonb,$9,'create')`, id, s.deployment, owner, in.Market, in.Code, in.Exchange, in.SecurityID, string(cfg), configHash)
		if err != nil {
			return m, false, err
		}
		m, err = s.historyMonitorForUpdate(ctx, tx, owner, id)
		if err != nil {
			return m, false, err
		}
		created = true
		if err = historyMonitorEvent(ctx, tx, id, "created", "created", "", "", "", map[string]any{field: source, "market": in.Market, "security_id": in.SecurityID}); err != nil {
			return m, false, err
		}
	} else if err != nil {
		return m, false, err
	}
	_, err = tx.Exec(ctx, `INSERT INTO app.history_monitor_submissions(deployment,owner_id,request_key,input_hash,monitor_id) VALUES($1,$2,$3,$4,$5)`, s.deployment, owner, key, inputHash, m.ID)
	if err != nil {
		return m, false, err
	}
	return m, created, tx.Commit(ctx)
}
func (s *Store) MutateHistoryMonitor(ctx context.Context, owner, id, action string) (HistoryMonitor, error) {
	if action != "pause" && action != "resume" && action != "remove" {
		return HistoryMonitor{}, ErrInvalid
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return HistoryMonitor{}, err
	}
	defer tx.Rollback(ctx)
	if _, err = s.lockMeta(ctx, tx); err != nil {
		return HistoryMonitor{}, err
	}
	m, err := s.historyMonitorForUpdate(ctx, tx, owner, id)
	if err != nil {
		return m, err
	}
	if m.RemovedAt != nil {
		return m, ErrMonitorDisabled
	}
	// An explicit user command supersedes the one-time migration bootstrap.
	if _, err = tx.Exec(ctx, `UPDATE app.history_monitor_migrations SET status='cancelled',error_code='USER_CHANGED_MONITOR_STATE',updated_at=clock_timestamp() WHERE monitor_id=$1 AND status NOT IN ('completed','cancelled','display_only')`, id); err != nil {
		return m, err
	}
	_, current := HistoryMonitorConfig()
	if action == "resume" && m.ConfigHash != current {
		return m, ErrConflict
	}
	if action == "remove" {
		_, err = tx.Exec(ctx, `UPDATE app.history_monitors SET enabled=false,removed_at=clock_timestamp(),pending_trigger='',updated_at=clock_timestamp() WHERE id=$1`, id)
	} else {
		_, err = tx.Exec(ctx, `UPDATE app.history_monitors SET enabled=$2,pending_trigger=CASE WHEN $2 THEN 'startup' ELSE '' END,updated_at=clock_timestamp() WHERE id=$1`, id, action == "resume")
	}
	if err != nil {
		return m, err
	}
	if err = historyMonitorEvent(ctx, tx, id, action+":"+time.Now().UTC().Format(time.RFC3339Nano), action, "", "", "", map[string]any{"enabled": action == "resume"}); err != nil {
		return m, err
	}
	m, err = s.historyMonitorForUpdate(ctx, tx, owner, id)
	if err != nil {
		return m, err
	}
	return m, tx.Commit(ctx)
}
func (s *Store) ScheduleHistoryMonitors(ctx context.Context, trigger string) error {
	if trigger != "startup" && trigger != "scheduled" {
		return ErrInvalid
	}
	_, err := s.pool.Exec(ctx, `UPDATE app.history_monitors m SET pending_trigger=$2 WHERE deployment=$1 AND enabled AND removed_at IS NULL AND pending_trigger='' AND NOT EXISTS(SELECT 1 FROM app.history_monitor_checks c WHERE c.monitor_id=m.id AND c.finished_at IS NULL)`, s.deployment, trigger)
	return err
}
func (s *Store) PendingHistoryMonitors(ctx context.Context) ([]HistoryMonitor, error) {
	rows, err := s.pool.Query(ctx, `SELECT to_jsonb(m) FROM app.history_monitors m WHERE deployment=$1 AND enabled AND removed_at IS NULL AND pending_trigger<>'' ORDER BY created_at,id LIMIT 100`, s.deployment)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []HistoryMonitor{}
	for rows.Next() {
		m, err := scanHistoryJSON[HistoryMonitor](rows)
		if err != nil {
			return nil, err
		}
		out = append(out, m)
	}
	return out, rows.Err()
}
