package runtimeapp

import (
	"errors"
	"finrun/internal/snapshot"
	"finrun/internal/taskstore"
	"testing"
	"time"
)

func TestPGCancelAfterEffectExitJournalsCleanupWithoutSuccess(t *testing.T) {
	ctx, r, a := regressionRuntime(t)
	op, created, e := r.tasks.BeginOperation(ctx, a.ID, a.Token, "already_exited", "physical-exited", "tool", snapshot.Digest([]byte("tool-input")))
	if e != nil || !created {
		t.Fatal(e)
	}
	ref, e := r.save(ctx, a, []byte(`{"exit_confirmed":true,"cleanup_complete":true}`), "tool_exit")
	if e != nil {
		t.Fatal(e)
	}
	if _, e = r.tasks.RequestCancel(ctx, a.Run.OwnerID, a.RunID); e != nil {
		t.Fatal(e)
	}
	if e = r.completeExitedOperation(ctx, a, op.ID, ref.SHA256); !errors.Is(e, taskstore.ErrCancelRequested) {
		t.Fatalf("late success should be rejected: %v", e)
	}
	pending, e := r.tasks.PendingOperations(ctx, a.ID)
	if e != nil || len(pending) != 0 {
		t.Fatalf("known exited effect was left pending: %v", e)
	}
	var status string
	if e = r.pool.QueryRow(ctx, `SELECT status FROM app.operations WHERE id=$1`, op.ID).Scan(&status); e != nil || status != "failed" {
		t.Fatalf("late result incorrectly accepted: %s %v", status, e)
	}
	if e = r.tasks.FinishAttempt(ctx, a.ID, a.Token, taskstore.ExitProof{ContainerID: "regression-worker-no-container", WorkerExited: true, WorkerRemoved: true, ExitedAt: time.Now().UTC(), ExitCode: 137}, "cancelled"); e != nil {
		t.Fatal(e)
	}
	run, e := r.tasks.Get(ctx, a.Run.OwnerID, a.RunID)
	if e != nil || run.Status != "cancelled" {
		t.Fatal("cancel did not settle")
	}
}
