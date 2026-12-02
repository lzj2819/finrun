package runtimeapp

import (
	"context"

	"finrun/internal/artifacts"
	"finrun/internal/snapshot"
	"finrun/internal/taskapi"
	"finrun/internal/taskstore"
)

func (s controlStore) Retry(ctx context.Context, owner, id, key string) (taskapi.Run, bool, error) {
	old, e := s.tasks.Get(ctx, owner, id)
	if e == nil && old.InputContract != "legacy" {
		return taskapi.Run{}, false, taskapi.ErrNotFound
	}
	if e != nil {
		return taskapi.Run{}, false, apiError(e)
	}
	s.runtime.controlCheckMu.Lock()
	defer s.runtime.controlCheckMu.Unlock()
	s.runtime.mu.Lock()
	ready := s.runtime.ready
	s.runtime.mu.Unlock()
	if !ready || !s.runtime.cfg.AgentEnabled {
		return taskapi.Run{}, false, taskapi.ErrRecoveryNotReady
	}
	if e = s.runtime.workers.CheckRunQuiescent(ctx, id); e != nil {
		return taskapi.Run{}, false, taskapi.ErrRecoveryNotReady
	}
	// Replays remain valid after child completion; no old-state mutation occurs.
	if old.SnapshotRef == "" {
		return taskapi.Run{}, false, taskapi.ErrControlConflict
	}
	ref, e := s.tasks.Artifact(ctx, owner, id, old.SnapshotRef)
	if e != nil {
		return taskapi.Run{}, false, taskapi.ErrRecoveryNotReady
	}
	raw, e := s.files.Get(artifacts.Ref{SHA256: ref.SHA256, Size: ref.Size})
	if e != nil {
		return taskapi.Run{}, false, taskapi.ErrRecoveryNotReady
	}
	obj, e := snapshot.DecodeObject(raw)
	if e != nil || snapshot.Validate(obj, old.SourceMode == "online") != nil {
		return taskapi.Run{}, false, taskapi.ErrRecoveryNotReady
	}
	run, created, e := s.tasks.Retry(ctx, owner, id, key)
	return apiRun(run), !created, controlAPIError(e)
}

func (r *Runtime) fetchRetryInput(x *activeAttempt, a taskstore.Attempt) (any, error) {
	raw, e := r.files.Get(artifacts.Ref{SHA256: a.Run.FrozenInputRef, Size: a.Run.FrozenInputSize})
	if e != nil {
		return nil, e
	}
	obj, e := snapshot.DecodeObject(raw)
	if e != nil {
		return nil, e
	}
	if e = snapshot.Validate(obj, a.Run.SourceMode == "online"); e != nil {
		return nil, e
	}
	c, _ := obj["company"].(map[string]any)
	if obj["snapshot_id"] != a.Run.RetryOf || c["code"] != a.Run.CompanyCode {
		return nil, taskstore.ErrConflict
	}
	obj["snapshot_id"] = a.RunID
	body, e := snapshot.Canonical(obj)
	if e != nil {
		return nil, e
	}
	ref, e := r.save(x.ctx, a, body, "retry_snapshot")
	if e != nil {
		return nil, e
	}
	e = r.tasks.FreezeSnapshot(x.ctx, a.ID, a.Token, ref.SHA256)
	return map[string]string{"snapshot_id": a.RunID, "snapshot_hash": ref.SHA256}, e
}
