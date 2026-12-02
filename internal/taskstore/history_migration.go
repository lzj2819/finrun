package taskstore

import (
	"context"
	"errors"
	"strings"

	"github.com/jackc/pgx/v5"
)

type HistoryMonitorMigration struct {
	LegacyID   string `json:"legacy_monitor_id"`
	OwnerID    string `json:"owner_id"`
	WasEnabled bool   `json:"was_enabled"`
	QueryID    string `json:"query_run_id"`
	MonitorID  string `json:"monitor_id"`
	CheckID    string `json:"check_id"`
	VersionID  string `json:"version_id"`
	ResearchID string `json:"research_run_id"`
	Status     string `json:"status"`
	ErrorCode  string `json:"error_code"`
}

// Controller-owned and idempotent. Stop future legacy checks, but do not edit
// prior reports, versions, baselines, or an already-dispatched source receipt.
func (s *Store) QueueLegacyMonitorMigrations(ctx context.Context) error {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	if _, err = s.lockMeta(ctx, tx); err != nil {
		return err
	}
	_, err = tx.Exec(ctx, `INSERT INTO app.history_monitor_migrations(legacy_monitor_id,deployment,owner_id,was_enabled)
 SELECT id,deployment,owner_id,enabled FROM app.monitors m WHERE deployment=$1 AND source_mode='online' AND removed_at IS NULL
 ON CONFLICT(legacy_monitor_id) DO NOTHING`, s.deployment)
	if err != nil {
		return err
	}
	_, err = tx.Exec(ctx, `INSERT INTO app.monitor_events(monitor_id,event_key,kind,payload)
 SELECT m.id,'history-migration','history_migration_started',jsonb_build_object('was_enabled',j.was_enabled,'baseline_policy','rebuild_from_new_data')
 FROM app.monitors m JOIN app.history_monitor_migrations j ON j.legacy_monitor_id=m.id WHERE j.deployment=$1
 ON CONFLICT(monitor_id,event_key) DO NOTHING`, s.deployment)
	if err != nil {
		return err
	}
	// Sample subscriptions are archived too, never converted into real codes.
	_, err = tx.Exec(ctx, `UPDATE app.monitors SET enabled=false WHERE deployment=$1 AND enabled`, s.deployment)
	if err != nil {
		return err
	}
	return tx.Commit(ctx)
}

func (s *Store) HistoryMonitorMigrations(ctx context.Context, owner string) ([]HistoryMonitorMigration, error) {
	rows, err := s.pool.Query(ctx, `SELECT to_jsonb(j) FROM app.history_monitor_migrations j WHERE deployment=$1 AND ($2='' OR owner_id=$2) ORDER BY created_at,legacy_monitor_id`, s.deployment, owner)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []HistoryMonitorMigration{}
	for rows.Next() {
		j, e := scanHistoryJSON[HistoryMonitorMigration](rows)
		if e != nil {
			return nil, e
		}
		out = append(out, j)
	}
	return out, rows.Err()
}

func (s *Store) SetHistoryMigrationState(ctx context.Context, id, status, code string) error {
	_, err := s.pool.Exec(ctx, `UPDATE app.history_monitor_migrations SET status=$3,error_code=$4,updated_at=clock_timestamp() WHERE deployment=$1 AND legacy_monitor_id=$2 AND status NOT IN ('completed','cancelled')`, s.deployment, id, status, code)
	return err
}

func (s *Store) BeginHistoryMigrationQuery(ctx context.Context, j HistoryMonitorMigration) error {
	m, err := s.GetMonitor(ctx, j.OwnerID, j.LegacyID)
	if err != nil {
		return err
	}
	code := m.CompanyCode
	if m.ExchangeHint != "" {
		code += "." + m.ExchangeHint
	}
	r, _, err := s.SubmitHistory(ctx, j.OwnerID, "migrate:"+j.LegacyID, "history_view", HistoryRequest{Market: "CN", Code: code, Refresh: true})
	if err != nil {
		return err
	}
	_, err = s.pool.Exec(ctx, `UPDATE app.history_monitor_migrations SET query_run_id=$3,status='querying',updated_at=clock_timestamp() WHERE deployment=$1 AND legacy_monitor_id=$2 AND status='pending'`, s.deployment, j.LegacyID, r.ID)
	return err
}

// The only capacity exception is the approved migration path. Identity comes
// from a successful owner-bound, verified history query, never a guessed code.
func (s *Store) InstallMigratedHistoryMonitor(ctx context.Context, j HistoryMonitorMigration) (HistoryMonitor, error) {
	in, err := s.HistoryInput(ctx, j.OwnerID, j.QueryID)
	if err != nil {
		return HistoryMonitor{}, err
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return HistoryMonitor{}, err
	}
	defer tx.Rollback(ctx)
	if _, err = s.lockMeta(ctx, tx); err != nil {
		return HistoryMonitor{}, err
	}
	saved, err := scanHistoryJSON[HistoryMonitorMigration](tx.QueryRow(ctx, `SELECT to_jsonb(j) FROM app.history_monitor_migrations j WHERE deployment=$1 AND owner_id=$2 AND legacy_monitor_id=$3 FOR UPDATE`, s.deployment, j.OwnerID, j.LegacyID))
	if err != nil {
		return HistoryMonitor{}, err
	}
	if saved.MonitorID != "" {
		return s.historyMonitorForUpdate(ctx, tx, j.OwnerID, saved.MonitorID)
	}
	if saved.Status != "querying" || saved.QueryID != in.RunID {
		return HistoryMonitor{}, ErrConflict
	}
	var status string
	if err = tx.QueryRow(ctx, `SELECT status FROM app.runs WHERE deployment=$1 AND owner_id=$2 AND id=$3 AND pipeline_kind='history_view'`, s.deployment, j.OwnerID, in.RunID).Scan(&status); err != nil {
		return HistoryMonitor{}, err
	}
	old, err := s.monitorForUpdate(ctx, tx, j.OwnerID, j.LegacyID)
	if err != nil {
		return HistoryMonitor{}, err
	}
	if status != "succeeded" || in.Market != "CN" || in.Code != old.CompanyCode || old.SourceMode != "online" || old.RemovedAt != nil || (old.ExchangeHint != "" && in.Exchange != old.ExchangeHint) {
		return HistoryMonitor{}, ErrConflict
	}
	cfg, hash := HistoryMonitorConfig()
	m, err := scanHistoryJSON[HistoryMonitor](tx.QueryRow(ctx, `SELECT to_jsonb(m) FROM app.history_monitors m WHERE deployment=$1 AND owner_id=$2 AND market=$3 AND security_id=$4 AND config_hash=$5 AND removed_at IS NULL FOR UPDATE`, s.deployment, j.OwnerID, in.Market, in.SecurityID, hash))
	if errors.Is(err, ErrNotFound) {
		id, e := newID("hm_")
		if e != nil {
			return m, e
		}
		_, err = tx.Exec(ctx, `INSERT INTO app.history_monitors(id,deployment,owner_id,market,code,exchange,security_id,config,config_hash,enabled) VALUES($1,$2,$3,$4,$5,$6,$7,$8::jsonb,$9,$10)`, id, s.deployment, j.OwnerID, in.Market, in.Code, in.Exchange, in.SecurityID, string(cfg), hash, saved.WasEnabled)
		if err != nil {
			return m, err
		}
		m, err = s.historyMonitorForUpdate(ctx, tx, j.OwnerID, id)
	} else if err == nil && m.Enabled != saved.WasEnabled {
		return m, ErrConflict // Never overwrite a conflicting explicit new subscription state.
	}
	if err != nil {
		return m, err
	}
	_, err = tx.Exec(ctx, `UPDATE app.history_monitor_migrations SET monitor_id=$3,status='checking',updated_at=clock_timestamp() WHERE deployment=$1 AND legacy_monitor_id=$2`, s.deployment, j.LegacyID, m.ID)
	if err != nil {
		return m, err
	}
	if err = historyMonitorEvent(ctx, tx, m.ID, "migrated:"+j.LegacyID, "legacy_subscription_migrated", "", "", "", map[string]any{"legacy_monitor_id": j.LegacyID, "query_id": in.RunID, "enabled": saved.WasEnabled, "baseline_policy": "fresh_only"}); err != nil {
		return m, err
	}
	return m, tx.Commit(ctx)
}

func (s *Store) LinkHistoryMigrationCheck(ctx context.Context, j HistoryMonitorMigration, c HistoryCheck) error {
	_, err := s.pool.Exec(ctx, `UPDATE app.history_monitor_migrations SET check_id=$3,updated_at=clock_timestamp() WHERE deployment=$1 AND legacy_monitor_id=$2 AND status='checking' AND monitor_id=$4`, s.deployment, j.LegacyID, c.ID, c.MonitorID)
	return err
}

func (s *Store) AdvanceHistoryMigrationCheck(ctx context.Context, j HistoryMonitorMigration, mode string) error {
	var status, version, code string
	err := s.pool.QueryRow(ctx, `SELECT c.status,c.version_id,c.error_code FROM app.history_monitor_checks c JOIN app.history_monitors m ON m.id=c.monitor_id WHERE c.id=$1 AND m.deployment=$2 AND m.owner_id=$3 AND m.id=$4`, j.CheckID, s.deployment, j.OwnerID, j.MonitorID).Scan(&status, &version, &code)
	if err != nil || status == "running" {
		return err
	}
	if status != "succeeded" {
		return s.SetHistoryMigrationState(ctx, j.LegacyID, "failed", code)
	}
	var state string
	if err = s.pool.QueryRow(ctx, `SELECT state FROM app.history_monitor_versions WHERE id=$1 AND monitor_id=$2`, version, j.MonitorID).Scan(&state); err != nil {
		return err
	}
	status = "baseline_pending"
	if state != "ready" {
		status = "display_only"
	} else if mode != "mock" {
		status = "awaiting_model_approval"
	}
	_, err = s.pool.Exec(ctx, `UPDATE app.history_monitor_migrations SET version_id=$3,status=$4,updated_at=clock_timestamp() WHERE deployment=$1 AND legacy_monitor_id=$2 AND status='checking'`, s.deployment, j.LegacyID, version, status)
	return err
}

// A paused subscription gets exactly one separately journaled baseline run.
// This exception does not enable periodic monitoring or copy any old baseline.
func migrationBootstrap(ctx context.Context, tx pgx.Tx, monitor, version string) (bool, error) {
	var allowed bool
	err := tx.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM app.history_monitor_migrations WHERE monitor_id=$1 AND (status='checking' AND $2='' OR status IN ('baseline_pending','researching') AND version_id=$2))`, monitor, version).Scan(&allowed)
	return allowed, err
}

func (s *Store) HistoryMigrationModelAllowed(ctx context.Context, monitor, mode string) (bool, error) {
	var blocked bool
	err := s.pool.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM app.history_monitor_migrations WHERE deployment=$1 AND monitor_id=$2 AND (status IN ('checking','awaiting_model_approval','failed') OR status IN ('baseline_pending','researching') AND $3<>'mock'))`, s.deployment, monitor, mode).Scan(&blocked)
	return !blocked, err
}

func migrationPinsAllowed(pins VersionPins) bool {
	return strings.HasSuffix(pins.RuntimeVersion, "-mock")
}
