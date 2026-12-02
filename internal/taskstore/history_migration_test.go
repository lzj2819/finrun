package taskstore

import (
	"context"
	"errors"
	"fmt"
	"testing"
)

func migratingMonitor(t *testing.T, ctx context.Context, s *Store, enabled bool) (HistoryMonitorMigration, HistoryMonitor) {
	t.Helper()
	in := monitorInputTest()
	in.SourceMode = "online"
	in.CompanyCode = "600519"
	in.ExchangeHint = "SH"
	old, _, err := s.CreateMonitor(ctx, "alice", in, nil)
	if err != nil {
		t.Fatal(err)
	}
	if !enabled {
		if _, err = s.pool.Exec(ctx, `UPDATE app.monitors SET enabled=false WHERE id=$1`, old.ID); err != nil {
			t.Fatal(err)
		}
	}
	if err = s.QueueLegacyMonitorMigrations(ctx); err != nil {
		t.Fatal(err)
	}
	jobs, err := s.HistoryMonitorMigrations(ctx, "alice")
	if err != nil || len(jobs) != 1 {
		t.Fatal(jobs, err)
	}
	j := jobs[0]
	if err = s.BeginHistoryMigrationQuery(ctx, j); err != nil {
		t.Fatal(err)
	}
	// Replaying the same durable query request must not create another run.
	if err = s.BeginHistoryMigrationQuery(ctx, j); err != nil {
		t.Fatal(err)
	}
	jobs, _ = s.HistoryMonitorMigrations(ctx, "alice")
	j = jobs[0]
	a := startTest(t, ctx, s)
	freezeControlledHistory(t, ctx, s, a)
	if err = s.FinishAttempt(ctx, a.ID, a.Token, proofTest(a), "succeeded"); err != nil {
		t.Fatal(err)
	}
	m, err := s.InstallMigratedHistoryMonitor(ctx, j)
	if err != nil {
		t.Fatal(err)
	}
	again, err := s.InstallMigratedHistoryMonitor(ctx, j)
	if err != nil || again.ID != m.ID {
		t.Fatal("duplicate migration", err)
	}
	jobs, _ = s.HistoryMonitorMigrations(ctx, "alice")
	return jobs[0], m
}

func TestPostgresMigrationPreservesPausedStateRebuildsFreshBaselineAndIsIdempotent(t *testing.T) {
	ctx, s := dbStore(t)
	j, m := migratingMonitor(t, ctx, s, false)
	if m.Enabled || j.WasEnabled {
		t.Fatal("paused subscription enabled")
	}
	if _, _, err := s.BeginHistoryCheck(ctx, "bob", m.ID, "create"); !errors.Is(err, ErrNotFound) {
		t.Fatal("owner", err)
	}
	if _, _, err := s.BeginHistoryCheck(ctx, "alice", m.ID, "scheduled"); !errors.Is(err, ErrMonitorDisabled) {
		t.Fatal("periodic check on paused migration", err)
	}
	c, _, err := s.BeginHistoryCheck(ctx, "alice", m.ID, "create")
	if err != nil {
		t.Fatal(err)
	}
	jobs, _ := s.HistoryMonitorMigrations(ctx, "alice")
	j = jobs[0]
	if j.CheckID != c.ID {
		t.Fatal("check intent not atomically linked")
	}
	a := startTest(t, ctx, s)
	f := freezeControlledHistory(t, ctx, s, a)
	if err = s.FinishAttempt(ctx, a.ID, a.Token, proofTest(a), "succeeded"); err != nil {
		t.Fatal(err)
	}
	hash := digest("new-data")
	v, err := s.FinishHistoryCheck(ctx, c.ID, HistoryObservation{PeriodEnd: "2026-06-30", EffectiveHash: hash, FrozenRef: f.ReceiptRef, FrozenSize: f.ReceiptSize, State: "ready", Rules: historyProjection(t, hash, "2026-06-30", "new-scope", map[string]string{"R-01": "triggered"})})
	if err != nil {
		t.Fatal(err)
	}
	if err = s.AdvanceHistoryMigrationCheck(ctx, j, "mock"); err != nil {
		t.Fatal(err)
	}
	if allowed, e := s.HistoryMigrationModelAllowed(ctx, m.ID, "live"); e != nil || allowed {
		t.Fatal("migration exceeded approved model boundary", e)
	}
	var count int
	if err = s.pool.QueryRow(ctx, `SELECT count(*) FROM app.history_rule_baselines WHERE monitor_id=$1`, m.ID).Scan(&count); err != nil || count != 0 {
		t.Fatal("baseline copied before report", err)
	}
	publication, _ := publishControlled(t, ctx, s, m, v, true)
	fresh, err := s.GetHistoryMonitor(ctx, "alice", m.ID)
	if err != nil || fresh.Enabled || fresh.LatestSuccessful != v.ID {
		t.Fatal("paused bootstrap publication", fresh, err)
	}
	if state, run := baselineState(t, ctx, s, m.ID, "R-01", "new-scope"); state != "triggered" || run != publication.RunID {
		t.Fatal(state, run)
	}
	jobs, _ = s.HistoryMonitorMigrations(ctx, "alice")
	if jobs[0].Status != "completed" {
		t.Fatal(jobs)
	}
	if err = s.QueueLegacyMonitorMigrations(ctx); err != nil {
		t.Fatal(err)
	}
	jobs, _ = s.HistoryMonitorMigrations(ctx, "alice")
	if len(jobs) != 1 || jobs[0].Status != "completed" {
		t.Fatal("restart duplicated job")
	}
	if _, _, err = s.BeginHistoryCheck(ctx, "alice", m.ID, "create"); !errors.Is(err, ErrMonitorDisabled) {
		t.Fatal("bootstrap exception leaked", err)
	}
}

func TestPostgresMigrationExcludesSampleRemovedAndAllowsOnlyMigrationOverCapacity(t *testing.T) {
	ctx, s := dbStore(t)
	// Populate ten legitimate new subscriptions without creating a second data
	// acquisition path. The migration itself must use a verified frozen query.
	cfg, hash := HistoryMonitorConfig()
	for i := 0; i < 10; i++ {
		_, err := s.pool.Exec(ctx, `INSERT INTO app.history_monitors(id,deployment,owner_id,market,code,exchange,security_id,config,config_hash) VALUES($1,$2,'alice','US',$3,'NASDAQ',$4,$5::jsonb,$6)`, fmt.Sprintf("hm_capacity_%d", i)+s.deployment, s.deployment, fmt.Sprintf("X%d", i), fmt.Sprintf("US:X%d:NASDAQ:controlled", i), string(cfg), hash)
		if err != nil {
			t.Fatal(err)
		}
	}
	sample := monitorInputTest()
	sample.CompanyCode = "000000"
	if _, _, err := s.CreateMonitor(ctx, "alice", sample, nil); err != nil {
		t.Fatal(err)
	}
	removed := monitorInputTest()
	removed.SourceMode = "online"
	removed.CompanyCode = "600000"
	old, _, err := s.CreateMonitor(ctx, "alice", removed, nil)
	if err != nil {
		t.Fatal(err)
	}
	if _, err = s.pool.Exec(ctx, `UPDATE app.monitors SET enabled=false,removed_at=clock_timestamp() WHERE id=$1`, old.ID); err != nil {
		t.Fatal(err)
	}
	j, m := migratingMonitor(t, ctx, s, true)
	if !m.Enabled || !j.WasEnabled {
		t.Fatal("enabled state lost")
	}
	var count int
	if err = s.pool.QueryRow(ctx, `SELECT count(*) FROM app.history_monitors WHERE deployment=$1 AND owner_id='alice' AND removed_at IS NULL`, s.deployment).Scan(&count); err != nil || count != 11 {
		t.Fatal("migration capacity", count, err)
	}
	r, _, err := s.SubmitHistory(ctx, "alice", "extra-query", "history_view", HistoryRequest{Market: "US", Code: "EXTRA"})
	if err != nil {
		t.Fatal(err)
	}
	a := startTest(t, ctx, s)
	freezeControlledHistory(t, ctx, s, a)
	if err = s.FinishAttempt(ctx, a.ID, a.Token, proofTest(a), "succeeded"); err != nil {
		t.Fatal(err)
	}
	if _, _, err = s.CreateHistoryMonitor(ctx, "alice", "extra-sub", r.ID); !errors.Is(err, ErrMonitorLimit) {
		t.Fatal("ordinary new subscription bypassed cap", err)
	}
	jobs, _ := s.HistoryMonitorMigrations(ctx, "alice")
	if len(jobs) != 1 {
		t.Fatal("sample/removed migrated", jobs)
	}
}
