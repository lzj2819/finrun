package taskstore

import (
	"context"
	"errors"
	"testing"
	"time"
)

func ledgerSum(t *testing.T, ctx context.Context, s *Store, attemptID string) int64 {
	t.Helper()
	var total int64
	if err := s.pool.QueryRow(ctx, `SELECT COALESCE(SUM(microseconds),0) FROM app.attempt_usage WHERE attempt_id=$1`, attemptID).Scan(&total); err != nil {
		t.Fatal(err)
	}
	return total
}

func TestPostgresUsageLedgerMatchesCounterAndRejectsOverlap(t *testing.T) {
	ctx, s := dbStore(t)
	submitTest(t, ctx, s, "ledger-run")
	a := startPinnedTest(t, ctx, s)
	base := a.StartedAt.UTC()
	for i := 1; i <= 3; i++ {
		if err := s.Account(ctx, a.ID, a.Token, base.Add(time.Duration(i)*time.Second)); err != nil && !errors.Is(err, ErrBudget) {
			t.Fatal(err)
		}
	}
	run, err := s.Get(ctx, "alice", a.RunID)
	if err != nil {
		t.Fatal(err)
	}
	if run.ActiveElapsedUS <= 0 || ledgerSum(t, ctx, s, a.ID) != run.ActiveElapsedUS {
		t.Fatal("ledger diverged from counter", run.ActiveElapsedUS, ledgerSum(t, ctx, s, a.ID))
	}
	var rows int
	if err = s.pool.QueryRow(ctx, `SELECT count(*) FROM app.attempt_usage WHERE attempt_id=$1 AND reason='heartbeat'`, a.ID).Scan(&rows); err != nil || rows != 3 {
		t.Fatal("ledger rows/reasons wrong", rows, err)
	}
	if _, err = s.pool.Exec(ctx, `INSERT INTO app.attempt_usage(attempt_id,seq,from_ts,to_ts,microseconds,reason) VALUES($1,99,$2,$3,5000000,'tamper')`, a.ID, base, base.Add(5*time.Second)); err == nil {
		t.Fatal("overlapping interval accepted")
	}
	mismatches, err := s.ReconcileUsageLedgers(ctx)
	if err != nil {
		t.Fatal(err)
	}
	for _, m := range mismatches {
		if m.RunID == a.RunID {
			t.Fatal("healthy run reported as mismatch", m)
		}
	}
}

func TestPostgresUsageLedgerMismatchBlocksRun(t *testing.T) {
	ctx, s := dbStore(t)
	submitTest(t, ctx, s, "tampered-run")
	a := startPinnedTest(t, ctx, s)
	if err := s.Account(ctx, a.ID, a.Token, a.StartedAt.UTC().Add(time.Second)); err != nil && !errors.Is(err, ErrBudget) {
		t.Fatal(err)
	}
	// Simulate counter drift outside any transaction.
	if _, err := s.pool.Exec(ctx, `UPDATE app.runs SET active_elapsed_us=active_elapsed_us+1 WHERE id=$1`, a.RunID); err != nil {
		t.Fatal(err)
	}
	mismatches, err := s.ReconcileUsageLedgers(ctx)
	if err != nil {
		t.Fatal(err)
	}
	found := false
	for _, m := range mismatches {
		if m.RunID == a.RunID && m.Kind == "active_time" {
			found = true
		}
	}
	if !found {
		t.Fatal("drift not detected", mismatches)
	}
	run, err := s.Get(ctx, "alice", a.RunID)
	if err != nil || run.RecoveryBlockReason != "BUDGET_LEDGER_MISMATCH" {
		t.Fatal("drifted run not blocked", run.RecoveryBlockReason, err)
	}
	if err = s.RecoverAttempt(ctx, a.ID, proofTest(a)); err != nil {
		t.Fatal(err)
	}
	if _, _, err = s.Resume(ctx, "alice", a.RunID, run.VersionPins); !errors.Is(err, ErrUnsafeRecovery) {
		t.Fatal("drifted run resumable", err)
	}
	var events int
	if err = s.pool.QueryRow(ctx, `SELECT count(*) FROM app.run_events WHERE run_id=$1 AND kind='budget_ledger_mismatch'`, a.RunID).Scan(&events); err != nil || events != 1 {
		t.Fatal("mismatch event missing", events, err)
	}
	// Idempotent: a second pass neither re-blocks nor re-events.
	if _, err = s.ReconcileUsageLedgers(ctx); err != nil {
		t.Fatal(err)
	}
	if err = s.pool.QueryRow(ctx, `SELECT count(*) FROM app.run_events WHERE run_id=$1 AND kind='budget_ledger_mismatch'`, a.RunID).Scan(&events); err != nil || events != 1 {
		t.Fatal("duplicate mismatch event", events, err)
	}
}

func TestPostgresModelBudgetReconcilesAgainstOperations(t *testing.T) {
	ctx, s := dbStore(t)
	r := submitTest(t, ctx, s, "model-ledger")
	a := startPinnedTest(t, ctx, s)
	if _, _, err := s.BeginOperation(ctx, a.ID, a.Token, "explain", "model_"+a.ID, "model", digest("req"+a.ID)); err != nil {
		t.Fatal(err)
	}
	mismatches, err := s.ReconcileUsageLedgers(ctx)
	if err != nil {
		t.Fatal(err)
	}
	for _, m := range mismatches {
		if m.RunID == r.ID {
			t.Fatal("healthy model budget reported as mismatch", m)
		}
	}
	if _, err := s.pool.Exec(ctx, `UPDATE app.runs SET model_budget_used=5 WHERE id=$1`, r.ID); err != nil {
		t.Fatal(err)
	}
	mismatches, err = s.ReconcileUsageLedgers(ctx)
	if err != nil {
		t.Fatal(err)
	}
	found := false
	for _, m := range mismatches {
		if m.RunID == r.ID && m.Kind == "model_sends" && m.CounterOps == 5 && m.LedgerOps == 1 {
			found = true
		}
	}
	if !found {
		t.Fatal("model budget drift not detected", mismatches)
	}
}
