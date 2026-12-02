package taskstore

import (
	"context"
	"crypto/subtle"
	_ "embed"
	"encoding/json"
	"errors"
	"fmt"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"
)

//go:embed schema.sql
var schemaSQL string

//go:embed history_schema.sql
var historySchemaSQL string

//go:embed history_execution_schema.sql
var historyExecutionSchemaSQL string

//go:embed history_primary_schema.sql
var historyPrimarySchemaSQL string

//go:embed research_model_context_schema.sql
var researchModelContextSchemaSQL string

//go:embed history_signal_schema.sql
var historySignalSchemaSQL string

//go:embed runtime_hardening_schema.sql
var runtimeHardeningSchemaSQL string

//go:embed interpretation_schema.sql
var interpretationSchemaSQL string

//go:embed investigation_schema.sql
var investigationSchemaSQL string

type Store struct {
	pool       *pgxpool.Pool
	deployment string
}

func New(pool *pgxpool.Pool, deployment string) (*Store, error) {
	if pool == nil || !idPattern.MatchString(deployment) {
		return nil, ErrInvalid
	}
	return &Store{pool, deployment}, nil
}
func (s *Store) Migrate(ctx context.Context) error {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	// A transaction-scoped lock serializes concurrent startup migrations.
	if _, err = tx.Exec(ctx, `SELECT pg_advisory_xact_lock(723906130)`); err != nil {
		return err
	}
	// IF NOT EXISTS does not make DDL lock-free: in particular, repeated
	// ALTER TABLE still requests AccessExclusiveLock and can deadlock with an
	// active task transaction. After the shared migration lock is held, inspect
	// only the version table and run DDL solely for a new/older schema.
	var versionsExist bool
	if err = tx.QueryRow(ctx, `SELECT to_regclass('app.schema_versions') IS NOT NULL`).Scan(&versionsExist); err != nil {
		return err
	}
	version := 0
	if versionsExist {
		if err = tx.QueryRow(ctx, `SELECT COALESCE(max(version),0) FROM app.schema_versions`).Scan(&version); err != nil {
			return err
		}
	}
	if version < 6 {
		if _, err = tx.Exec(ctx, schemaSQL); err != nil {
			return err
		}
	}
	if version < 7 {
		if _, err = tx.Exec(ctx, historySchemaSQL); err != nil {
			return err
		}
	}
	if version < 8 {
		if _, err = tx.Exec(ctx, historyExecutionSchemaSQL); err != nil {
			return err
		}
	}
	if version < 9 {
		if _, err = tx.Exec(ctx, historyPrimarySchemaSQL); err != nil {
			return err
		}
	}
	if version < 10 {
		if _, err = tx.Exec(ctx, researchModelContextSchemaSQL); err != nil {
			return err
		}
	}
	if version < 11 {
		if _, err = tx.Exec(ctx, historySignalSchemaSQL); err != nil {
			return err
		}
	}
	if version < 12 {
		if _, err = tx.Exec(ctx, runtimeHardeningSchemaSQL); err != nil {
			return err
		}
	}
	if version < 13 {
		if _, err = tx.Exec(ctx, interpretationSchemaSQL); err != nil {
			return err
		}
	}
	if version < 14 {
		if _, err = tx.Exec(ctx, investigationSchemaSQL); err != nil {
			return err
		}
	}
	// An already-present deployment needs no row mutation or wait on its
	// active admission/execution lock. The advisory lock serializes creation.
	if _, err = tx.Exec(ctx, `INSERT INTO app.runtime_meta(deployment) SELECT $1 WHERE NOT EXISTS (SELECT 1 FROM app.runtime_meta WHERE deployment=$1) ON CONFLICT DO NOTHING`, s.deployment); err != nil {
		return err
	}
	return tx.Commit(ctx)
}

const runCols = `id,owner_id,request_key,company_code,exchange_hint,source_mode,status,control_intent,version_pins,recovery_block_reason,queued_at,created_at,updated_at,epoch,event_seq,snapshot_ref,candidate_ref,report_ref,report_quality,active_elapsed_us,active_budget_us,model_budget_used,model_budget_limit,origin,monitor_id,monitor_version_id,frozen_input_ref,frozen_input_size,comparison_baseline_report_id,retry_of,input_contract,pipeline_kind,market,security_id,history_request,history_receipt_ref,analysis_ref,generation_rule_baselines,control_requested_at,forced_stop_at`

func scanRun(row pgx.Row) (Run, error) {
	var r Run
	err := row.Scan(&r.ID, &r.OwnerID, &r.RequestKey, &r.CompanyCode, &r.ExchangeHint, &r.SourceMode, &r.Status, &r.ControlIntent, &r.VersionPins, &r.RecoveryBlockReason, &r.QueuedAt, &r.CreatedAt, &r.UpdatedAt, &r.Epoch, &r.EventSeq, &r.SnapshotRef, &r.CandidateRef, &r.ReportRef, &r.ReportQuality, &r.ActiveElapsedUS, &r.ActiveBudgetUS, &r.ModelBudgetUsed, &r.ModelBudgetLimit, &r.Origin, &r.MonitorID, &r.MonitorVersionID, &r.FrozenInputRef, &r.FrozenInputSize, &r.ComparisonBaselineReportID, &r.RetryOf, &r.InputContract, &r.PipelineKind, &r.Market, &r.SecurityID, &r.HistoryRequest, &r.HistoryReceiptRef, &r.AnalysisRef, &r.GenerationRuleBaselines, &r.ControlRequestedAt, &r.ForcedStopAt)
	if errors.Is(err, pgx.ErrNoRows) {
		err = ErrNotFound
	}
	return r, err
}

const attemptCols = `id,run_id,epoch,status,worker_name,worker_image,worker_id,create_intent_at,created_at,started_at,accounted_through,exited_at`

func scanAttempt(row pgx.Row) (Attempt, error) {
	var a Attempt
	err := row.Scan(&a.ID, &a.RunID, &a.Epoch, &a.Status, &a.WorkerName, &a.WorkerImage, &a.WorkerID, &a.CreateIntentAt, &a.CreatedAt, &a.StartedAt, &a.AccountedThrough, &a.ExitedAt)
	if errors.Is(err, pgx.ErrNoRows) {
		err = ErrNotFound
	}
	return a, err
}

const operationCols = `id,run_id,attempt_id,logical_key,physical_id,kind,input_hash,status,result_ref,service_instance_id,execution_exited,created_at,completed_at,recovery_block_reason`

func scanOperation(row pgx.Row) (Operation, error) {
	var o Operation
	err := row.Scan(&o.ID, &o.RunID, &o.AttemptID, &o.LogicalKey, &o.PhysicalID, &o.Kind, &o.InputHash, &o.Status, &o.ResultRef, &o.ServiceInstanceID, &o.ExecutionExited, &o.CreatedAt, &o.CompletedAt, &o.RecoveryBlockReason)
	if errors.Is(err, pgx.ErrNoRows) {
		err = ErrNotFound
	}
	return o, err
}
func (s *Store) lockMeta(ctx context.Context, tx pgx.Tx) (string, error) {
	var a *string
	err := tx.QueryRow(ctx, `SELECT active_attempt_id FROM app.runtime_meta WHERE deployment=$1 FOR UPDATE`, s.deployment).Scan(&a)
	if err != nil {
		return "", err
	}
	if a != nil {
		return *a, nil
	}
	return "", nil
}
func event(ctx context.Context, tx pgx.Tx, runID, kind string, payload any) error {
	raw, err := json.Marshal(payload)
	if err != nil {
		return err
	}
	var seq int64
	if err = tx.QueryRow(ctx, `UPDATE app.runs SET event_seq=event_seq+1,updated_at=clock_timestamp() WHERE id=$1 RETURNING event_seq`, runID).Scan(&seq); err != nil {
		return err
	}
	_, err = tx.Exec(ctx, `INSERT INTO app.run_events(run_id,seq,kind,payload) VALUES($1,$2,$3,$4::jsonb)`, runID, seq, kind, string(raw))
	return err
}
func (s *Store) Submit(ctx context.Context, owner, key, code, mode string) (Run, bool, error) {
	return s.SubmitWithHint(ctx, owner, key, code, mode, "")
}

// SubmitWithHint retains the caller's exchange constraint for authoritative
// source validation. A hint is an input, never proof of company identity.
func (s *Store) SubmitWithHint(ctx context.Context, owner, key, code, mode, hint string) (Run, bool, error) {
	if !validInput(owner, key, code, mode) || (hint != "" && hint != "SH" && hint != "SZ") {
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
	inputHash := digest(code + "\x00" + mode)
	// Preserve pre-hint idempotency hashes for unqualified requests after migration.
	if hint != "" {
		inputHash = digest(code + "\x00" + mode + "\x00" + hint)
	}
	var storedHash string
	err = tx.QueryRow(ctx, `SELECT input_hash FROM app.runs WHERE deployment=$1 AND owner_id=$2 AND request_key=$3 AND input_contract='legacy'`, s.deployment, owner, key).Scan(&storedHash)
	if err == nil {
		if storedHash != inputHash {
			return Run{}, false, ErrConflict
		}
		r, e := scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE deployment=$1 AND owner_id=$2 AND request_key=$3 AND input_contract='legacy'`, s.deployment, owner, key))
		return r, false, e
	}
	if !errors.Is(err, pgx.ErrNoRows) {
		return Run{}, false, err
	}
	var count int
	if err = tx.QueryRow(ctx, `SELECT count(*) FROM app.runs WHERE deployment=$1 AND status='queued'`, s.deployment).Scan(&count); err != nil {
		return Run{}, false, err
	}
	if count >= QueueCapacity {
		return Run{}, false, ErrQueueFull
	}
	id, err := newID("r_")
	if err != nil {
		return Run{}, false, err
	}
	if _, err = tx.Exec(ctx, `INSERT INTO app.runs(id,deployment,owner_id,request_key,input_hash,company_code,source_mode,exchange_hint,status) VALUES($1,$2,$3,$4,$5,$6,$7,$8,'queued')`, id, s.deployment, owner, key, inputHash, code, mode, hint); err != nil {
		return Run{}, false, err
	}
	if err = event(ctx, tx, id, "queued", map[string]string{"source_mode": mode}); err != nil {
		return Run{}, false, err
	}
	r, err := scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE id=$1`, id))
	if err != nil {
		return Run{}, false, err
	}
	err = tx.Commit(ctx)
	return r, true, err
}
func (s *Store) Get(ctx context.Context, owner, id string) (Run, error) {
	return scanRun(s.pool.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE deployment=$1 AND owner_id=$2 AND id=$3`, s.deployment, owner, id))
}
func (s *Store) List(ctx context.Context, owner string, limit int) ([]Run, error) {
	if limit < 1 || limit > 100 {
		limit = 100
	}
	rows, err := s.pool.Query(ctx, `SELECT `+runCols+` FROM app.runs WHERE deployment=$1 AND owner_id=$2 AND input_contract='legacy' ORDER BY created_at DESC,id DESC LIMIT $3`, s.deployment, owner, limit)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []Run{}
	for rows.Next() {
		r, e := scanRun(rows)
		if e != nil {
			return nil, e
		}
		out = append(out, r)
	}
	return out, rows.Err()
}
func (s *Store) Events(ctx context.Context, owner, id string, after int64, limit int) ([]Event, error) {
	if _, err := s.Get(ctx, owner, id); err != nil {
		return nil, err
	}
	if after < 0 {
		return nil, ErrInvalid
	}
	if limit < 1 || limit > 200 {
		limit = 200
	}
	rows, err := s.pool.Query(ctx, `SELECT e.run_id,e.seq,e.kind,e.created_at,e.payload FROM app.run_events e JOIN app.runs r ON r.id=e.run_id WHERE r.deployment=$1 AND r.owner_id=$2 AND r.id=$3 AND e.seq>$4 ORDER BY e.seq LIMIT $5`, s.deployment, owner, id, after, limit)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []Event{}
	for rows.Next() {
		var e Event
		if err = rows.Scan(&e.RunID, &e.Seq, &e.Kind, &e.CreatedAt, &e.Payload); err != nil {
			return nil, err
		}
		out = append(out, e)
	}
	return out, rows.Err()
}
func (s *Store) Claim(ctx context.Context) (Attempt, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return Attempt{}, err
	}
	defer tx.Rollback(ctx)
	active, err := s.lockMeta(ctx, tx)
	if err != nil {
		return Attempt{}, err
	}
	if active != "" {
		return Attempt{}, ErrNoWork
	}
	r, err := scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE deployment=$1 AND status='queued' ORDER BY queued_at,id LIMIT 1 FOR UPDATE`, s.deployment))
	if errors.Is(err, ErrNotFound) {
		return Attempt{}, ErrNoWork
	}
	if err != nil {
		return Attempt{}, err
	}
	id, err := newID("a_")
	if err != nil {
		return Attempt{}, err
	}
	token, err := newID("at_")
	if err != nil {
		return Attempt{}, err
	}
	if err := requireTransition(r.Status, "starting", r.InputContract); err != nil {
		return Attempt{}, err
	}
	if _, err = tx.Exec(ctx, `UPDATE app.runs SET epoch=epoch+1,status='starting' WHERE id=$1`, r.ID); err != nil {
		return Attempt{}, err
	}
	if _, err = tx.Exec(ctx, `INSERT INTO app.attempts(id,run_id,epoch,token_hash,status) VALUES($1,$2,$3,$4,'starting')`, id, r.ID, r.Epoch+1, digest(token)); err != nil {
		return Attempt{}, err
	}
	if _, err = tx.Exec(ctx, `UPDATE app.runtime_meta SET active_attempt_id=$2 WHERE deployment=$1`, s.deployment, id); err != nil {
		return Attempt{}, err
	}
	if err = event(ctx, tx, r.ID, "attempt_claimed", map[string]any{"attempt_id": id, "epoch": r.Epoch + 1}); err != nil {
		return Attempt{}, err
	}
	a, err := scanAttempt(tx.QueryRow(ctx, `SELECT `+attemptCols+` FROM app.attempts WHERE id=$1`, id))
	if err != nil {
		return Attempt{}, err
	}
	a.Run, err = scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE id=$1`, r.ID))
	if err != nil {
		return Attempt{}, err
	}
	a.Token = token
	err = tx.Commit(ctx)
	return a, err
}

// identity locks the run before the attempt. A completed publication may use
// identity to recognize a lost-response replay, but no worker effect can.
func (s *Store) identity(ctx context.Context, tx pgx.Tx, id, token string) (Attempt, error) {
	var runID string
	if !idPattern.MatchString(id) || len(token) < 32 {
		return Attempt{}, ErrUnauthorized
	}
	if err := tx.QueryRow(ctx, `SELECT a.run_id FROM app.attempts a JOIN app.runs r ON r.id=a.run_id WHERE a.id=$1 AND r.deployment=$2`, id, s.deployment).Scan(&runID); err != nil {
		if errors.Is(err, pgx.ErrNoRows) {
			return Attempt{}, ErrUnauthorized
		}
		return Attempt{}, err
	}
	r, err := scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE id=$1 FOR UPDATE`, runID))
	if err != nil {
		return Attempt{}, err
	}
	var stored string
	if err = tx.QueryRow(ctx, `SELECT token_hash FROM app.attempts WHERE id=$1 FOR UPDATE`, id).Scan(&stored); err != nil {
		return Attempt{}, err
	}
	if subtle.ConstantTimeCompare([]byte(stored), []byte(digest(token))) != 1 {
		return Attempt{}, ErrUnauthorized
	}
	a, err := scanAttempt(tx.QueryRow(ctx, `SELECT `+attemptCols+` FROM app.attempts WHERE id=$1`, id))
	if err != nil {
		return Attempt{}, err
	}
	a.Run = r
	return a, nil
}

// authorized never trusts caller owner IDs or accepts a historical attempt.
func (s *Store) authorized(ctx context.Context, tx pgx.Tx, id, token string) (Attempt, error) {
	a, err := s.identity(ctx, tx, id, token)
	if err != nil {
		return Attempt{}, err
	}
	if a.Epoch != a.Run.Epoch || a.Status == "exited" || (a.Run.Status != "starting" && a.Run.Status != "running") {
		return Attempt{}, ErrUnauthorized
	}
	return a, nil
}
func (s *Store) Authorize(ctx context.Context, id, token string) (Attempt, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return Attempt{}, err
	}
	defer tx.Rollback(ctx)
	return s.authorized(ctx, tx, id, token)
}
func (s *Store) writeAttempt(ctx context.Context, id, token string, fn func(pgx.Tx, Attempt) error) error {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	a, err := s.authorized(ctx, tx, id, token)
	if err != nil {
		return err
	}
	if err = fn(tx, a); err != nil {
		return err
	}
	return tx.Commit(ctx)
}
func (s *Store) PrepareWorker(ctx context.Context, id, token, name, image string) error {
	if !idPattern.MatchString(name) || len(image) > 256 || image == "" {
		return ErrInvalid
	}
	return s.writeAttempt(ctx, id, token, func(tx pgx.Tx, a Attempt) error {
		if a.Run.ControlIntent != "" {
			return controlError(a.Run.ControlIntent)
		}
		if a.Run.VersionPins.WorkerImage != "" && a.Run.VersionPins.WorkerImage != image {
			return ErrIncompatible
		}
		if a.Status != "starting" {
			return ErrConflict
		}
		if a.WorkerName != "" {
			if a.WorkerName == name && a.WorkerImage == image {
				return nil
			}
			return ErrConflict
		}
		_, err := tx.Exec(ctx, `UPDATE app.attempts SET worker_name=$2,worker_image=$3,create_intent_at=clock_timestamp() WHERE id=$1`, id, name, image)
		if err != nil {
			return err
		}
		return event(ctx, tx, a.RunID, "worker_create_intent", map[string]string{"attempt_id": id, "worker_name": name, "worker_image": image})
	})
}
func (s *Store) ConfirmWorker(ctx context.Context, id, token, containerID string) error {
	if containerID == "" || len(containerID) > 128 {
		return ErrInvalid
	}
	return s.writeAttempt(ctx, id, token, func(tx pgx.Tx, a Attempt) error {
		if a.CreateIntentAt == nil || a.Status != "starting" {
			return ErrConflict
		}
		if a.WorkerID != "" {
			if a.WorkerID == containerID {
				return nil
			}
			return ErrConflict
		}
		_, err := tx.Exec(ctx, `UPDATE app.attempts SET worker_id=$2 WHERE id=$1`, id, containerID)
		if err != nil {
			return err
		}
		return event(ctx, tx, a.RunID, "worker_created", map[string]string{"attempt_id": id, "container_id": containerID})
	})
}
func (s *Store) StartAttempt(ctx context.Context, id, token string, started time.Time) error {
	if started.IsZero() || started.After(time.Now().Add(time.Second)) {
		return ErrInvalid
	}
	return s.writeAttempt(ctx, id, token, func(tx pgx.Tx, a Attempt) error {
		if a.WorkerID == "" {
			return ErrConflict
		}
		if a.Status == "running" {
			return nil
		}
		if started.Before(a.CreatedAt.Add(-time.Second)) {
			return ErrInvalid
		}
		if err := requireTransition(a.Run.Status, "running", a.Run.InputContract); err != nil {
			return err
		}
		if _, err := tx.Exec(ctx, `UPDATE app.attempts SET status='running',started_at=$2,accounted_through=$2 WHERE id=$1`, id, started); err != nil {
			return err
		}
		if _, err := tx.Exec(ctx, `UPDATE app.runs SET status='running' WHERE id=$1`, a.RunID); err != nil {
			return err
		}
		return event(ctx, tx, a.RunID, "worker_started", map[string]string{"attempt_id": id})
	})
}

// Account advances an exact microsecond watermark atomically. Repeating an
// interval does not double-charge it; charging continues past the budget so a
// late stop can never disguise its actual active duration. Every charged
// interval is also appended to the attempt_usage ledger in the same
// transaction, so the run counter stays reconcilable against the ledger.
func account(ctx context.Context, tx pgx.Tx, a Attempt, through time.Time, reason string) (bool, error) {
	if a.StartedAt == nil || a.AccountedThrough == nil {
		return false, nil
	}
	if through.After(time.Now()) {
		through = time.Now().UTC()
	}
	through = through.Truncate(time.Microsecond)
	if !through.After(*a.AccountedThrough) {
		return a.Run.ActiveElapsedUS >= a.Run.ActiveBudgetUS, nil
	}
	delta := through.Sub(*a.AccountedThrough).Microseconds()
	var used, limit int64
	if err := tx.QueryRow(ctx, `UPDATE app.runs SET active_elapsed_us=active_elapsed_us+$2 WHERE id=$1 RETURNING active_elapsed_us,active_budget_us`, a.RunID, delta).Scan(&used, &limit); err != nil {
		return false, err
	}
	if _, err := tx.Exec(ctx, `UPDATE app.attempts SET accounted_through=$2 WHERE id=$1`, a.ID, through); err != nil {
		return false, err
	}
	if _, err := tx.Exec(ctx, `INSERT INTO app.attempt_usage(attempt_id,seq,from_ts,to_ts,microseconds,reason) SELECT $1,coalesce(max(seq),0)+1,$2,$3,$4,$5 FROM app.attempt_usage WHERE attempt_id=$1`, a.ID, *a.AccountedThrough, through, delta, reason); err != nil {
		return false, err
	}
	return used >= limit, nil
}
func (s *Store) Account(ctx context.Context, id, token string, through time.Time) error {
	budget := false
	err := s.writeAttempt(ctx, id, token, func(tx pgx.Tx, a Attempt) error {
		var e error
		budget, e = account(ctx, tx, a, through, "heartbeat")
		return e
	})
	if err == nil && budget {
		return ErrBudget
	}
	return err
}
func (s *Store) Active(ctx context.Context) (*Attempt, error) {
	var id *string
	if err := s.pool.QueryRow(ctx, `SELECT active_attempt_id FROM app.runtime_meta WHERE deployment=$1`, s.deployment).Scan(&id); err != nil {
		return nil, err
	}
	if id == nil {
		return nil, nil
	}
	a, err := scanAttempt(s.pool.QueryRow(ctx, `SELECT `+attemptCols+` FROM app.attempts WHERE id=$1`, *id))
	if err != nil {
		return nil, err
	}
	a.Run, err = scanRun(s.pool.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE id=$1 AND deployment=$2`, a.RunID, s.deployment))
	return &a, err
}

func (s *Store) CancelQueued(ctx context.Context, owner, id string) error {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	if _, err = s.lockMeta(ctx, tx); err != nil {
		return err
	}
	r, err := scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE deployment=$1 AND owner_id=$2 AND id=$3 FOR UPDATE`, s.deployment, owner, id))
	if err != nil {
		return err
	}
	if r.Status == "cancelled" {
		return nil
	}
	if r.Status != "queued" && r.Status != "paused" && r.Status != "interrupted" {
		return ErrConflict
	}
	if err = quiescent(ctx, tx, id); err != nil {
		return err
	}
	if err = requireTransition(r.Status, "cancelled", r.InputContract); err != nil {
		return err
	}
	if _, err = tx.Exec(ctx, `UPDATE app.runs SET status='cancelled',control_intent='cancel' WHERE id=$1`, id); err != nil {
		return err
	}
	if err = event(ctx, tx, id, "cancelled", map[string]string{"phase": r.Status}); err != nil {
		return err
	}
	return tx.Commit(ctx)
}

// Avoid accidental formatting of Store internals (which include a pool/DSN).
func (s *Store) String() string { return fmt.Sprintf("taskstore(%s)", s.deployment) }
