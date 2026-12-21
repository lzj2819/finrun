package taskstore

import (
	"context"
	"errors"
	"time"

	"github.com/jackc/pgx/v5"
)

// BeginOperation records intent before a physical side effect. Successful
// results are reusable only under the same run/logical key/input hash/kind.
// A pending or unknown prior execution is never silently repeated.
func (s *Store) BeginOperation(ctx context.Context, id, token, key, physicalID, kind, inputHash string) (Operation, bool, error) {
	return s.beginOperation(ctx, id, token, key, physicalID, kind, inputHash, nil)
}

// BeginStepOperation keeps a pre-pause current step and its operation intent in
// one transaction. A separate ValidateStep followed by BeginOperation would
// leave a control-request race between the two checks.
func (s *Store) BeginStepOperation(ctx context.Context, id, token, key, physicalID, kind, inputHash, stepID, stepToken string) (Operation, bool, error) {
	if !idPattern.MatchString(stepID) || !hashPattern.MatchString(stepToken) {
		return Operation{}, false, ErrUnauthorized
	}
	return s.beginOperation(ctx, id, token, key, physicalID, kind, inputHash, &StepPermit{StepID: stepID, Token: stepToken})
}

func (s *Store) beginOperation(ctx context.Context, id, token, key, physicalID, kind, inputHash string, permit *StepPermit) (Operation, bool, error) {
	if !idPattern.MatchString(key) || !idPattern.MatchString(physicalID) || !hashPattern.MatchString(inputHash) || (kind != "data" && kind != "tool" && kind != "model") {
		return Operation{}, false, ErrInvalid
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return Operation{}, false, err
	}
	defer tx.Rollback(ctx)
	a, err := s.authorized(ctx, tx, id, token)
	if err != nil {
		return Operation{}, false, err
	}
	if a.Status != "running" {
		return Operation{}, false, ErrConflict
	}
	if a.Run.PipelineKind == "history_view" && kind != "data" && !(a.Run.Quick() && kind == "tool" && key == "history_observation") {
		return Operation{}, false, ErrInvalid
	}
	if a.Run.PipelineKind == "history_check" && kind == "model" {
		return Operation{}, false, ErrInvalid
	}
	if a.Run.ControlIntent == "cancel" {
		return Operation{}, false, controlError(a.Run.ControlIntent)
	}
	var info StepInfo
	if permit != nil {
		info, err = validateStep(ctx, tx, a, token, permit.StepID, permit.Token)
		if err != nil {
			return Operation{}, false, err
		}
	} else if a.Run.ControlIntent != "" {
		return Operation{}, false, controlError(a.Run.ControlIntent)
	}
	retry := false
	o, err := scanOperation(tx.QueryRow(ctx, `SELECT `+operationCols+` FROM app.operations WHERE run_id=$1 AND logical_key=$2 FOR UPDATE`, a.RunID, key))
	if err == nil {
		if o.InputHash != inputHash || o.Kind != kind {
			return Operation{}, false, ErrConflict
		}
		if o.Status == "completed" && o.ExecutionExited {
			return o, false, nil
		}
		if o.AttemptID == id && o.PhysicalID == physicalID && o.Status == "running" {
			return o, false, nil
		}
		if o.Status == "failed" && o.ExecutionExited && o.AttemptID != id && (kind == "data" || kind == "tool") && o.RecoveryBlockReason == "" {
			retry = true
		} else {
			return Operation{}, false, ErrConflict
		}
	}
	if err != nil && !errors.Is(err, ErrNotFound) {
		return Operation{}, false, err
	}
	if permit != nil && info.Status != "granted" {
		return Operation{}, false, controlError(a.Run.ControlIntent)
	}
	var usedID bool
	if err = tx.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM app.operations WHERE physical_id=$1) OR EXISTS(SELECT 1 FROM app.operation_history WHERE physical_id=$1)`, physicalID).Scan(&usedID); err != nil {
		return Operation{}, false, err
	}
	if usedID {
		return Operation{}, false, ErrConflict
	}
	exhausted, err := account(ctx, tx, a, time.Now().UTC(), "operation")
	if err != nil {
		return Operation{}, false, err
	}
	if exhausted {
		if e := tx.Commit(ctx); e != nil {
			return Operation{}, false, e
		}
		return Operation{}, false, ErrBudget
	}
	if kind == "model" {
		if err = reserveHistoryValidationSend(ctx, tx, a.RunID); err != nil {
			return Operation{}, false, err
		}
		tag, e := tx.Exec(ctx, `UPDATE app.runs SET model_budget_used=model_budget_used+1 WHERE id=$1 AND model_budget_used<model_budget_limit`, a.RunID)
		if e != nil {
			return Operation{}, false, e
		}
		if tag.RowsAffected() != 1 {
			return Operation{}, false, ErrBudget
		}
	}
	opID := o.ID
	eventKind := "operation_started"
	if retry {
		if _, err = tx.Exec(ctx, `INSERT INTO app.operation_history(physical_id,operation_id,run_id,attempt_id,execution) SELECT physical_id,id,run_id,attempt_id,to_jsonb(o) FROM app.operations o WHERE id=$1`, o.ID); err != nil {
			return Operation{}, false, err
		}
		if _, err = tx.Exec(ctx, `UPDATE app.operations SET attempt_id=$2,physical_id=$3,status='running',result_ref='',service_instance_id='',execution_exited=false,created_at=clock_timestamp(),completed_at=NULL WHERE id=$1`, o.ID, id, physicalID); err != nil {
			return Operation{}, false, err
		}
		eventKind = "operation_retried"
	} else {
		opID, err = newID("o_")
		if err != nil {
			return Operation{}, false, err
		}
		if _, err = tx.Exec(ctx, `INSERT INTO app.operations(id,run_id,attempt_id,logical_key,physical_id,kind,input_hash,status) VALUES($1,$2,$3,$4,$5,$6,$7,'running')`, opID, a.RunID, id, key, physicalID, kind, inputHash); err != nil {
			return Operation{}, false, err
		}
	}
	if err = event(ctx, tx, a.RunID, eventKind, map[string]string{"operation_id": opID, "kind": kind, "logical_key": key, "physical_id": physicalID, "previous_attempt_id": o.AttemptID, "previous_physical_id": o.PhysicalID}); err != nil {
		return Operation{}, false, err
	}
	o, err = scanOperation(tx.QueryRow(ctx, `SELECT `+operationCols+` FROM app.operations WHERE id=$1`, opID))
	if err != nil {
		return Operation{}, false, err
	}
	err = tx.Commit(ctx)
	return o, true, err
}

func (s *Store) BindOperationInstance(ctx context.Context, id, token, opID, instanceID string) error {
	if !idPattern.MatchString(instanceID) {
		return ErrInvalid
	}
	return s.writeAttempt(ctx, id, token, func(tx pgx.Tx, a Attempt) error {
		if a.Run.ControlIntent == "cancel" {
			return controlError(a.Run.ControlIntent)
		}
		tag, err := tx.Exec(ctx, `UPDATE app.operations SET service_instance_id=$3 WHERE id=$1 AND attempt_id=$2 AND status='running' AND (service_instance_id='' OR service_instance_id=$3)`, opID, id, instanceID)
		if err != nil {
			return err
		}
		if tag.RowsAffected() != 1 {
			return ErrConflict
		}
		return nil
	})
}

func checkArtifact(ctx context.Context, tx pgx.Tx, runID, ref string) error {
	if !hashPattern.MatchString(ref) {
		return ErrInvalid
	}
	var ok bool
	if err := tx.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM app.artifacts WHERE run_id=$1 AND sha256=$2)`, runID, ref).Scan(&ok); err != nil {
		return err
	}
	if !ok {
		return ErrConflict
	}
	return nil
}
func (s *Store) CompleteOperation(ctx context.Context, id, token, opID, resultRef string) error {
	return s.writeAttempt(ctx, id, token, func(tx pgx.Tx, a Attempt) error {
		if a.Run.ControlIntent == "cancel" {
			return controlError(a.Run.ControlIntent)
		}
		if err := checkArtifact(ctx, tx, a.RunID, resultRef); err != nil {
			return err
		}
		o, err := scanOperation(tx.QueryRow(ctx, `SELECT `+operationCols+` FROM app.operations WHERE id=$1 AND run_id=$2 FOR UPDATE`, opID, a.RunID))
		if err != nil {
			return err
		}
		if o.AttemptID != id {
			return ErrConflict
		}
		if o.Status == "completed" && o.ResultRef == resultRef && o.ExecutionExited {
			return nil
		}
		if o.Status != "running" {
			return ErrConflict
		}
		if _, err = tx.Exec(ctx, `UPDATE app.operations SET status='completed',result_ref=$2,execution_exited=true,completed_at=clock_timestamp() WHERE id=$1`, opID, resultRef); err != nil {
			return err
		}
		return event(ctx, tx, a.RunID, "operation_completed", map[string]string{"operation_id": opID, "result_ref": resultRef})
	})
}
func (s *Store) FailOperation(ctx context.Context, id, token, opID, errorRef string, exited bool) error {
	return s.writeAttempt(ctx, id, token, func(tx pgx.Tx, a Attempt) error {
		if errorRef != "" {
			if err := checkArtifact(ctx, tx, a.RunID, errorRef); err != nil {
				return err
			}
		}
		status := "unknown"
		if exited {
			status = "failed"
		}
		tag, err := tx.Exec(ctx, `UPDATE app.operations SET status=$3,result_ref=$4,execution_exited=$5,completed_at=CASE WHEN $5 THEN clock_timestamp() ELSE NULL END WHERE id=$1 AND attempt_id=$2 AND status IN ('running','unknown')`, opID, id, status, errorRef, exited)
		if err != nil {
			return err
		}
		if tag.RowsAffected() != 1 {
			return ErrConflict
		}
		return event(ctx, tx, a.RunID, "operation_"+status, map[string]string{"operation_id": opID})
	})
}

// PendingOperations is a controller-only recovery API, never a public route.
func (s *Store) PendingOperations(ctx context.Context, attemptID string) ([]Operation, error) {
	rows, err := s.pool.Query(ctx, `SELECT `+operationCols+` FROM app.operations WHERE attempt_id=$1 AND NOT execution_exited AND run_id IN (SELECT id FROM app.runs WHERE deployment=$2) ORDER BY created_at,id`, attemptID, s.deployment)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []Operation{}
	for rows.Next() {
		o, e := scanOperation(rows)
		if e != nil {
			return nil, e
		}
		out = append(out, o)
	}
	return out, rows.Err()
}

// ReconcileOperation requires controller-confirmed physical exit (including a
// data-service generation change plus old container exit). No worker endpoint
// exposes it; it cannot turn an unknown effect into a successful result.
func (s *Store) ReconcileOperation(ctx context.Context, attemptID, opID, errorRef string) error {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return err
	}
	defer tx.Rollback(ctx)
	var runID string
	if err = tx.QueryRow(ctx, `SELECT a.run_id FROM app.attempts a JOIN app.runs r ON r.id=a.run_id WHERE a.id=$1 AND r.deployment=$2`, attemptID, s.deployment).Scan(&runID); err != nil {
		return err
	}
	if _, err = scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE id=$1 FOR UPDATE`, runID)); err != nil {
		return err
	}
	if errorRef != "" {
		if err = checkArtifact(ctx, tx, runID, errorRef); err != nil {
			return err
		}
	}
	tag, err := tx.Exec(ctx, `UPDATE app.operations SET status='failed',execution_exited=true,result_ref=$3,completed_at=clock_timestamp(),recovery_block_reason=CASE WHEN kind='model' THEN 'MODEL_RESULT_UNRECORDED' ELSE '' END WHERE id=$1 AND attempt_id=$2 AND NOT execution_exited`, opID, attemptID, errorRef)
	if err != nil {
		return err
	}
	if tag.RowsAffected() == 0 {
		return ErrConflict
	}
	if _, err = tx.Exec(ctx, `UPDATE app.runs SET recovery_block_reason='MODEL_RESULT_UNRECORDED' WHERE id=$1 AND EXISTS(SELECT 1 FROM app.operations WHERE id=$2 AND recovery_block_reason='MODEL_RESULT_UNRECORDED')`, runID, opID); err != nil {
		return err
	}
	if err = event(ctx, tx, runID, "operation_reconciled", map[string]string{"operation_id": opID, "outcome": "failed"}); err != nil {
		return err
	}
	return tx.Commit(ctx)
}

func (s *Store) RegisterArtifacts(ctx context.Context, id, token string, items []Artifact) error {
	if len(items) == 0 || len(items) > 128 {
		return ErrInvalid
	}
	return s.writeAttempt(ctx, id, token, func(tx pgx.Tx, a Attempt) error {
		for _, item := range items {
			if !hashPattern.MatchString(item.SHA256) || item.Size < 0 || item.Size > 32<<20 || !idPattern.MatchString(item.Kind) {
				return ErrInvalid
			}
			if _, err := tx.Exec(ctx, `INSERT INTO app.artifacts(run_id,sha256,size_bytes,kind,attempt_id) VALUES($1,$2,$3,$4,$5) ON CONFLICT DO NOTHING`, a.RunID, item.SHA256, item.Size, item.Kind, id); err != nil {
				return err
			}
			var size int
			if err := tx.QueryRow(ctx, `SELECT size_bytes FROM app.artifacts WHERE run_id=$1 AND sha256=$2`, a.RunID, item.SHA256).Scan(&size); err != nil {
				return err
			}
			if size != item.Size {
				return ErrConflict
			}
		}
		return nil
	})
}
func (s *Store) Artifact(ctx context.Context, owner, runID, ref string) (Artifact, error) {
	var a Artifact
	err := s.pool.QueryRow(ctx, `SELECT a.sha256,a.size_bytes,a.kind FROM app.artifacts a JOIN app.runs r ON r.id=a.run_id WHERE r.deployment=$1 AND r.owner_id=$2 AND r.id=$3 AND a.sha256=$4`, s.deployment, owner, runID, ref).Scan(&a.SHA256, &a.Size, &a.Kind)
	if errors.Is(err, pgx.ErrNoRows) {
		err = ErrNotFound
	}
	return a, err
}
func (s *Store) FreezeSnapshot(ctx context.Context, id, token, ref string) error {
	return s.writeAttempt(ctx, id, token, func(tx pgx.Tx, a Attempt) error {
		if a.Run.ControlIntent == "cancel" {
			return controlError(a.Run.ControlIntent)
		}
		if err := checkArtifact(ctx, tx, a.RunID, ref); err != nil {
			return err
		}
		if a.Run.SnapshotRef != "" {
			if a.Run.SnapshotRef == ref {
				return nil
			}
			return ErrConflict
		}
		if _, err := tx.Exec(ctx, `UPDATE app.runs SET snapshot_ref=$2 WHERE id=$1`, a.RunID, ref); err != nil {
			return err
		}
		return event(ctx, tx, a.RunID, "snapshot_frozen", map[string]string{"snapshot_ref": ref})
	})
}
func (s *Store) RecordCandidate(ctx context.Context, id, token, ref string) error {
	return s.writeAttempt(ctx, id, token, func(tx pgx.Tx, a Attempt) error {
		if a.Run.ControlIntent == "cancel" {
			return controlError(a.Run.ControlIntent)
		}
		if a.Run.SnapshotRef == "" {
			return ErrConflict
		}
		if err := checkArtifact(ctx, tx, a.RunID, ref); err != nil {
			return err
		}
		if a.Run.CandidateRef != "" {
			if a.Run.CandidateRef == ref {
				return nil
			}
			return ErrConflict
		}
		if _, err := tx.Exec(ctx, `UPDATE app.runs SET candidate_ref=$2 WHERE id=$1`, a.RunID, ref); err != nil {
			return err
		}
		return event(ctx, tx, a.RunID, "metrics_checkpoint_saved", map[string]string{"candidate_ref": ref})
	})
}
