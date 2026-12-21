package taskstore

import (
	"context"
	"encoding/json"
	"finrun/internal/history"
	"time"

	"github.com/jackc/pgx/v5"
)

func (v VersionPins) valid() bool {
	image := func(s string) bool { return len(s) == 71 && s[:7] == "sha256:" && hashPattern.MatchString(s[7:]) }
	mapping := v.MappingVersion == history.LegacyMappingVersion || v.MappingVersion == history.MappingSetVersion
	if v.InputContract == HistoryContract && v.WorkflowVersion == "history-view.1.0" {
		return image(v.WorkerImage) && v.ToolImage == "" && v.PromptVersion == "" && v.RulesVersion == "" && v.ModelName == "" && v.AnalysisVersion == "" && mapping && idPattern.MatchString(v.RuntimeVersion)
	}
	if v.InputContract == HistoryContract && v.WorkflowVersion == "history-check.1.0" {
		return image(v.WorkerImage) && image(v.ToolImage) && v.PromptVersion == "" && v.ModelName == "" && v.RulesVersion == "history-demo.1.0" && v.AnalysisVersion == "history-analysis.1.0" && mapping && idPattern.MatchString(v.RuntimeVersion)
	}
	if v.InputContract != "" && (v.InputContract != HistoryContract || !idPattern.MatchString(v.AnalysisVersion) || !idPattern.MatchString(v.MappingVersion)) {
		return false
	}
	return image(v.WorkerImage) && image(v.ToolImage) && idPattern.MatchString(v.WorkflowVersion) && idPattern.MatchString(v.PromptVersion) && idPattern.MatchString(v.RulesVersion) && idPattern.MatchString(v.ModelName) && idPattern.MatchString(v.RuntimeVersion)
}

// PinVersions runs before Docker create. Old ledger rows remain readable but
// a run that actually executed without version pins cannot be resumed safely.
func (s *Store) PinVersions(ctx context.Context, id, token string, pins VersionPins) error {
	if !pins.valid() {
		return ErrInvalid
	}
	return s.writeAttempt(ctx, id, token, func(tx pgx.Tx, a Attempt) error {
		if (a.Run.InputContract == HistoryContract) != (pins.InputContract == HistoryContract) {
			return ErrIncompatible
		}
		if a.Run.Observation() && pins.WorkflowVersion != "history-check.1.0" {
			return ErrIncompatible
		}
		if a.Run.PipelineKind == "history_view" && !a.Run.Quick() && pins.WorkflowVersion != "history-view.1.0" {
			return ErrIncompatible
		}
		if a.Run.VersionPins != (VersionPins{}) {
			if a.Run.VersionPins == pins {
				return nil
			}
			return ErrIncompatible
		}
		if a.Run.ControlIntent != "" {
			return controlError(a.Run.ControlIntent)
		}
		if a.Status != "starting" || a.CreateIntentAt != nil {
			return ErrConflict
		}
		var executed bool
		if err := tx.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM app.attempts WHERE run_id=$1 AND started_at IS NOT NULL)`, a.RunID).Scan(&executed); err != nil {
			return err
		}
		if executed {
			return ErrIncompatible
		}
		raw, _ := json.Marshal(pins)
		if _, err := tx.Exec(ctx, `UPDATE app.runs SET version_pins=$2::jsonb WHERE id=$1`, a.RunID, string(raw)); err != nil {
			return err
		}
		return event(ctx, tx, a.RunID, "versions_pinned", pins)
	})
}

func quiescent(ctx context.Context, tx pgx.Tx, runID string) error {
	var pending int
	err := tx.QueryRow(ctx, `SELECT (SELECT count(*) FROM app.attempts WHERE run_id=$1 AND status<>'exited')+(SELECT count(*) FROM app.operations WHERE run_id=$1 AND (NOT execution_exited OR status IN ('running','unknown')))`, runID).Scan(&pending)
	if err != nil {
		return err
	}
	if pending != 0 {
		return ErrConflict
	}
	return nil
}

func (s *Store) requestControl(ctx context.Context, owner, id, intent string) (Run, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return Run{}, err
	}
	defer tx.Rollback(ctx)
	if _, err = s.lockMeta(ctx, tx); err != nil {
		return Run{}, err
	}
	r, err := scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE deployment=$1 AND owner_id=$2 AND id=$3 FOR UPDATE`, s.deployment, owner, id))
	if err != nil {
		return Run{}, err
	}
	target := r.Status
	if intent == "pause" && r.InputContract == HistoryContract && (r.PipelineKind == "history_view" || r.PipelineKind == "history_check") {
		return Run{}, ErrConflict
	}
	if intent == "pause" {
		if r.ControlIntent == "cancel" {
			return Run{}, controlError(r.ControlIntent)
		}
		switch r.Status {
		case "paused":
			return r, nil
		case "queued":
			if err = quiescent(ctx, tx, id); err != nil {
				return Run{}, err
			}
			target = "paused"
		case "starting", "running":
			if r.ControlIntent == "pause" {
				return r, nil
			}
		default:
			return Run{}, ErrConflict
		}
	} else {
		switch r.Status {
		case "cancelled":
			return r, nil
		case "queued", "paused", "interrupted":
			if err = quiescent(ctx, tx, id); err != nil {
				return Run{}, err
			}
			target = "cancelled"
		case "starting", "running":
			if r.ControlIntent == "cancel" {
				return r, nil
			}
		default:
			return Run{}, ErrConflict
		}
	}
	if target != r.Status {
		if err = requireTransition(r.Status, target, r.InputContract); err != nil {
			return Run{}, err
		}
	}
	if _, err = tx.Exec(ctx, `UPDATE app.runs SET control_intent=$2,status=$3,control_requested_at=clock_timestamp() WHERE id=$1`, id, intent, target); err != nil {
		return Run{}, err
	}
	kind := intent + "_requested"
	if target == "paused" || target == "cancelled" {
		kind = target
	}
	if err = event(ctx, tx, id, kind, map[string]string{"phase": r.Status, "status": target}); err != nil {
		return Run{}, err
	}
	r, err = scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE id=$1`, id))
	if err != nil {
		return Run{}, err
	}
	return r, tx.Commit(ctx)
}

func (s *Store) RequestPause(ctx context.Context, owner, id string) (Run, error) {
	return s.requestControl(ctx, owner, id, "pause")
}
func (s *Store) RequestCancel(ctx context.Context, owner, id string) (Run, error) {
	return s.requestControl(ctx, owner, id, "cancel")
}

// RequestForceStop escalates an already-requested pause or cancel into an
// immediate stop. It only marks intent: the controller cancels the attempt,
// the settle path stops the worker, marks in-flight model operations unknown
// (the run stays blocked for audit) and finishes failed/USER_FORCED_STOP. The
// original operation is never re-sent; only a fresh frozen retry may follow.
func (s *Store) RequestForceStop(ctx context.Context, owner, id string) (Run, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return Run{}, err
	}
	defer tx.Rollback(ctx)
	if _, err = s.lockMeta(ctx, tx); err != nil {
		return Run{}, err
	}
	r, err := scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE deployment=$1 AND owner_id=$2 AND id=$3 FOR UPDATE`, s.deployment, owner, id))
	if err != nil {
		return Run{}, err
	}
	if r.Status != "starting" && r.Status != "running" {
		return Run{}, ErrConflict
	}
	if r.ControlIntent != "pause" && r.ControlIntent != "cancel" {
		return Run{}, ErrConflict
	}
	if r.ForcedStopAt != nil {
		return r, nil
	}
	if _, err = tx.Exec(ctx, `UPDATE app.runs SET forced_stop_at=clock_timestamp() WHERE id=$1`, id); err != nil {
		return Run{}, err
	}
	if err = event(ctx, tx, id, "force_stop_requested", map[string]string{"phase": r.Status, "control_intent": r.ControlIntent, "control_requested_at": r.ControlRequestedAt.Format(time.RFC3339Nano)}); err != nil {
		return Run{}, err
	}
	r, err = scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE id=$1`, id))
	if err != nil {
		return Run{}, err
	}
	return r, tx.Commit(ctx)
}

// Resume is an admission transaction, never a Docker start. A later Claim
// increments epoch and creates the only new attempt. Paused waiting time,
// frozen inputs, version pins and model/time usage are never reset.
func (s *Store) Resume(ctx context.Context, owner, id string, pins VersionPins) (Run, bool, error) {
	if !pins.valid() {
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
	r, err := scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE deployment=$1 AND owner_id=$2 AND id=$3 FOR UPDATE`, s.deployment, owner, id))
	if err != nil {
		return Run{}, false, err
	}
	if r.Status != "paused" && r.Status != "interrupted" {
		if r.Status == "queued" || r.Status == "starting" || r.Status == "running" {
			var resumed bool
			if err = tx.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM app.run_events WHERE run_id=$1 AND kind='resumed')`, id).Scan(&resumed); err != nil {
				return Run{}, false, err
			}
			if resumed && r.VersionPins == pins {
				return r, false, nil
			}
		}
		return Run{}, false, ErrConflict
	}
	if r.ControlIntent == "cancel" {
		return Run{}, false, controlError(r.ControlIntent)
	}
	if err = quiescent(ctx, tx, id); err != nil {
		return Run{}, false, err
	}
	if r.RecoveryBlockReason != "" {
		return Run{}, false, ErrUnsafeRecovery
	}
	if r.ActiveElapsedUS >= r.ActiveBudgetUS {
		return Run{}, false, ErrBudget
	}
	if r.VersionPins == (VersionPins{}) {
		var executed bool
		if err = tx.QueryRow(ctx, `SELECT EXISTS(SELECT 1 FROM app.attempts WHERE run_id=$1 AND started_at IS NOT NULL)`, id).Scan(&executed); err != nil {
			return Run{}, false, err
		}
		if executed {
			return Run{}, false, ErrIncompatible
		}
	} else if r.VersionPins != pins {
		return Run{}, false, ErrIncompatible
	}
	var count int
	if err = tx.QueryRow(ctx, `SELECT count(*) FROM app.runs WHERE deployment=$1 AND status='queued'`, s.deployment).Scan(&count); err != nil {
		return Run{}, false, err
	}
	if count >= QueueCapacity {
		return Run{}, false, ErrQueueFull
	}
	raw, _ := json.Marshal(pins)
	if err = requireTransition(r.Status, "queued", r.InputContract); err != nil {
		return Run{}, false, err
	}
	if _, err = tx.Exec(ctx, `UPDATE app.runs SET status='queued',control_intent='',control_requested_at=NULL,queued_at=clock_timestamp(),version_pins=$2::jsonb WHERE id=$1`, id, string(raw)); err != nil {
		return Run{}, false, err
	}
	if err = event(ctx, tx, id, "resumed", map[string]any{"previous_status": r.Status, "previous_epoch": r.Epoch}); err != nil {
		return Run{}, false, err
	}
	r, err = scanRun(tx.QueryRow(ctx, `SELECT `+runCols+` FROM app.runs WHERE id=$1`, id))
	if err != nil {
		return Run{}, false, err
	}
	return r, true, tx.Commit(ctx)
}
