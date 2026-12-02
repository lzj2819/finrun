package taskstore

import (
	"errors"
	"testing"
)

// Force stop escalates a pending soft pause/cancel. The request itself only
// marks intent; the guards here pin who may escalate and what the settle path
// does with the marking.
func TestPostgresForceStopRequiresPendingIntentOnActiveRun(t *testing.T) {
	ctx, s := dbStore(t)
	submitTest(t, ctx, s, "force-run")
	a := startPinnedTest(t, ctx, s)
	if err := s.RegisterArtifacts(ctx, a.ID, a.Token, []Artifact{{SHA256: digest("force-snapshot"), Size: 100, Kind: "sample_snapshot"}}); err != nil {
		t.Fatal(err)
	}
	if err := s.FreezeSnapshot(ctx, a.ID, a.Token, digest("force-snapshot")); err != nil {
		t.Fatal(err)
	}
	if _, err := s.RequestForceStop(ctx, "alice", a.RunID); !errors.Is(err, ErrConflict) {
		t.Fatal("force without a pending soft request accepted", err)
	}
	if _, err := s.RequestPause(ctx, "alice", a.RunID); err != nil {
		t.Fatal(err)
	}
	paused, err := s.Get(ctx, "alice", a.RunID)
	if err != nil || paused.ControlRequestedAt == nil {
		t.Fatal("control request time not recorded", err)
	}
	forced, err := s.RequestForceStop(ctx, "alice", a.RunID)
	if err != nil || forced.ForcedStopAt == nil {
		t.Fatal("force request failed", err, forced.ForcedStopAt)
	}
	again, err := s.RequestForceStop(ctx, "alice", a.RunID)
	if err != nil || again.ForcedStopAt == nil {
		t.Fatal("force request not idempotent", err)
	}
	var events int
	if err = s.pool.QueryRow(ctx, `SELECT count(*) FROM app.run_events WHERE run_id=$1 AND kind='force_stop_requested'`, a.RunID).Scan(&events); err != nil || events != 1 {
		t.Fatal("force event missing or duplicated", events, err)
	}
	// The forced marking survives the settle path: a cancel intent no longer
	// converts the exit into cancelled, the run fails with USER_FORCED_STOP.
	if _, err = s.RequestCancel(ctx, "alice", a.RunID); err != nil {
		t.Fatal(err)
	}
	proof := proofTest(a)
	proof.ExitCode = 137
	// finishControlled labels the escalation; the store must not downgrade it
	// to cancelled even though a cancel intent is pending.
	proof.ErrorCode = "USER_FORCED_STOP"
	if err = s.FinishAttempt(ctx, a.ID, a.Token, proof, "failed"); err != nil {
		t.Fatal(err)
	}
	run, err := s.Get(ctx, "alice", a.RunID)
	if err != nil || run.Status != "failed" {
		t.Fatal("forced run settled to a non-failed state", run.Status, err)
	}
	var code string
	if err = s.pool.QueryRow(ctx, `SELECT exit_proof->>'error_code' FROM app.attempts WHERE id=$1`, a.ID).Scan(&code); err != nil || code != "USER_FORCED_STOP" {
		t.Fatal("forced stop error code not recorded", code, err)
	}
	caps := run.Capabilities()
	if !caps.Retryable {
		t.Fatal("forced-failed run lost its frozen retry exit", caps.AllowedActions)
	}
}
