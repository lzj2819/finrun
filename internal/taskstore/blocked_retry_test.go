package taskstore

import (
	"context"
	"errors"
	"testing"
)

// A run blocked on an unknown model result (interrupted + recovery block
// reason) previously had no exit: Resume refuses it and Retry only accepted
// failed parents. Frozen retry is now its only way out, and the original
// operation is never re-sent.
func blockOnUnknownModel(t *testing.T, ctx context.Context, s *Store, a Attempt, snapshot string) {
	t.Helper()
	if snapshot != "" {
		if err := s.RegisterArtifacts(ctx, a.ID, a.Token, []Artifact{{SHA256: snapshot, Size: 100, Kind: "sample_snapshot"}}); err != nil {
			t.Fatal(err)
		}
		if err := s.FreezeSnapshot(ctx, a.ID, a.Token, snapshot); err != nil {
			t.Fatal(err)
		}
	}
	op, _, err := s.BeginOperation(ctx, a.ID, a.Token, "explain", "model_"+a.ID, "model", digest("request"+a.ID))
	if err != nil {
		t.Fatal(err)
	}
	if err = s.ReconcileOperation(ctx, a.ID, op.ID, ""); err != nil {
		t.Fatal(err)
	}
	if err = s.RecoverAttempt(ctx, a.ID, proofTest(a)); err != nil {
		t.Fatal(err)
	}
	blocked, err := s.Get(ctx, "alice", a.RunID)
	if err != nil || blocked.Status != "interrupted" || blocked.RecoveryBlockReason != "MODEL_RESULT_UNRECORDED" {
		t.Fatal("run not blocked-interrupted", blocked.Status, blocked.RecoveryBlockReason, err)
	}
}

func TestPostgresBlockedInterruptedLegacyRunCanRetry(t *testing.T) {
	ctx, s := dbStore(t)
	r := submitTest(t, ctx, s, "blocked-legacy")
	a := startPinnedTest(t, ctx, s)
	blockOnUnknownModel(t, ctx, s, a, digest("blocked-snapshot"))
	if _, _, err := s.Resume(ctx, "alice", a.RunID, a.Run.VersionPins); !errors.Is(err, ErrUnsafeRecovery) {
		t.Fatal("blocked run resumed", err)
	}
	child, created, err := s.Retry(ctx, "alice", r.ID, "blocked-retry")
	if err != nil || !created {
		t.Fatal("blocked interrupted run cannot retry", err, created)
	}
	if child.FrozenInputRef != digest("blocked-snapshot") || child.Status != "queued" || child.ModelBudgetUsed != 0 {
		t.Fatal("retry did not inherit frozen input with a fresh budget", child.FrozenInputRef, child.Status, child.ModelBudgetUsed)
	}
	var acknowledged int
	if err = s.pool.QueryRow(ctx, `SELECT count(*) FROM app.run_events WHERE run_id=$1 AND kind='unknown_model_acknowledged'`, r.ID).Scan(&acknowledged); err != nil || acknowledged != 1 {
		t.Fatal("acknowledgement event missing", acknowledged, err)
	}
	parent, err := s.Get(ctx, "alice", r.ID)
	if err != nil || parent.Status != "interrupted" {
		t.Fatal("parent not preserved for audit", parent.Status, err)
	}
	if caps := parent.Capabilities(); !caps.Retryable {
		t.Fatal("blocked run capabilities miss retry", caps.AllowedActions)
	}
}

func TestPostgresBlockedInterruptedHistoryRunCanRetry(t *testing.T) {
	ctx, s := dbStore(t)
	r, _, err := s.SubmitHistory(ctx, "alice", "blocked-history", "history_research", HistoryRequest{Market: "CN", Code: "600519"})
	if err != nil {
		t.Fatal(err)
	}
	a := startTest(t, ctx, s)
	if a.RunID != r.ID || a.Run.PipelineKind != "history_research" {
		t.Fatal("claimed run is not the history research run", a.RunID, a.Run.PipelineKind)
	}
	blockOnUnknownModel(t, ctx, s, a, digest("blocked-history-snapshot"))
	child, created, err := s.RetryHistory(ctx, "alice", r.ID, "blocked-history-retry")
	if err != nil || !created {
		t.Fatal("blocked history run cannot retry", err, created)
	}
	if child.FrozenInputRef != digest("blocked-history-snapshot") || child.Status != "queued" {
		t.Fatal("history retry did not inherit frozen input", child.FrozenInputRef, child.Status)
	}
	var acknowledged int
	if err = s.pool.QueryRow(ctx, `SELECT count(*) FROM app.run_events WHERE run_id=$1 AND kind='unknown_model_acknowledged'`, r.ID).Scan(&acknowledged); err != nil || acknowledged != 1 {
		t.Fatal("acknowledgement event missing", acknowledged, err)
	}
	// Uninterrupted runs stay excluded: a plain interrupted run with no block
	// reason must not gain a retry entry.
	r2, _, err := s.SubmitHistory(ctx, "alice", "plain-interrupted", "history_research", HistoryRequest{Market: "CN", Code: "600519"})
	if err != nil {
		t.Fatal(err)
	}
	a2 := startTest(t, ctx, s)
	if err = s.RegisterArtifacts(ctx, a2.ID, a2.Token, []Artifact{{SHA256: digest("plain-snap"), Size: 100, Kind: "sample_snapshot"}}); err != nil {
		t.Fatal(err)
	}
	if err = s.FreezeSnapshot(ctx, a2.ID, a2.Token, digest("plain-snap")); err != nil {
		t.Fatal(err)
	}
	if err = s.RecoverAttempt(ctx, a2.ID, proofTest(a2)); err != nil {
		t.Fatal(err)
	}
	if _, _, err = s.RetryHistory(ctx, "alice", r2.ID, "plain-retry"); !errors.Is(err, ErrConflict) {
		t.Fatal("unblocked interrupted run accepted for retry", err)
	}
}
