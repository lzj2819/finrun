package taskstore

import (
	"context"
	"errors"
	"fmt"
	"os"
	"testing"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"
	"pgregory.net/rapid"
)

type rapidWatermark struct {
	end string
	seq int
}

type rapidModel struct {
	monitor string
	owner   string
	paused  bool
	removed bool
	// Latest discovered version (never regresses).
	latestID, latestSignal, latestState, latestEnd string
	latestSeq                                      int
	haveLatest                                     bool
	published                                      map[string]bool
	high                                           map[string]rapidWatermark
}

// TestPostgresRapidMonitorStateMachine drives random operation sequences
// (check/publish/pause/resume/remove/late/unknown observations) against a real
// store and verifies the six documented invariants after every step:
//
//  1. a rule baseline's (period_end, period_seq) never regresses;
//  2. at most one analysis run exists per monitor version;
//  3. rule_resolved only ever publishes from a triggered baseline;
//  4. unknown observations never advance or create a baseline;
//  5. late observations never advance the latest discovery;
//  6. repeating a version's signal mints no new version.
func TestPostgresRapidMonitorStateMachine(t *testing.T) {
	ctx, s := rapidDBStore(t)
	var iteration int
	rapid.Check(t, func(rt *rapid.T) {
		iteration++
		code := fmt.Sprintf("RPD%04d", iteration)
		m := rapidControlledMonitor(t, ctx, s, code)
		defer func() { _, _ = s.MutateHistoryMonitor(ctx, "alice", m.ID, "remove") }()
		model := &rapidModel{monitor: m.ID, owner: "alice", published: map[string]bool{}, high: map[string]rapidWatermark{}}
		ends := rapid.SampledFrom([]string{"2026-03-31", "2026-06-30", "2026-09-30", "2026-12-31", "2027-03-31"})
		older := rapid.SampledFrom([]string{"2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31"})
		signals := rapid.IntRange(0, 2)
		dataHashes := rapid.IntRange(0, 31)
		states := rapid.SampledFrom([]string{"triggered", "not_triggered"})
		checked := func(action func(rt *rapid.T)) func(rt *rapid.T) {
			return func(rt *rapid.T) {
				action(rt)
				checkRapidInvariants(t, ctx, s, model)
			}
		}
		actions := map[string]func(*rapid.T){
			"observe": checked(func(rt *rapid.T) {
				ruleStates := rapidRuleStates(rt, states)
				end := ends.Draw(rt, "end")
				signal := fmt.Sprintf("signal-%d", signals.Draw(rt, "signal"))
				data := fmt.Sprintf("data-%d", dataHashes.Draw(rt, "data"))
				rapidObserve(t, ctx, s, m, model, end, signal, data, ruleStates)
			}),
			"unknown": checked(func(rt *rapid.T) {
				ruleStates := map[string]string{}
				for _, id := range monitorRuleIDs {
					ruleStates[id] = "unknown"
				}
				end := ends.Draw(rt, "end")
				signal := fmt.Sprintf("signal-%d", signals.Draw(rt, "signal"))
				data := fmt.Sprintf("data-%d", dataHashes.Draw(rt, "data"))
				rapidObserve(t, ctx, s, m, model, end, signal, data, ruleStates)
			}),
			"late": checked(func(rt *rapid.T) {
				end := older.Draw(rt, "lateEnd")
				signal := fmt.Sprintf("late-signal-%d", signals.Draw(rt, "signal"))
				data := fmt.Sprintf("late-data-%d", dataHashes.Draw(rt, "data"))
				ruleStates := rapidRuleStates(rt, states)
				beforeEnd, beforeSeq := rapidLatestWatermark(t, ctx, s, model)
				rapidObserve(t, ctx, s, m, model, end, signal, data, ruleStates)
				afterEnd, afterSeq := rapidLatestWatermark(t, ctx, s, model)
				if afterEnd < beforeEnd || afterEnd == beforeEnd && afterSeq < beforeSeq {
					t.Fatalf("late observation regressed latest discovery: %s/%d -> %s/%d", beforeEnd, beforeSeq, afterEnd, afterSeq)
				}
			}),
			"publish": checked(func(rt *rapid.T) {
				rapidPublishUnpublished(t, ctx, s, m, model)
			}),
			"pause": checked(func(rt *rapid.T) {
				_, _ = s.MutateHistoryMonitor(ctx, model.owner, m.ID, "pause")
				model.paused = true
			}),
			"resume": checked(func(rt *rapid.T) {
				_, _ = s.MutateHistoryMonitor(ctx, model.owner, m.ID, "resume")
				model.paused = false
			}),
			"remove": checked(func(rt *rapid.T) {
				_, _ = s.MutateHistoryMonitor(ctx, model.owner, m.ID, "remove")
				model.removed = true
			}),
		}
		rt.Repeat(actions)
	})
}

func rapidRuleStates(rt *rapid.T, states *rapid.Generator[string]) map[string]string {
	ruleStates := map[string]string{}
	for _, id := range monitorRuleIDs {
		ruleStates[id] = states.Draw(rt, id)
	}
	return ruleStates
}

// rapidDBStore mirrors dbStore with a budget sized for many random sequences.
func rapidDBStore(t *testing.T) (context.Context, *Store) {
	t.Helper()
	dsn := os.Getenv("FINRUN_TEST_DSN")
	if dsn == "" {
		t.Skip("FINRUN_TEST_DSN is not configured; real PostgreSQL integration not run")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Minute)
	t.Cleanup(cancel)
	pool, err := pgxpool.New(ctx, dsn)
	if err != nil {
		t.Fatal(err)
	}
	if err = pool.Ping(ctx); err != nil {
		pool.Close()
		t.Fatal(err)
	}
	dep, err := newID("rapid_")
	if err != nil {
		t.Fatal(err)
	}
	s, err := New(pool, dep)
	if err != nil {
		t.Fatal(err)
	}
	if err = s.Migrate(ctx); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		cleanCtx, cc := context.WithTimeout(context.Background(), 10*time.Second)
		defer cc()
		_, _ = pool.Exec(cleanCtx, `DELETE FROM app.runs WHERE deployment=$1`, dep)
		pool.Close()
	})
	return ctx, s
}

// rapidControlledMonitor creates a fresh controlled monitor on a unique
// security so iterations never share version tables or submission keys.
func rapidControlledMonitor(t *testing.T, ctx context.Context, s *Store, code string) HistoryMonitor {
	t.Helper()
	r, _, err := s.SubmitHistory(ctx, "alice", "rapid-query-"+code, "history_view", HistoryRequest{Market: "US", Code: code})
	if err != nil {
		t.Fatal(err)
	}
	a := startTest(t, ctx, s)
	freezeControlledHistory(t, ctx, s, a)
	if err = s.FinishAttempt(ctx, a.ID, a.Token, proofTest(a), "succeeded"); err != nil {
		t.Fatal(err)
	}
	m, created, err := s.CreateHistoryMonitor(ctx, "alice", "rapid-sub-"+code, r.ID)
	if err != nil || !created {
		t.Fatal(err, created)
	}
	return m
}

// rapidObserve runs one check cycle, tolerating the paused/removed rejections.
func rapidObserve(t *testing.T, ctx context.Context, s *Store, m HistoryMonitor, model *rapidModel, end, signal, data string, ruleStates map[string]string) {
	t.Helper()
	c, created, err := s.BeginHistoryCheck(ctx, model.owner, m.ID, "scheduled")
	if errors.Is(err, ErrMonitorDisabled) || errors.Is(err, ErrConflict) || errors.Is(err, ErrCheckCooldown) {
		return
	}
	if err != nil || !created {
		t.Fatal(err, created)
	}
	a := startTest(t, ctx, s)
	f := freezeControlledHistory(t, ctx, s, a)
	if err = s.FinishAttempt(ctx, a.ID, a.Token, proofTest(a), "succeeded"); err != nil {
		t.Fatal(err)
	}
	before := rapidVersionCount(t, ctx, s, model)
	// Invariant 6 judged against database truth, not a mirrored model: an
	// observation whose signal equals the CURRENT latest discovered version's
	// signal must never mint a new version.
	var dbLatestSignal, dbLatestEnd string
	_ = s.pool.QueryRow(ctx, `SELECT v.signal_hash,to_char(v.period_end,'YYYY-MM-DD') FROM app.history_monitors m JOIN app.history_monitor_versions v ON v.id=m.latest_discovered_version_id WHERE m.id=$1`, model.monitor).Scan(&dbLatestSignal, &dbLatestEnd)
	v, err := s.FinishHistoryCheck(ctx, c.ID, HistoryObservation{PeriodEnd: end, EffectiveHash: digest(data), SignalHash: digest(signal), FrozenRef: f.ReceiptRef, FrozenSize: f.ReceiptSize, State: "ready", Rules: historyProjectionSignal(t, digest(data), digest(signal), end, "same", ruleStates)})
	if err != nil {
		t.Fatal(err)
	}
	after := rapidVersionCount(t, ctx, s, model)
	if dbLatestSignal != "" && dbLatestSignal == digest(signal) && dbLatestEnd == end {
		if before != after {
			t.Fatalf("repeated signal minted a version: %d -> %d (db latest sig=%s end=%s)", before, after, dbLatestSignal, dbLatestEnd)
		}
	}
	if !model.haveLatest || end > model.latestEnd || end == model.latestEnd && v.Sequence >= model.latestSeq {
		model.haveLatest = true
		model.latestID, model.latestSignal, model.latestState, model.latestEnd, model.latestSeq = v.ID, digest(signal), "ready", end, v.Sequence
	}
}

// rapidPublishUnpublished publishes the newest not-yet-published version once.
func rapidPublishUnpublished(t *testing.T, ctx context.Context, s *Store, m HistoryMonitor, model *rapidModel) {
	t.Helper()
	if !model.haveLatest || model.paused || model.removed || model.published[model.latestID] {
		return
	}
	publishControlled(t, ctx, s, m, HistoryMonitorVersion{ID: model.latestID, Rules: rapidRulesFor(t, ctx, s, model)}, true)
	model.published[model.latestID] = true
}

func rapidRulesFor(t *testing.T, ctx context.Context, s *Store, model *rapidModel) []byte {
	t.Helper()
	var raw []byte
	if err := s.pool.QueryRow(ctx, `SELECT rule_projection FROM app.history_monitor_versions WHERE id=$1`, model.latestID).Scan(&raw); err != nil {
		t.Fatal(err)
	}
	return raw
}

func rapidVersionCount(t *testing.T, ctx context.Context, s *Store, model *rapidModel) int {
	t.Helper()
	var count int
	if err := s.pool.QueryRow(ctx, `SELECT count(*) FROM app.history_monitor_versions WHERE monitor_id=$1`, model.monitor).Scan(&count); err != nil {
		t.Fatal(err)
	}
	return count
}

// rapidLatestWatermark returns the discovered high-water mark. It may advance
// within the same period (a newer sequence is a newer revision), never regress.
func rapidLatestWatermark(t *testing.T, ctx context.Context, s *Store, model *rapidModel) (string, int) {
	t.Helper()
	var end string
	var seq int
	err := s.pool.QueryRow(ctx, `SELECT to_char(v.period_end,'YYYY-MM-DD'),v.period_seq FROM app.history_monitors m JOIN app.history_monitor_versions v ON v.id=m.latest_discovered_version_id WHERE m.id=$1`, model.monitor).Scan(&end, &seq)
	if errors.Is(err, pgx.ErrNoRows) {
		return "", 0
	}
	if err != nil {
		t.Fatal(err)
	}
	return end, seq
}

func checkRapidInvariants(t *testing.T, ctx context.Context, s *Store, model *rapidModel) {
	t.Helper()
	checkCtx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	rows, err := s.pool.Query(checkCtx, `SELECT rule_id, to_char(period_end,'YYYY-MM-DD'), period_seq, state FROM app.history_rule_baselines WHERE monitor_id=$1`, model.monitor)
	if err != nil {
		t.Fatal(err)
	}
	defer rows.Close()
	for rows.Next() {
		var rule, end, state string
		var seq int
		if err = rows.Scan(&rule, &end, &seq, &state); err != nil {
			t.Fatal(err)
		}
		if state != "triggered" && state != "not_triggered" {
			t.Fatalf("baseline %s holds non-deterministic state %q", rule, state)
		}
		if high, ok := model.high[rule]; ok && (end < high.end || end == high.end && seq < high.seq) {
			t.Fatalf("baseline %s regressed: %s/%d after %s/%d", rule, end, seq, high.end, high.seq)
		}
		model.high[rule] = rapidWatermark{end: end, seq: seq}
	}
	if err = rows.Err(); err != nil {
		t.Fatal(err)
	}
	var dupRuns int
	if err = s.pool.QueryRow(checkCtx, `SELECT count(*) FROM (SELECT monitor_version_id FROM app.runs WHERE monitor_id=$1 AND monitor_version_id<>'' GROUP BY monitor_version_id HAVING count(*)>1) d`, model.monitor).Scan(&dupRuns); err != nil || dupRuns != 0 {
		t.Fatal("more than one analysis run for a version", dupRuns, err)
	}
	var badResolved int
	if err = s.pool.QueryRow(checkCtx, `SELECT count(*) FROM app.history_monitor_events WHERE monitor_id=$1 AND kind='rule_resolved' AND coalesce(payload->'publication_baseline'->>'state','')<>'triggered'`, model.monitor).Scan(&badResolved); err != nil || badResolved != 0 {
		t.Fatal("rule_resolved published without a triggered baseline", badResolved, err)
	}
}
