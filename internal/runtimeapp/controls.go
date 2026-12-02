package runtimeapp

import (
	"context"
	"errors"
	"reflect"
	"time"

	"finrun/internal/taskapi"
	"finrun/internal/taskstore"
)

type controlStore struct {
	apiStore
	runtime *Runtime
}

func (r *Runtime) versions() taskstore.VersionPins {
	version := "finrun-runtime-0.1.0-"
	if r.cfg.MonitorEnabled {
		version = "finrun-runtime-0.3.0-"
	}
	return taskstore.VersionPins{WorkerImage: r.cfg.WorkerImage, ToolImage: r.cfg.ToolImage, WorkflowVersion: "finrun-agent-0.1.0", PromptVersion: "financial-claims-0.5.0", RulesVersion: "demo-0.1.0", ModelName: r.cfg.ModelName, RuntimeVersion: version + r.modelMode()}
}
func (r *Runtime) modelMode() string {
	if r.cfg.ModelMode == "mock" {
		return "mock"
	}
	return "live"
}
func controlAPIError(e error) error {
	if errors.Is(e, taskstore.ErrConflict) {
		return taskapi.ErrControlConflict
	}
	if errors.Is(e, taskstore.ErrBudget) {
		return taskapi.ErrBudget
	}
	if errors.Is(e, taskstore.ErrControl) {
		return taskapi.ErrControlConflict
	}
	if errors.Is(e, taskstore.ErrIncompatible) || errors.Is(e, taskstore.ErrUnsafeRecovery) {
		return taskapi.ErrRecoveryNotReady
	}
	return apiError(e)
}
func (s controlStore) Control(ctx context.Context, owner, id, action string) (taskapi.Run, error) {
	if action != "pause" && action != "resume" && action != "cancel" && action != "force_stop" {
		return taskapi.Run{}, taskapi.ErrNotFound
	}
	run, e := s.tasks.Get(ctx, owner, id)
	if e == nil && run.InputContract != "legacy" {
		return taskapi.Run{}, taskapi.ErrNotFound
	}
	if e != nil {
		return taskapi.Run{}, apiError(e)
	}
	return s.controlRun(ctx, owner, id, action, run)
}
func (s controlStore) controlRun(ctx context.Context, owner, id, action string, run taskstore.Run) (taskapi.Run, error) {
	var e error
	if !s.runtime.cfg.AgentEnabled {
		return taskapi.Run{}, taskapi.ErrControlConflict
	}
	switch action {
	case "pause":
		run, e = s.tasks.RequestPause(ctx, owner, id)
	case "cancel":
		run, e = s.tasks.RequestCancel(ctx, owner, id)
		if e == nil {
			// Never wait on the callback mutex: an in-flight source/tool owns it.
			s.runtime.mu.Lock()
			active := s.runtime.active
			if active != nil && active.a.RunID == id {
				active.cancel()
			}
			s.runtime.mu.Unlock()
		}
	case "force_stop":
		run, e = s.tasks.RequestForceStop(ctx, owner, id)
		if e == nil {
			s.runtime.mu.Lock()
			active := s.runtime.active
			if active != nil && active.a.RunID == id {
				active.cancel()
			}
			s.runtime.mu.Unlock()
		}
	case "resume":
		s.runtime.controlCheckMu.Lock()
		defer s.runtime.controlCheckMu.Unlock()
		run, e = s.tasks.Get(ctx, owner, id)
		if e != nil {
			return taskapi.Run{}, apiError(e)
		}
		if run.Status != "paused" && run.Status != "interrupted" && run.Status != "queued" && run.Status != "starting" && run.Status != "running" {
			return taskapi.Run{}, taskapi.ErrControlConflict
		}
		s.runtime.mu.Lock()
		ready := s.runtime.ready
		s.runtime.mu.Unlock()
		if !ready {
			return taskapi.Run{}, taskapi.ErrRecoveryNotReady
		}
		if run.Status == "paused" || run.Status == "interrupted" {
			if _, e = s.runtime.recoveryView(ctx, run); e != nil {
				return taskapi.Run{}, taskapi.ErrRecoveryNotReady
			}
		}
		run, _, e = s.tasks.Resume(ctx, owner, id, s.runtime.versionsForRun(run))
	}
	return apiRun(run), controlAPIError(e)
}

func (s controlStore) Checkpoint(ctx context.Context, owner, id string) (map[string]any, error) {
	run, e := s.tasks.Get(ctx, owner, id)
	if e == nil && run.InputContract != "legacy" {
		return nil, taskapi.ErrNotFound
	}
	if e != nil {
		return nil, apiError(e)
	}
	return s.checkpointRun(ctx, run)
}
func (s controlStore) checkpointRun(ctx context.Context, run taskstore.Run) (map[string]any, error) {
	if !s.runtime.cfg.AgentEnabled {
		return nil, taskapi.ErrControlConflict
	}
	s.runtime.controlCheckMu.Lock()
	defer s.runtime.controlCheckMu.Unlock()
	c, cancel := context.WithTimeout(ctx, 30*time.Second)
	defer cancel()
	view, e := s.runtime.inspectCheckpoint(c, run)
	if e != nil {
		return nil, taskapi.ErrRecoveryNotReady
	}
	view["can_resume"] = false
	view["reason"] = "state_not_resumable"
	if run.Status == "paused" || run.Status == "interrupted" {
		if s.runtime.validateRecoveryView(c, run, view) == nil {
			view["can_resume"] = true
			view["reason"] = "ready"
		} else {
			view["reason"] = "recovery_checks_failed"
		}
	}
	return view, nil
}
func (r *Runtime) recoveryView(ctx context.Context, run taskstore.Run) (map[string]any, error) {
	c, cancel := context.WithTimeout(ctx, 30*time.Second)
	defer cancel()
	if e := r.workersForRun(run).CheckRunQuiescent(c, run.ID); e != nil {
		return nil, e
	}
	view, e := r.inspectCheckpoint(c, run)
	if e != nil {
		return nil, e
	}
	return view, r.validateRecoveryView(c, run, view)
}
func (r *Runtime) validateRecoveryView(ctx context.Context, run taskstore.Run, view map[string]any) error {
	if e := r.workersForRun(run).CheckRunQuiescent(ctx, run.ID); e != nil {
		return e
	}
	if run.ActiveElapsedUS >= run.ActiveBudgetUS {
		return taskstore.ErrBudget
	}
	if run.VersionPins != (taskstore.VersionPins{}) && !reflect.DeepEqual(run.VersionPins, r.versionsForRun(run)) {
		return errors.New("RECOVERY_VERSION_MISMATCH")
	}
	if run.RecoveryBlockReason != "" {
		return errors.New("MODEL_RESULT_UNRECORDED")
	}
	if view["exists"] == false {
		if run.SnapshotRef != "" {
			return errors.New("CHECKPOINT_MISSING_WITH_FROZEN_INPUT")
		}
		return nil
	}
	if view["compatible"] != true || view["identity_matches"] != true {
		return errors.New("CHECKPOINT_INCOMPATIBLE")
	}
	if view["run_id"] != run.ID || view["workflow_version"] != r.versionsForRun(run).WorkflowVersion || view["prompt_version"] != r.versionsForRun(run).PromptVersion {
		return errors.New("CHECKPOINT_VERSION_MISMATCH")
	}
	ref, _ := view["snapshot_hash"].(string)
	if ref != "" && ref != run.SnapshotRef {
		return errors.New("CHECKPOINT_INPUT_MISMATCH")
	}
	// A checkpoint can precede the fetch result commit. The ledger remains the
	// authority: replay fetch reuses the frozen object, never refetches latest.
	return nil
}

func (r *Runtime) beginOperation(x *activeAttempt, a taskstore.Attempt, key, physical, kind, hash string) (taskstore.Operation, bool, error) {
	if r.cfg.AgentEnabled && x.stepID != "" {
		return r.tasks.BeginStepOperation(x.ctx, a.ID, a.Token, key, physical, kind, hash, x.stepID, x.stepToken)
	}
	return r.tasks.BeginOperation(x.ctx, a.ID, a.Token, key, physical, kind, hash)
}
