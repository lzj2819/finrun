package taskstore

import (
	"context"
	"encoding/json"
	"errors"
	"time"

	"github.com/jackc/pgx/v5"
)

func (s *Store) FinishAttempt(ctx context.Context, id, token string, proof ExitProof, target string) error {
	if target != "checkpoint_ready" && target != "failed" && target != "interrupted" && target != "paused" && target != "cancelled" && target != "succeeded" {
		return ErrInvalid
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	active, err := s.lockMeta(ctx, tx)
	if err != nil {
		return err
	}
	if active != id {
		return ErrConflict
	}
	a, err := s.authorized(ctx, tx, id, token)
	if err != nil {
		return err
	}
	if err = s.finish(ctx, tx, a, proof, target); err != nil {
		return err
	}
	return tx.Commit(ctx)
}
func (s *Store) finish(ctx context.Context, tx pgx.Tx, a Attempt, proof ExitProof, target string) error {
	if a.Run.ControlIntent == "cancel" && a.Run.ForcedStopAt == nil {
		target = "cancelled"
	}
	if a.Run.ControlIntent == "pause" && a.Run.ForcedStopAt == nil && (target == "checkpoint_ready" || target == "interrupted") {
		target = "paused"
	}
	if (target == "paused" && a.Run.ControlIntent != "pause") || (target == "cancelled" && a.Run.ControlIntent != "cancel") {
		return ErrConflict
	}
	if !proof.WorkerExited || !proof.WorkerRemoved || proof.ExitedAt.IsZero() || proof.ExitedAt.After(time.Now().Add(time.Second)) || proof.ContainerID != a.WorkerID {
		return ErrConflict
	}
	if proof.ErrorCode != "" && !idPattern.MatchString(proof.ErrorCode) {
		return ErrInvalid
	}
	if a.StartedAt != nil && proof.ExitedAt.Before(*a.StartedAt) {
		return ErrInvalid
	}
	var pending int
	if err := tx.QueryRow(ctx, `SELECT count(*) FROM app.operations WHERE run_id=$1 AND (NOT execution_exited OR status IN ('running','unknown'))`, a.RunID).Scan(&pending); err != nil {
		return err
	}
	if pending != 0 {
		return ErrConflict
	}
	exceeded, err := account(ctx, tx, a, proof.ExitedAt, "finish")
	if err != nil {
		return err
	}
	if exceeded && target == "paused" {
		target = "failed"
		proof.ErrorCode = "TASK_TIMEOUT"
	}
	if exceeded && target == "succeeded" {
		target = "failed"
		proof.ErrorCode = "TASK_TIMEOUT"
	}
	if target == "checkpoint_ready" {
		if a.Run.SnapshotRef == "" || a.Run.CandidateRef == "" || proof.ExitCode != 0 || proof.ErrorCode != "" || exceeded {
			return ErrConflict
		}
	}
	if target == "succeeded" && (a.Run.InputContract != HistoryContract || (a.Run.PipelineKind != "history_view" && a.Run.PipelineKind != "history_check") || a.Run.SnapshotRef == "" || a.Run.HistoryReceiptRef == "" || a.Run.ModelBudgetUsed != 0 || proof.ExitCode != 0 || proof.ErrorCode != "" || exceeded) {
		return ErrConflict
	}
	if err := requireTransition(a.Run.Status, target, a.Run.InputContract); err != nil {
		return err
	}
	raw, err := json.Marshal(proof)
	if err != nil {
		return err
	}
	if _, err = tx.Exec(ctx, `UPDATE app.attempts SET status='exited',exited_at=$2,exit_proof=$3::jsonb WHERE id=$1`, a.ID, proof.ExitedAt, string(raw)); err != nil {
		return err
	}
	if _, err = tx.Exec(ctx, `UPDATE app.runs SET status=$2 WHERE id=$1`, a.RunID, target); err != nil {
		return err
	}
	tag, err := tx.Exec(ctx, `UPDATE app.runtime_meta SET active_attempt_id=NULL WHERE deployment=$1 AND active_attempt_id=$2`, s.deployment, a.ID)
	if err != nil {
		return err
	}
	if tag.RowsAffected() != 1 {
		return ErrConflict
	}
	return event(ctx, tx, a.RunID, "attempt_finished", map[string]any{"attempt_id": a.ID, "status": target, "exit_code": proof.ExitCode, "error_code": proof.ErrorCode, "exited": true, "removed": true})
}

// RecoverAttempt is private to the single trusted controller after Docker and
// data operation reconciliation. It invalidates the old epoch without reviving
// a worker token or marking an interrupted task successful.
func (s *Store) RecoverAttempt(ctx context.Context, id string, proof ExitProof) error {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	active, err := s.lockMeta(ctx, tx)
	if err != nil {
		return err
	}
	if active != id {
		return ErrConflict
	}
	var runID string
	if err = tx.QueryRow(ctx, `SELECT a.run_id FROM app.attempts a JOIN app.runs r ON r.id=a.run_id WHERE a.id=$1 AND r.deployment=$2`, id, s.deployment).Scan(&runID); err != nil {
		if errors.Is(err, pgx.ErrNoRows) {
			return ErrNotFound
		}
		return err
	}
	r, err := scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE id=$1 FOR UPDATE`, runID))
	if err != nil {
		return err
	}
	a, err := scanAttempt(tx.QueryRow(ctx, `SELECT `+attemptCols+` FROM app.attempts WHERE id=$1 FOR UPDATE`, id))
	if err != nil {
		return err
	}
	a.Run = r
	if a.Status == "exited" || a.Epoch != r.Epoch {
		return ErrConflict
	}
	if err = s.finish(ctx, tx, a, proof, "interrupted"); err != nil {
		return err
	}
	return tx.Commit(ctx)
}

// ReconcileWorker records a Docker ID lost in the create/save crash window.
// The caller must inspect exact deployment/run/attempt labels, name and image
// first. This method never invents or changes a pre-existing creation intent.
func (s *Store) ReconcileWorker(ctx context.Context, id, name, image, containerID string) error {
	if containerID == "" || len(containerID) > 128 {
		return ErrInvalid
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	active, err := s.lockMeta(ctx, tx)
	if err != nil {
		return err
	}
	if active != id {
		return ErrConflict
	}
	var runID string
	if err = tx.QueryRow(ctx, `SELECT run_id FROM app.attempts WHERE id=$1`, id).Scan(&runID); err != nil {
		return err
	}
	r, err := scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE id=$1 AND deployment=$2 FOR UPDATE`, runID, s.deployment))
	if err != nil {
		return err
	}
	a, err := scanAttempt(tx.QueryRow(ctx, `SELECT `+attemptCols+` FROM app.attempts WHERE id=$1 FOR UPDATE`, id))
	if err != nil {
		return err
	}
	if a.CreateIntentAt == nil || a.WorkerName != name || a.WorkerImage != image || a.Status == "exited" || a.Epoch != r.Epoch {
		return ErrConflict
	}
	if a.WorkerID != "" {
		if a.WorkerID == containerID {
			return nil
		}
		return ErrConflict
	}
	if _, err = tx.Exec(ctx, `UPDATE app.attempts SET worker_id=$2 WHERE id=$1`, id, containerID); err != nil {
		return err
	}
	if err = event(ctx, tx, runID, "worker_reconciled", map[string]string{"attempt_id": id, "container_id": containerID}); err != nil {
		return err
	}
	return tx.Commit(ctx)
}

func (s *Store) PendingAttempts(ctx context.Context) ([]Attempt, error) {
	rows, err := s.pool.Query(ctx, `SELECT a.id FROM app.attempts a JOIN app.runs r ON r.id=a.run_id WHERE r.deployment=$1 AND a.status<>'exited' ORDER BY a.created_at,a.id`, s.deployment)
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
	out := []Attempt{}
	for _, id := range ids {
		a, e := scanAttempt(s.pool.QueryRow(ctx, `SELECT `+attemptCols+` FROM app.attempts WHERE id=$1`, id))
		if e != nil {
			return nil, e
		}
		a.Run, e = scanRun(s.pool.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE id=$1`, a.RunID))
		if e != nil {
			return nil, e
		}
		out = append(out, a)
	}
	return out, nil
}
