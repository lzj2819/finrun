package taskstore

import (
	"context"
	"errors"
	"time"
)

// Retry creates a fresh analysis, not an attempt/checkpoint resume. Frozen
// source objects are inherited; model operations and budget are never copied.
func (s *Store) Retry(ctx context.Context, owner, parent, key string) (Run, bool, error) {
	if !idPattern.MatchString(key) {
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
	old, err := scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE deployment=$1 AND owner_id=$2 AND id=$3 AND input_contract='legacy' FOR UPDATE`, s.deployment, owner, parent))
	if err != nil {
		return Run{}, false, err
	}
	existing, err := scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE deployment=$1 AND owner_id=$2 AND request_key=$3 AND input_contract='legacy'`, s.deployment, owner, key))
	if err == nil {
		if existing.RetryOf != parent {
			return Run{}, false, ErrConflict
		}
		return existing, false, nil
	}
	if !errors.Is(err, ErrNotFound) {
		return Run{}, false, err
	}
	if old.SnapshotRef == "" {
		return Run{}, false, ErrConflict
	}
	// A run blocked on an unknown model result is interrupted and can never
	// resume; a fresh frozen retry is its only way out.
	if old.Status != "failed" && !(old.Status == "interrupted" && old.RecoveryBlockReason != "") {
		return Run{}, false, ErrConflict
	}
	if err = quiescent(ctx, tx, parent); err != nil {
		return Run{}, false, err
	}
	existing, err = scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE deployment=$1 AND owner_id=$2 AND retry_of=$3 AND status IN ('queued','starting','running','paused','interrupted') ORDER BY created_at DESC LIMIT 1`, s.deployment, owner, parent))
	if err == nil {
		return Run{}, false, ErrConflict
	}
	if !errors.Is(err, ErrNotFound) {
		return Run{}, false, err
	}
	var size, count int
	if err = tx.QueryRow(ctx, `SELECT size_bytes FROM app.artifacts WHERE run_id=$1 AND sha256=$2`, parent, old.SnapshotRef).Scan(&size); err != nil {
		return Run{}, false, ErrConflict
	}
	if size <= 0 {
		return Run{}, false, ErrConflict
	}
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
	_, err = tx.Exec(ctx, `INSERT INTO app.runs(id,deployment,owner_id,request_key,input_hash,company_code,source_mode,exchange_hint,status,retry_of,frozen_input_ref,frozen_input_size) VALUES($1,$2,$3,$4,$5,$6,$7,$8,'queued',$9,$10,$11)`, id, s.deployment, owner, key, digest("retry\x00"+parent), old.CompanyCode, old.SourceMode, old.ExchangeHint, parent, old.SnapshotRef, size)
	if err != nil {
		return Run{}, false, err
	}
	// Preserve source provenance, not responses from the previous model/graph.
	_, err = tx.Exec(ctx, `INSERT INTO app.artifacts(run_id,sha256,size_bytes,kind,attempt_id) SELECT $1,sha256,size_bytes,kind,attempt_id FROM app.artifacts WHERE run_id=$2 AND (sha256=$3 OR kind IN ('source_evidence','sample_snapshot','monitor_frozen_input'))`, id, parent, old.SnapshotRef)
	if err != nil {
		return Run{}, false, err
	}
	payload := map[string]any{"retry_of": parent, "original_snapshot_ref": old.SnapshotRef, "source_mode": old.SourceMode, "fresh_model_budget": 6, "fresh_active_budget_us": ActiveBudget.Microseconds(), "checkpoint_copied": false}
	if err = event(ctx, tx, id, "retry_created", payload); err != nil {
		return Run{}, false, err
	}
	if old.RecoveryBlockReason != "" {
		if err = event(ctx, tx, parent, "unknown_model_acknowledged", map[string]any{"recovery_block_reason": old.RecoveryBlockReason, "retry_run_id": id, "acknowledged_at": time.Now().UTC()}); err != nil {
			return Run{}, false, err
		}
	}
	if err = event(ctx, tx, parent, "retry_linked", map[string]string{"run_id": id, "request_key": key}); err != nil {
		return Run{}, false, err
	}
	out, err := scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE id=$1`, id))
	if err != nil {
		return Run{}, false, err
	}
	return out, true, tx.Commit(ctx)
}
