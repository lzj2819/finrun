package taskstore

import (
	"context"
	"testing"
)

func staleEvents(t *testing.T, ctx context.Context, s *Store, monitor string) int {
	t.Helper()
	var count int
	if err := s.pool.QueryRow(ctx, `SELECT count(*) FROM app.history_monitor_events WHERE monitor_id=$1 AND kind='monitor_stale'`, monitor).Scan(&count); err != nil {
		t.Fatal(err)
	}
	return count
}

func TestPostgresMonitorStaleReconciliationVisibilityOnly(t *testing.T) {
	ctx, s := dbStore(t)
	m := controlledHistoryMonitor(t, ctx, s)
	// One discovered ready version, never published.
	observeControlled(t, ctx, s, m, digest("stale-effective"), "2026-06-30", "same", map[string]string{"R-01": "triggered"})
	if err := s.ReconcileHistoryMonitorStaleness(ctx); err != nil {
		t.Fatal(err)
	}
	if count := staleEvents(t, ctx, s, m.ID); count != 0 {
		t.Fatal("flagged before two completed checks", count)
	}
	// Two more checks with the same signal dedup to the same version.
	observeControlled(t, ctx, s, m, digest("stale-effective"), "2026-06-30", "same", map[string]string{"R-01": "triggered"})
	observeControlled(t, ctx, s, m, digest("stale-effective"), "2026-06-30", "same", map[string]string{"R-01": "triggered"})
	if err := s.ReconcileHistoryMonitorStaleness(ctx); err != nil {
		t.Fatal(err)
	}
	if count := staleEvents(t, ctx, s, m.ID); count != 1 {
		t.Fatal("stale divergence not surfaced exactly once", count)
	}
	// Reconciliation is idempotent.
	if err := s.ReconcileHistoryMonitorStaleness(ctx); err != nil {
		t.Fatal(err)
	}
	if count := staleEvents(t, ctx, s, m.ID); count != 1 {
		t.Fatal("duplicate stale event", count)
	}
	// Publishing the pending version clears the divergence for the future.
	if _, err := s.pool.Exec(ctx, `UPDATE app.history_monitors SET latest_successful_version_id=latest_discovered_version_id WHERE id=$1`, m.ID); err != nil {
		t.Fatal(err)
	}
	if err := s.ReconcileHistoryMonitorStaleness(ctx); err != nil {
		t.Fatal(err)
	}
	if count := staleEvents(t, ctx, s, m.ID); count != 1 {
		t.Fatal("reconciled monitor flagged again", count)
	}
	// A paused monitor is a deliberate state: SQL filters on enabled, so
	// pausing stops any further flagging.
	if _, err := s.MutateHistoryMonitor(ctx, "alice", m.ID, "pause"); err != nil {
		t.Fatal(err)
	}
	if _, err := s.pool.Exec(ctx, `UPDATE app.history_monitors SET latest_discovered_version_id='' WHERE id=$1`, m.ID); err != nil {
		t.Fatal(err)
	}
	if err := s.ReconcileHistoryMonitorStaleness(ctx); err != nil {
		t.Fatal(err)
	}
	if count := staleEvents(t, ctx, s, m.ID); count != 1 {
		t.Fatal("paused monitor flagged as stale", count)
	}
}
