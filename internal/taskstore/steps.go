package taskstore

import (
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/hex"
	"errors"
	"time"

	"github.com/jackc/pgx/v5"
)

func stepToken(attemptToken, stepID, inputHash string) string {
	mac := hmac.New(sha256.New, []byte(attemptToken))
	mac.Write([]byte("finrun.step.v1\x00" + stepID + "\x00" + inputHash))
	return hex.EncodeToString(mac.Sum(nil))
}

// Permit persists a gate before the next effect. A logical step has one input
// hash for the run. Replaying the same gate does not add another event or
// consume a model send. S5 can rebind that gate only to a newer current attempt.
func (s *Store) Permit(ctx context.Context, id, token, stepID, inputHash string) (StepPermit, error) {
	if !idPattern.MatchString(stepID) || !hashPattern.MatchString(inputHash) {
		return StepPermit{}, ErrInvalid
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return StepPermit{}, err
	}
	defer tx.Rollback(ctx)
	a, err := s.authorized(ctx, tx, id, token)
	if err != nil {
		return StepPermit{}, err
	}
	if a.Status != "running" || a.Run.Status != "running" {
		return StepPermit{}, ErrConflict
	}
	if a.Run.ControlIntent != "" {
		return StepPermit{}, controlError(a.Run.ControlIntent)
	}
	exceeded, err := account(ctx, tx, a, time.Now().UTC(), "permit")
	if err != nil {
		return StepPermit{}, err
	}
	if exceeded {
		if err = tx.Commit(ctx); err != nil {
			return StepPermit{}, err
		}
		return StepPermit{}, ErrBudget
	}
	clear := stepToken(token, stepID, inputHash)
	var storedInput, oldAttempt string
	err = tx.QueryRow(ctx, `SELECT input_hash,attempt_id FROM app.steps WHERE run_id=$1 AND step_id=$2 FOR UPDATE`, a.RunID, stepID).Scan(&storedInput, &oldAttempt)
	if err == nil {
		if storedInput != inputHash {
			return StepPermit{}, ErrConflict
		}
		if oldAttempt == id {
			if err = tx.Commit(ctx); err != nil {
				return StepPermit{}, err
			}
			return StepPermit{StepID: stepID, Token: clear}, nil
		}
		if _, err = tx.Exec(ctx, `UPDATE app.steps SET attempt_id=$3,epoch=$4,token_hash=$5,status='granted',updated_at=clock_timestamp() WHERE run_id=$1 AND step_id=$2`, a.RunID, stepID, id, a.Epoch, digest(clear)); err != nil {
			return StepPermit{}, err
		}
	} else if errors.Is(err, pgx.ErrNoRows) {
		if _, err = tx.Exec(ctx, `INSERT INTO app.steps(run_id,step_id,input_hash,attempt_id,epoch,token_hash) VALUES($1,$2,$3,$4,$5,$6)`, a.RunID, stepID, inputHash, id, a.Epoch, digest(clear)); err != nil {
			return StepPermit{}, err
		}
	} else {
		return StepPermit{}, err
	}
	if _, err = tx.Exec(ctx, `UPDATE app.steps SET status='completed',updated_at=clock_timestamp() WHERE run_id=$1 AND step_id<>$2 AND status='granted'`, a.RunID, stepID); err != nil {
		return StepPermit{}, err
	}
	if err = event(ctx, tx, a.RunID, "step_permitted", map[string]any{"step_id": stepID, "input_hash": inputHash, "attempt_id": id, "epoch": a.Epoch}); err != nil {
		return StepPermit{}, err
	}
	if err = tx.Commit(ctx); err != nil {
		return StepPermit{}, err
	}
	return StepPermit{StepID: stepID, Token: clear}, nil
}

// ValidateStep checks the current attempt and the persisted permit, returning
// the immutable input identity rather than a persisted cleartext credential.
// Result reconciliation remains possible after a budget expires; Permit and
// BeginOperation, which authorize new work, enforce the active time budget.
func (s *Store) ValidateStep(ctx context.Context, id, token, stepID, permitToken string) (StepInfo, error) {
	if !idPattern.MatchString(stepID) || !hashPattern.MatchString(permitToken) {
		return StepInfo{}, ErrUnauthorized
	}
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return StepInfo{}, err
	}
	defer tx.Rollback(ctx)
	a, err := s.authorized(ctx, tx, id, token)
	if err != nil {
		return StepInfo{}, err
	}
	if a.Status != "running" || a.Run.Status != "running" {
		return StepInfo{}, ErrUnauthorized
	}
	return validateStep(ctx, tx, a, token, stepID, permitToken)
}

func validateStep(ctx context.Context, tx pgx.Tx, a Attempt, token, stepID, permitToken string) (StepInfo, error) {
	if a.Run.ControlIntent == "cancel" {
		return StepInfo{}, controlError(a.Run.ControlIntent)
	}
	var info StepInfo
	var attemptID, stored string
	var epoch int64
	err := tx.QueryRow(ctx, `SELECT step_id,input_hash,status,attempt_id,epoch,token_hash FROM app.steps WHERE run_id=$1 AND step_id=$2`, a.RunID, stepID).Scan(&info.StepID, &info.InputHash, &info.Status, &attemptID, &epoch, &stored)
	if errors.Is(err, pgx.ErrNoRows) {
		return StepInfo{}, ErrUnauthorized
	}
	if err != nil {
		return StepInfo{}, err
	}
	if attemptID != a.ID || epoch != a.Epoch || subtle.ConstantTimeCompare([]byte(stored), []byte(digest(permitToken))) != 1 || subtle.ConstantTimeCompare([]byte(permitToken), []byte(stepToken(token, stepID, info.InputHash))) != 1 {
		return StepInfo{}, ErrUnauthorized
	}
	if a.Run.ControlIntent == "pause" && info.Status != "granted" {
		return StepInfo{}, controlError(a.Run.ControlIntent)
	}
	return info, nil
}
