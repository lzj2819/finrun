package taskstore

import (
	"context"
	"testing"
)

// Signal fingerprinting: only business-relevant changes may mint versions.
// These require real PostgreSQL; they skip without FINRUN_TEST_DSN.
func observeControlledSignal(t *testing.T, ctx context.Context, s *Store, m HistoryMonitor, effective, signal, end, scope string, states map[string]string) HistoryMonitorVersion {
	t.Helper()
	c, created, err := s.BeginHistoryCheck(ctx, "alice", m.ID, "scheduled")
	if err != nil || !created {
		t.Fatal(err, created)
	}
	a := startTest(t, ctx, s)
	f := freezeControlledHistory(t, ctx, s, a)
	if err = s.FinishAttempt(ctx, a.ID, a.Token, proofTest(a), "succeeded"); err != nil {
		t.Fatal(err)
	}
	v, err := s.FinishHistoryCheck(ctx, c.ID, HistoryObservation{PeriodEnd: end, EffectiveHash: effective, SignalHash: signal, FrozenRef: f.ReceiptRef, FrozenSize: f.ReceiptSize, State: "ready", Rules: historyProjectionSignal(t, effective, signal, end, scope, states)})
	if err != nil {
		t.Fatal(err)
	}
	return v
}

func TestPostgresSignalDedupMintsVersionsOnlyForBusinessChanges(t *testing.T) {
	ctx, s := dbStore(t)
	m := controlledHistoryMonitor(t, ctx, s)
	v1 := observeControlledSignal(t, ctx, s, m, digest("data-1"), digest("signal-1"), "2026-06-30", "same", map[string]string{"R-01": "triggered"})
	var versions int
	if err := s.pool.QueryRow(ctx, `SELECT count(*) FROM app.history_monitor_versions WHERE monitor_id=$1`, m.ID).Scan(&versions); err != nil || versions != 1 {
		t.Fatal("first observation must create exactly one version", versions, err)
	}
	// Same signal, changed data fingerprint: reuse the version, record the
	// data-only revision, never mint a new one.
	v2 := observeControlledSignal(t, ctx, s, m, digest("data-2"), digest("signal-1"), "2026-06-30", "same", map[string]string{"R-01": "triggered"})
	if v2.ID != v1.ID {
		t.Fatal("data-only revision minted a new version")
	}
	if v2.SignalHash != digest("signal-1") || v2.EffectiveHash != digest("data-1") {
		t.Fatal("reused version changed fingerprints", v2.SignalHash, v2.EffectiveHash)
	}
	if err := s.pool.QueryRow(ctx, `SELECT count(*) FROM app.history_monitor_versions WHERE monitor_id=$1`, m.ID).Scan(&versions); err != nil || versions != 1 {
		t.Fatal("data-only revision changed version count", versions, err)
	}
	var revisions int
	if err := s.pool.QueryRow(ctx, `SELECT count(*) FROM app.history_monitor_events WHERE monitor_id=$1 AND kind='data_revision_no_signal'`, m.ID).Scan(&revisions); err != nil || revisions != 1 {
		t.Fatal("data-only revision not journalled", revisions, err)
	}
	pending, err := s.PendingHistoryVersions(ctx)
	if err != nil {
		t.Fatal(err)
	}
	if len(pending) != 1 || pending[0].VersionID != v1.ID {
		t.Fatal("data-only revision queued a new analysis", pending)
	}
	// A changed signal is a genuine revision: new version, new sequence.
	v3 := observeControlledSignal(t, ctx, s, m, digest("data-3"), digest("signal-2"), "2026-06-30", "same", map[string]string{"R-01": "not_triggered"})
	if v3.ID == v1.ID || v3.PeriodEnd != "2026-06-30" || v3.Sequence != v1.Sequence+1 {
		t.Fatal("business change did not mint a new version", v3.ID, v3.Sequence)
	}
	if err := s.pool.QueryRow(ctx, `SELECT count(*) FROM app.history_monitor_versions WHERE monitor_id=$1`, m.ID).Scan(&versions); err != nil || versions != 2 {
		t.Fatal("business change version count", versions, err)
	}
}

func TestPostgresLegacyVersionRowBackfillsSignalWithoutRemint(t *testing.T) {
	ctx, s := dbStore(t)
	m := controlledHistoryMonitor(t, ctx, s)
	// Pre-v11 observation without a signal.
	v1 := observeControlled(t, ctx, s, m, digest("legacy-effective"), "2026-06-30", "same", map[string]string{"R-01": "triggered"})
	var stored string
	if err := s.pool.QueryRow(ctx, `SELECT signal_hash FROM app.history_monitor_versions WHERE id=$1`, v1.ID).Scan(&stored); err != nil || stored != "" {
		t.Fatal("legacy row unexpectedly carries a signal", stored, err)
	}
	// Post-upgrade observation of the identical data: reuse and backfill.
	v2 := observeControlledSignal(t, ctx, s, m, digest("legacy-effective"), digest("legacy-signal"), "2026-06-30", "same", map[string]string{"R-01": "triggered"})
	if v2.ID != v1.ID {
		t.Fatal("legacy row re-minted on identical data")
	}
	if err := s.pool.QueryRow(ctx, `SELECT signal_hash FROM app.history_monitor_versions WHERE id=$1`, v1.ID).Scan(&stored); err != nil || stored != digest("legacy-signal") {
		t.Fatal("signal not backfilled", stored, err)
	}
	// Repeating the same signal keeps deduping on the signal.
	v3 := observeControlledSignal(t, ctx, s, m, digest("legacy-effective-2"), digest("legacy-signal"), "2026-06-30", "same", map[string]string{"R-01": "triggered"})
	if v3.ID != v1.ID {
		t.Fatal("backfilled signal failed to dedup")
	}
	var versions int
	if err := s.pool.QueryRow(ctx, `SELECT count(*) FROM app.history_monitor_versions WHERE monitor_id=$1`, m.ID).Scan(&versions); err != nil || versions != 1 {
		t.Fatal("backfill changed version count", versions, err)
	}
}
