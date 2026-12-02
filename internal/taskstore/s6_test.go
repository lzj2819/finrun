package taskstore

import (
	"context"
	"errors"
	"fmt"
	"sync"
	"sync/atomic"
	"testing"
)

func monitorInputTest() MonitorInput {
	return MonitorInput{CompanyCode: "600519", SourceMode: "sample", Config: MonitorConfig{WorkflowVersion: pinsTest().WorkflowVersion, RulesVersion: pinsTest().RulesVersion, AnalysisVersion: MonitorAnalysisVersion}}
}
func monitorTest(t *testing.T, ctx context.Context, s *Store) Monitor {
	t.Helper()
	m, fresh, err := s.CreateMonitor(ctx, "alice", monitorInputTest(), nil)
	if err != nil || !fresh {
		t.Fatalf("monitor create: %v", err)
	}
	return m
}
func observationTest(version string) MonitorObservation {
	return MonitorObservation{PeriodEnd: "2026-06-30", AnnouncementIdentity: "announcement:" + version, EffectiveHash: digest("effective:" + version), FrozenInputRef: digest("bundle:" + version), FrozenInputSize: 123, State: "ready"}
}
func checkTest(t *testing.T, ctx context.Context, s *Store, m Monitor, in MonitorObservation) MonitorVersion {
	t.Helper()
	c, fresh, err := s.BeginMonitorCheck(ctx, m.OwnerID, m.ID, "startup")
	if err != nil || !fresh {
		t.Fatalf("begin check: %v", err)
	}
	if err = s.SetCheckReceipt(ctx, c.ID, MonitorCheckReceipt{ExecutionExited: true, NotDispatched: true}); err != nil {
		t.Fatal(err)
	}
	v, err := s.FinishMonitorCheck(ctx, c.ID, MonitorCheckResult{Observation: &in})
	if err != nil {
		t.Fatalf("finish check: %v", err)
	}
	return v
}
func admitTest(t *testing.T, ctx context.Context, s *Store, m Monitor, v MonitorVersion) Run {
	t.Helper()
	r, fresh, err := s.AdmitMonitorVersion(ctx, m.OwnerID, m.ID, v.ID, MonitorRunInput{Pins: pinsTest(), Config: m.Config})
	if err != nil || !fresh {
		t.Fatalf("admission: %v", err)
	}
	return r
}
func ruleStatesTest() map[string]string {
	return map[string]string{"R-01": "triggered", "R-02": "not_triggered", "R-03": "unknown", "R-04": "not_triggered"}
}

const scopeTest = "H1|CNY|yuan|consolidated|year_to_date|demo-0.1.0"

func monitorReportTest(t *testing.T, ctx context.Context, s *Store, a Attempt, quality, scope string, states map[string]string) ReportInput {
	t.Helper()
	in := ReportInput{JSONRef: digest(a.RunID + "report"), MarkdownRef: digest(a.RunID + "markdown"), SnapshotRef: digest(a.RunID + "snapshot"), ModelRef: digest(a.RunID + "model"), Quality: quality, RuleStates: states, ComparisonScope: scope, ComparisonBaselineReportID: a.Run.ComparisonBaselineReportID}
	if err := s.RegisterArtifacts(ctx, a.ID, a.Token, []Artifact{{in.JSONRef, 20, "report_json"}, {in.MarkdownRef, 20, "report_markdown"}, {in.SnapshotRef, 20, "snapshot"}, {in.ModelRef, 20, "model_response"}}); err != nil {
		t.Fatal(err)
	}
	if err := s.FreezeSnapshot(ctx, a.ID, a.Token, in.SnapshotRef); err != nil {
		t.Fatal(err)
	}
	op, _, err := s.BeginOperation(ctx, a.ID, a.Token, "explain", "model:"+a.ID, "model", digest("request"))
	if err != nil {
		t.Fatal(err)
	}
	if err = s.CompleteOperation(ctx, a.ID, a.Token, op.ID, in.ModelRef); err != nil {
		t.Fatal(err)
	}
	if err = s.StageReport(ctx, a.ID, a.Token, in); err != nil {
		t.Fatal(err)
	}
	return in
}
func publishTest(t *testing.T, ctx context.Context, s *Store, a Attempt) {
	t.Helper()
	p := proofTest(a)
	if err := s.CompleteReportAttempt(ctx, a.ID, a.Token, p); err != nil {
		t.Fatal(err)
	}
	if err := s.CompleteReportAttempt(ctx, a.ID, a.Token, p); err != nil {
		t.Fatal("publication replay not idempotent", err)
	}
}

func TestMonitorProjectionValidation(t *testing.T) {
	in := observationTest("v1")
	if !validObservation(in, false) || !validRuleProjection(ruleStatesTest(), scopeTest) {
		t.Fatal("valid monitor input rejected")
	}
	in.PeriodEnd = "2026-02-30"
	if validObservation(in, false) {
		t.Fatal("invalid date accepted")
	}
	states := ruleStatesTest()
	states["R-03"] = "resolved"
	if validRuleProjection(states, scopeTest) {
		t.Fatal("untrusted state accepted")
	}
	c := monitorInputTest().Config
	if !c.valid() || c.Hash() == (MonitorConfig{WorkflowVersion: c.WorkflowVersion, RulesVersion: c.RulesVersion, AnalysisVersion: "different"}).Hash() {
		t.Fatal("analysis contract is not in slot identity")
	}
}

func TestPostgresS6MonitorQuotaOwnerAndRequestAliases(t *testing.T) {
	ctx, s := dbStore(t)
	in := monitorInputTest()
	in.RequestKey = "first"
	var created atomic.Int32
	var bad atomic.Int32
	var wg sync.WaitGroup
	for i := 0; i < 16; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			_, fresh, e := s.CreateMonitor(ctx, "alice", in, nil)
			if e != nil {
				bad.Add(1)
			}
			if fresh {
				created.Add(1)
			}
		}()
	}
	wg.Wait()
	if created.Load() != 1 || bad.Load() != 0 {
		t.Fatal("concurrent create was not unique")
	}
	m, _, err := s.CreateMonitor(ctx, "alice", in, nil)
	if err != nil {
		t.Fatal(err)
	}
	in.RequestKey = "alias"
	if _, fresh, e := s.CreateMonitor(ctx, "alice", in, nil); e != nil || fresh {
		t.Fatal("alias did not reuse monitor")
	}
	other := in
	other.CompanyCode = "000858"
	if _, _, e := s.CreateMonitor(ctx, "alice", other, nil); !errors.Is(e, ErrConflict) {
		t.Fatal("request key accepted different company")
	}
	if _, err = s.GetMonitor(ctx, "bob", m.ID); !errors.Is(err, ErrNotFound) {
		t.Fatal("cross-owner monitor exposed")
	}
	if _, err = s.MonitorEvents(ctx, "bob", m.ID, 0, 10); !errors.Is(err, ErrNotFound) {
		t.Fatal("cross-owner events exposed")
	}
	if _, err = s.SetMonitorEnabled(ctx, "alice", m.ID, false); err != nil {
		t.Fatal(err)
	}
	for i := 0; i < 9; i++ {
		next := monitorInputTest()
		next.CompanyCode = fmt.Sprintf("%06d", i)
		if _, _, err = s.CreateMonitor(ctx, "alice", next, nil); err != nil {
			t.Fatal(err)
		}
	}
	next := monitorInputTest()
	next.CompanyCode = "123456"
	if _, _, err = s.CreateMonitor(ctx, "alice", next, nil); !errors.Is(err, ErrMonitorLimit) {
		t.Fatal("paused subscription did not count toward quota")
	}
	if _, _, err = s.CreateMonitor(ctx, "bob", next, nil); err != nil {
		t.Fatal("owner quota leaked")
	}
	if _, err = s.RemoveMonitor(ctx, "alice", m.ID); err != nil {
		t.Fatal(err)
	}
	replayed, fresh, err := s.CreateMonitor(ctx, "alice", in, nil)
	if err != nil || fresh || replayed.RemovedAt == nil {
		t.Fatal("old alias recreated removed monitor")
	}
	if _, fresh, err = s.CreateMonitor(ctx, "alice", next, nil); err != nil || !fresh {
		t.Fatal("removed subscription consumed quota")
	}
	all, err := s.ListMonitors(ctx, "alice")
	if err != nil || len(all) != 11 {
		t.Fatal("removed history missing")
	}
}

func TestPostgresS6CheckJournalSingleFlightCooldownAndReplay(t *testing.T) {
	ctx, s := dbStore(t)
	m := monitorTest(t, ctx, s)
	var created atomic.Int32
	ids := make(chan string, 16)
	var wg sync.WaitGroup
	for i := 0; i < 16; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			c, fresh, e := s.BeginMonitorCheck(ctx, "alice", m.ID, "manual")
			if e != nil {
				ids <- "error"
				return
			}
			if fresh {
				created.Add(1)
			}
			ids <- c.ID
		}()
	}
	wg.Wait()
	close(ids)
	id := ""
	for got := range ids {
		if id == "" {
			id = got
		}
		if got != id || got == "error" {
			t.Fatal("single-flight check duplicated")
		}
	}
	if created.Load() != 1 {
		t.Fatal("single check transition missing")
	}
	in := observationTest("v1")
	result := MonitorCheckResult{Observation: &in}
	if _, err := s.FinishMonitorCheck(ctx, id, result); !errors.Is(err, ErrConflict) {
		t.Fatal("request deadline invented exit")
	}
	if err := s.BindCheckOperation(ctx, id, "data-operation", ""); err != nil {
		t.Fatal(err)
	}
	if err := s.BindCheckOperation(ctx, id, "data-operation", "instance-one"); err != nil {
		t.Fatal(err)
	}
	if err := s.BindCheckOperation(ctx, id, "different", "instance-one"); !errors.Is(err, ErrConflict) {
		t.Fatal("operation identity changed")
	}
	if err := s.BindCheckOperation(ctx, id, "data-operation", "instance-two"); !errors.Is(err, ErrConflict) {
		t.Fatal("service generation changed")
	}
	receipt := MonitorCheckReceipt{ResultRef: digest("terminal-view"), ResultSize: 321, ExecutionExited: true}
	if err := s.SetCheckReceipt(ctx, id, receipt); err != nil {
		t.Fatal(err)
	}
	restarted, _ := New(s.pool, s.deployment)
	open, err := restarted.ListOpenChecks(ctx)
	if err != nil || len(open) != 1 || open[0].ResultSize != 321 || open[0].DataServiceInstanceID != "instance-one" {
		t.Fatal("restart lost check journal")
	}
	if _, err = s.FinishMonitorCheck(ctx, id, result); !errors.Is(err, ErrConflict) {
		t.Fatal("unACKed source was released")
	}
	if err = s.SetCheckReceipt(ctx, id, MonitorCheckReceipt{ResultRef: digest("replacement"), ResultSize: 321}); !errors.Is(err, ErrConflict) {
		t.Fatal("terminal view was replaced")
	}
	if err = s.SetCheckReceipt(ctx, id, MonitorCheckReceipt{ACKed: true}); err != nil {
		t.Fatal(err)
	}
	v, err := s.FinishMonitorCheck(ctx, id, result)
	if err != nil {
		t.Fatal(err)
	}
	again, err := s.FinishMonitorCheck(ctx, id, result)
	if err != nil || again.ID != v.ID {
		t.Fatal("finish replay duplicated version")
	}
	changed := observationTest("other")
	if _, err = s.FinishMonitorCheck(ctx, id, MonitorCheckResult{Observation: &changed}); !errors.Is(err, ErrConflict) {
		t.Fatal("finished check accepted different outcome")
	}
	if _, _, err = s.BeginMonitorCheck(ctx, "alice", m.ID, "manual"); !errors.Is(err, ErrCheckCooldown) {
		t.Fatal("manual cooldown missing")
	}
	online := monitorInputTest()
	online.SourceMode = "online"
	second, _, err := s.CreateMonitor(ctx, "alice", online, nil)
	if err != nil {
		t.Fatal(err)
	}
	if _, _, err = s.BeginMonitorCheck(ctx, "alice", second.ID, "manual"); !errors.Is(err, ErrCheckCooldown) {
		t.Fatal("company cooldown bypassed by source mode")
	}
	events, err := s.MonitorEvents(ctx, "alice", m.ID, 0, 20)
	if err != nil || len(events) != 1 {
		t.Fatal("finish emitted duplicate discovery")
	}
	if _, _, err = s.BeginMonitorCheck(ctx, "bob", m.ID, "startup"); !errors.Is(err, ErrNotFound) {
		t.Fatal("foreign check started")
	}
}

func TestPostgresS6CanonicalVersionsWaitingAndWatermarks(t *testing.T) {
	ctx, s := dbStore(t)
	m := monitorTest(t, ctx, s)
	first := observationTest("v1")
	v1 := checkTest(t, ctx, s, m, first)
	same := first
	same.AnnouncementIdentity = "different-announcement"
	same.FrozenInputRef = digest("new-fetch-clock")
	same.FrozenInputSize = 456
	repeat := checkTest(t, ctx, s, m, same)
	if repeat.ID != v1.ID || repeat.PeriodSeq != 1 || repeat.FrozenInputRef != first.FrozenInputRef {
		t.Fatal("same effective input created a new data version")
	}
	v2 := checkTest(t, ctx, s, m, observationTest("v2"))
	if v2.PeriodSeq != 2 {
		t.Fatal("revision ordering not monotonic")
	}
	old := checkTest(t, ctx, s, m, first)
	if old.ID != v1.ID {
		t.Fatal("seen hash received new sequence")
	}
	current, err := s.GetMonitor(ctx, "alice", m.ID)
	if err != nil || current.LatestDiscoveredVersionID != v2.ID {
		t.Fatal("late old version regressed discovery watermark")
	}
	samePeriodWaiting := MonitorObservation{PeriodEnd: first.PeriodEnd, AnnouncementIdentity: "same-period-correction", State: "revision_unconfirmed"}
	waitingRevision := checkTest(t, ctx, s, m, samePeriodWaiting)
	current, _ = s.GetMonitor(ctx, "alice", m.ID)
	if current.LatestDiscoveredVersionID != v2.ID || current.LastCheckVersionID != waitingRevision.ID || current.LastCheckState != "revision_unconfirmed" || waitingRevision.PeriodSeq != 0 {
		t.Fatal("same-period waiting revision hid waiting state or regressed numeric watermark")
	}
	if _, _, err = s.AdmitMonitorVersion(ctx, "alice", m.ID, waitingRevision.ID, MonitorRunInput{Pins: pinsTest(), Config: m.Config}); !errors.Is(err, ErrConflict) {
		t.Fatal("unconfirmed correction was analyzed")
	}
	waiting := MonitorObservation{PeriodEnd: "2026-09-30", AnnouncementIdentity: "new-quarter", State: "waiting_data"}
	pending := checkTest(t, ctx, s, m, waiting)
	if pending.PeriodSeq != 0 || pending.EffectiveHash != "" {
		t.Fatal("waiting data allocated effective version")
	}
	if _, _, err = s.AdmitMonitorVersion(ctx, "alice", m.ID, pending.ID, MonitorRunInput{Pins: pinsTest(), Config: m.Config}); !errors.Is(err, ErrConflict) {
		t.Fatal("waiting data admitted")
	}
	ready := observationTest("q3")
	ready.PeriodEnd = waiting.PeriodEnd
	next := checkTest(t, ctx, s, m, ready)
	if next.PeriodSeq != 1 {
		t.Fatal("new quarter ordering wrong")
	}
	checkTest(t, ctx, s, m, first)
	current, _ = s.GetMonitor(ctx, "alice", m.ID)
	if current.LatestDiscoveredVersionID != next.ID {
		t.Fatal("older quarter regressed watermark")
	}
}

func TestPostgresS6AdmissionSlotAndFreshCheckRetry(t *testing.T) {
	ctx, s := dbStore(t)
	m := monitorTest(t, ctx, s)
	obs := observationTest("v1")
	v := checkTest(t, ctx, s, m, obs)
	var created atomic.Int32
	var bad atomic.Int32
	var wg sync.WaitGroup
	for i := 0; i < 16; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			_, fresh, e := s.AdmitMonitorVersion(ctx, "alice", m.ID, v.ID, MonitorRunInput{Pins: pinsTest(), Config: m.Config})
			if e != nil {
				bad.Add(1)
			}
			if fresh {
				created.Add(1)
			}
		}()
	}
	wg.Wait()
	if created.Load() != 1 || bad.Load() != 0 {
		t.Fatal("version admitted more than once")
	}
	r, fresh, err := s.AdmitMonitorVersion(ctx, "alice", m.ID, v.ID, MonitorRunInput{Pins: pinsTest(), Config: m.Config})
	if err != nil || fresh || r.Origin != "monitor" || r.FrozenInputRef != obs.FrozenInputRef || r.FrozenInputSize != obs.FrozenInputSize || r.SnapshotRef != "" || r.VersionPins != pinsTest() {
		t.Fatal("frozen monitor run input missing")
	}
	if _, err = s.RequestPause(ctx, "alice", r.ID); err != nil {
		t.Fatal(err)
	}
	checkTest(t, ctx, s, m, obs)
	if again, newRun, e := s.AdmitMonitorVersion(ctx, "alice", m.ID, v.ID, MonitorRunInput{Pins: pinsTest(), Config: m.Config}); e != nil || newRun || again.ID != r.ID {
		t.Fatal("paused slot was replaced")
	}
	if _, err = s.RequestCancel(ctx, "alice", r.ID); err != nil {
		t.Fatal(err)
	}
	if again, newRun, e := s.AdmitMonitorVersion(ctx, "alice", m.ID, v.ID, MonitorRunInput{Pins: pinsTest(), Config: m.Config}); e != nil || newRun || again.ID != r.ID {
		t.Fatal("same check caused cancelled-task retry")
	}
	checkTest(t, ctx, s, m, obs)
	retry, newRun, err := s.AdmitMonitorVersion(ctx, "alice", m.ID, v.ID, MonitorRunInput{Pins: pinsTest(), Config: m.Config})
	if err != nil || !newRun || retry.ID == r.ID {
		t.Fatal("later successful check did not permit retry")
	}
	versions, err := s.MonitorVersions(ctx, "alice", m.ID)
	if err != nil || len(versions) != 1 || versions[0].LatestRunID != retry.ID || versions[0].AnalysisStatus != "queued" {
		t.Fatal("version slot projection missing")
	}
}

func TestPostgresS6QueueFullRetainsPendingVersion(t *testing.T) {
	ctx, s := dbStore(t)
	m := monitorTest(t, ctx, s)
	v := checkTest(t, ctx, s, m, observationTest("v1"))
	var first Run
	for i := 0; i < QueueCapacity; i++ {
		r := submitTest(t, ctx, s, fmt.Sprintf("queued-%d", i))
		if i == 0 {
			first = r
		}
	}
	if _, _, err := s.AdmitMonitorVersion(ctx, "alice", m.ID, v.ID, MonitorRunInput{Pins: pinsTest(), Config: m.Config}); !errors.Is(err, ErrQueueFull) {
		t.Fatal("queue capacity bypassed")
	}
	versions, err := s.MonitorVersions(ctx, "alice", m.ID)
	if err != nil || versions[0].AnalysisStatus != "" || versions[0].LatestRunID != "" {
		t.Fatal("full queue falsely processed version")
	}
	if _, err = s.RequestCancel(ctx, "alice", first.ID); err != nil {
		t.Fatal(err)
	}
	admitTest(t, ctx, s, m, v)
}

func TestPostgresS6PublishBaselinePartialAndDeterministicChanges(t *testing.T) {
	ctx, s := dbStore(t)
	m := monitorTest(t, ctx, s)
	v1 := checkTest(t, ctx, s, m, observationTest("v1"))
	r1 := admitTest(t, ctx, s, m, v1)
	a := startPinnedTest(t, ctx, s)
	monitorReportTest(t, ctx, s, a, "complete", scopeTest, ruleStatesTest())
	publishTest(t, ctx, s, a)
	baseline, _ := s.GetMonitor(ctx, "alice", m.ID)
	if baseline.BaselineReportID != r1.ID {
		t.Fatal("first complete did not establish baseline")
	}
	events, _ := s.MonitorEvents(ctx, "alice", m.ID, 0, 100)
	for _, e := range events {
		if len(e.Kind) > 5 && e.Kind[:5] == "rule_" {
			t.Fatal("first baseline backfilled historical signals")
		}
	}
	v2 := checkTest(t, ctx, s, m, observationTest("v2"))
	r2 := admitTest(t, ctx, s, m, v2)
	a = startPinnedTest(t, ctx, s)
	monitorReportTest(t, ctx, s, a, "partial", scopeTest, ruleStatesTest())
	publishTest(t, ctx, s, a)
	after, _ := s.GetMonitor(ctx, "alice", m.ID)
	if after.BaselineReportID != r1.ID || after.LatestSuccessfulVersionID != v2.ID {
		t.Fatal("partial advanced complete baseline or lost success watermark")
	}
	checkTest(t, ctx, s, m, observationTest("v2"))
	if got, fresh, e := s.AdmitMonitorVersion(ctx, "alice", m.ID, v2.ID, MonitorRunInput{Pins: pinsTest(), Config: m.Config}); e != nil || fresh || got.ID != r2.ID {
		t.Fatal("partial auto reanalyzed identical input")
	}
	v3 := checkTest(t, ctx, s, m, observationTest("v3"))
	r3 := admitTest(t, ctx, s, m, v3)
	if r3.ComparisonBaselineReportID != r1.ID {
		t.Fatal("generation baseline was not frozen")
	}
	a = startPinnedTest(t, ctx, s)
	states := ruleStatesTest()
	states["R-01"] = "not_triggered"
	states["R-02"] = "triggered"
	states["R-03"] = "not_triggered"
	monitorReportTest(t, ctx, s, a, "complete", scopeTest, states)
	publishTest(t, ctx, s, a)
	events, _ = s.MonitorEvents(ctx, "alice", m.ID, 0, 100)
	found := map[string]string{}
	for _, e := range events {
		if e.RunID == r3.ID && e.RuleID != "" {
			found[e.RuleID] = e.Kind
			if e.BaselineReportID != r1.ID {
				t.Fatal("comparison used partial baseline")
			}
		}
	}
	if found["R-01"] != "rule_resolved" || found["R-02"] != "rule_added" || found["R-03"] != "rule_incomparable" {
		t.Fatalf("rule transitions incorrect: %#v", found)
	}
}

func TestPostgresS6LateVersionUsesFrozenBaselineAndDoesNotRegress(t *testing.T) {
	ctx, s := dbStore(t)
	m := monitorTest(t, ctx, s)
	v1 := checkTest(t, ctx, s, m, observationTest("v1"))
	r1 := admitTest(t, ctx, s, m, v1)
	a1 := startPinnedTest(t, ctx, s)
	monitorReportTest(t, ctx, s, a1, "complete", scopeTest, ruleStatesTest())
	publishTest(t, ctx, s, a1)
	v2 := checkTest(t, ctx, s, m, observationTest("v2"))
	r2 := admitTest(t, ctx, s, m, v2)
	a2 := startPinnedTest(t, ctx, s)
	candidate := monitorReportTest(t, ctx, s, a2, "complete", scopeTest, ruleStatesTest())
	pauseFinishTest(t, ctx, s, a2)
	v3 := checkTest(t, ctx, s, m, observationTest("v3"))
	r3 := admitTest(t, ctx, s, m, v3)
	a3 := startPinnedTest(t, ctx, s)
	monitorReportTest(t, ctx, s, a3, "complete", scopeTest, ruleStatesTest())
	publishTest(t, ctx, s, a3)
	if _, _, err := s.Resume(ctx, "alice", r2.ID, pinsTest()); err != nil {
		t.Fatal(err)
	}
	next := startPinnedTest(t, ctx, s)
	if next.Run.ComparisonBaselineReportID != r1.ID {
		t.Fatal("resume changed generation baseline")
	}
	if err := s.AdoptReportCandidate(ctx, next.ID, next.Token, candidate); err != nil {
		t.Fatal(err)
	}
	publishTest(t, ctx, s, next)
	current, _ := s.GetMonitor(ctx, "alice", m.ID)
	if current.BaselineReportID != r3.ID || current.LatestSuccessfulVersionID != v3.ID {
		t.Fatal("late version regressed successful baseline")
	}
	events, _ := s.MonitorEvents(ctx, "alice", m.ID, 0, 100)
	found := false
	for _, e := range events {
		if e.RunID == r2.ID {
			if e.Kind != "historical_completed" {
				t.Fatal("late version produced stale signal changes")
			}
			found = true
		}
	}
	if !found {
		t.Fatal("late historical completion absent")
	}
}

func TestPostgresS6PublicationRollbackAndRemovedMonitor(t *testing.T) {
	ctx, s := dbStore(t)
	m := monitorTest(t, ctx, s)
	v := checkTest(t, ctx, s, m, observationTest("v1"))
	r := admitTest(t, ctx, s, m, v)
	a := startPinnedTest(t, ctx, s)
	monitorReportTest(t, ctx, s, a, "complete", scopeTest, ruleStatesTest())
	proof := proofTest(a)
	if _, err := s.pool.Exec(ctx, `UPDATE app.monitor_analysis_slots SET active_run_id='wrong-run' WHERE monitor_id=$1`, m.ID); err != nil {
		t.Fatal(err)
	}
	if err := s.CompleteReportAttempt(ctx, a.ID, a.Token, proof); !errors.Is(err, ErrConflict) {
		t.Fatal("invalid monitor slot published")
	}
	current, _ := s.Get(ctx, "alice", r.ID)
	if current.Status != "running" || current.ReportRef != "" {
		t.Fatal("hook failure partially committed formal report")
	}
	if _, err := s.GetReport(ctx, "alice", r.ID); !errors.Is(err, ErrNotFound) {
		t.Fatal("rollback exposed formal report")
	}
	active, _ := s.Active(ctx)
	if active == nil || active.ID != a.ID {
		t.Fatal("hook rollback released active slot")
	}
	if _, err := s.pool.Exec(ctx, `UPDATE app.monitor_analysis_slots SET active_run_id=$2 WHERE monitor_id=$1`, m.ID, r.ID); err != nil {
		t.Fatal(err)
	}
	if _, err := s.RemoveMonitor(ctx, "alice", m.ID); err != nil {
		t.Fatal(err)
	}
	publishTest(t, ctx, s, a)
	removed, _ := s.GetMonitor(ctx, "alice", m.ID)
	if removed.BaselineReportID != "" {
		t.Fatal("removed monitor was advanced")
	}
	events, _ := s.MonitorEvents(ctx, "alice", m.ID, 0, 100)
	if len(events) != 1 {
		t.Fatal("removed monitor generated new completion/changes events")
	}
}

func TestPostgresS6SeedAndManualReportSeparation(t *testing.T) {
	ctx, s := dbStore(t)
	manual := submitTest(t, ctx, s, "seed-report")
	a := startPinnedTest(t, ctx, s)
	in := monitorReportTest(t, ctx, s, a, "complete", scopeTest, ruleStatesTest())
	publishTest(t, ctx, s, a)
	seed := MonitorSeed{ReportRunID: manual.ID, ReportRef: in.JSONRef, Version: observationTest("seed"), RuleStates: ruleStatesTest(), ComparisonScope: scopeTest}
	m, fresh, err := s.CreateMonitor(ctx, "alice", monitorInputTest(), &seed)
	if err != nil || !fresh || m.BaselineReportID != manual.ID {
		t.Fatalf("complete seed not installed: %v", err)
	}
	versions, err := s.MonitorVersions(ctx, "alice", m.ID)
	if err != nil || len(versions) != 1 || versions[0].AnalysisStatus != "succeeded" {
		t.Fatal("seed successful slot absent")
	}
	if got, newRun, e := s.AdmitMonitorVersion(ctx, "alice", m.ID, versions[0].ID, MonitorRunInput{Pins: pinsTest(), Config: m.Config}); e != nil || newRun || got.ID != manual.ID {
		t.Fatal("seed version redundantly analyzed")
	}
	events, _ := s.MonitorEvents(ctx, "alice", m.ID, 0, 100)
	if len(events) != 0 {
		t.Fatal("seed backfilled events")
	}
	online := monitorInputTest()
	online.SourceMode = "online"
	if _, _, err = s.CreateMonitor(ctx, "alice", online, &seed); !errors.Is(err, ErrConflict) {
		t.Fatal("sample seed polluted online monitor")
	}
	if _, _, err = s.CreateMonitor(ctx, "bob", monitorInputTest(), &seed); !errors.Is(err, ErrNotFound) {
		t.Fatal("other owner's report seeded monitor")
	}
	other := submitTest(t, ctx, s, "manual-rerun")
	a = startPinnedTest(t, ctx, s)
	monitorReportTest(t, ctx, s, a, "complete", scopeTest, ruleStatesTest())
	publishTest(t, ctx, s, a)
	after, _ := s.GetMonitor(ctx, "alice", m.ID)
	if after.BaselineReportID != manual.ID || after.BaselineReportID == other.ID {
		t.Fatal("manual re-research advanced monitor baseline")
	}
}

func TestPostgresS6BoundedHistoryRetainsActiveAndReferencedVersions(t *testing.T) {
	ctx, s := dbStore(t)
	m := monitorTest(t, ctx, s)
	if _, err := s.pool.Exec(ctx, `INSERT INTO app.monitors(id,deployment,owner_id,company_code,source_mode,enabled,removed_at,workflow_version,rules_version,analysis_version) SELECT $1||n::text,$2,'alice','000000','sample',false,clock_timestamp(),$3,$4,$5 FROM generate_series(1,110) n`, m.ID+"-removed-", s.deployment, m.Config.WorkflowVersion, m.Config.RulesVersion, m.Config.AnalysisVersion); err != nil {
		t.Fatal(err)
	}
	listed, err := s.ListMonitors(ctx, "alice")
	if err != nil || len(listed) != 100 || listed[0].ID != m.ID {
		t.Fatal("removed history displaced active subscription")
	}
	old := checkTest(t, ctx, s, m, observationTest("old-reference"))
	for i := 0; i < 105; i++ {
		id := fmt.Sprintf("%s-history-%d", m.ID, i)
		if _, err = s.pool.Exec(ctx, `INSERT INTO app.monitor_versions(id,monitor_id,period_end,announcement_identity,effective_hash,frozen_input_ref,frozen_input_size,state,period_seq) VALUES($1,$2,'2026-06-30',$1,$3,$4,10,'ready',$5)`, id, m.ID, digest(id), digest("input:"+id), i+2); err != nil {
			t.Fatal(err)
		}
	}
	if _, err = s.pool.Exec(ctx, `UPDATE app.monitors SET latest_discovered_version_id=$2,latest_successful_version_id=$2,last_check_version_id=$2,baseline_version_id=$2 WHERE id=$1`, m.ID, old.ID); err != nil {
		t.Fatal(err)
	}
	versions, err := s.MonitorVersions(ctx, "alice", m.ID)
	if err != nil {
		t.Fatal(err)
	}
	found := false
	for _, v := range versions {
		if v.ID == old.ID {
			found = true
		}
	}
	if !found || len(versions) != 101 {
		t.Fatal("bounded version history hid current baseline/watermarks")
	}
}

func TestPostgresS6ExplicitNonDispatchDoesNotPretendRemoteACK(t *testing.T) {
	ctx, s := dbStore(t)
	m := monitorTest(t, ctx, s)
	c, _, err := s.BeginMonitorCheck(ctx, "alice", m.ID, "startup")
	if err != nil {
		t.Fatal(err)
	}
	if err = s.BindCheckOperation(ctx, c.ID, "not-dispatched-operation", "same-instance"); err != nil {
		t.Fatal(err)
	}
	if err = s.SetCheckReceipt(ctx, c.ID, MonitorCheckReceipt{NotDispatched: true}); !errors.Is(err, ErrConflict) {
		t.Fatal("non-dispatch without confirmed end accepted")
	}
	if err = s.SetCheckReceipt(ctx, c.ID, MonitorCheckReceipt{ExecutionExited: true}); err != nil {
		t.Fatal(err)
	}
	failed := MonitorCheckResult{ErrorCode: "VALIDATION_REJECTED"}
	if _, err = s.FinishMonitorCheck(ctx, c.ID, failed); !errors.Is(err, ErrConflict) {
		t.Fatal("unknown bound operation closed without ACK or non-dispatch proof")
	}
	if err = s.SetCheckReceipt(ctx, c.ID, MonitorCheckReceipt{NotDispatched: true}); err != nil {
		t.Fatal(err)
	}
	if err = s.SetCheckReceipt(ctx, c.ID, MonitorCheckReceipt{ACKed: true}); !errors.Is(err, ErrConflict) {
		t.Fatal("non-dispatch relabeled as remote ACK")
	}
	if _, err = s.FinishMonitorCheck(ctx, c.ID, failed); err != nil {
		t.Fatal(err)
	}
	var acked, notDispatched bool
	if err = s.pool.QueryRow(ctx, `SELECT acked,not_dispatched FROM app.monitor_checks WHERE id=$1`, c.ID).Scan(&acked, &notDispatched); err != nil || acked || !notDispatched {
		t.Fatal("check journal fabricated remote ACK")
	}
	current, _ := s.GetMonitor(ctx, "alice", m.ID)
	if current.CurrentCheckID != "" || current.LastErrorCode != "VALIDATION_REJECTED" {
		t.Fatal("non-dispatch result was not closed transparently")
	}
}

func TestPostgresS6FailedRetryQueueFullKeepsFreshCheckTicket(t *testing.T) {
	ctx, s := dbStore(t)
	m := monitorTest(t, ctx, s)
	obs := observationTest("retry-after-full")
	v := checkTest(t, ctx, s, m, obs)
	old := admitTest(t, ctx, s, m, v)
	a := startPinnedTest(t, ctx, s)
	proof := proofTest(a)
	proof.ErrorCode = "CONTROLLED_ANALYSIS_FAILED"
	if err := s.FinishAttempt(ctx, a.ID, a.Token, proof, "failed"); err != nil {
		t.Fatal(err)
	}
	if got, fresh, err := s.AdmitMonitorVersion(ctx, "alice", m.ID, v.ID, MonitorRunInput{Pins: pinsTest(), Config: m.Config}); err != nil || fresh || got.ID != old.ID {
		t.Fatal("polling failed slot consumed another run before a new check")
	}
	checkTest(t, ctx, s, m, obs)
	var first Run
	for i := 0; i < QueueCapacity; i++ {
		r := submitTest(t, ctx, s, fmt.Sprintf("retry-queue-%d", i))
		if i == 0 {
			first = r
		}
	}
	if _, _, err := s.AdmitMonitorVersion(ctx, "alice", m.ID, v.ID, MonitorRunInput{Pins: pinsTest(), Config: m.Config}); !errors.Is(err, ErrQueueFull) {
		t.Fatal("retry bypassed full admission queue")
	}
	if _, err := s.RequestCancel(ctx, "alice", first.ID); err != nil {
		t.Fatal(err)
	}
	retry, fresh, err := s.AdmitMonitorVersion(ctx, "alice", m.ID, v.ID, MonitorRunInput{Pins: pinsTest(), Config: m.Config})
	if err != nil || !fresh || retry.ID == old.ID {
		t.Fatal("queue-full attempt consumed the only fresh check ticket")
	}
	for i := 0; i < 5; i++ {
		got, created, e := s.AdmitMonitorVersion(ctx, "alice", m.ID, v.ID, MonitorRunInput{Pins: pinsTest(), Config: m.Config})
		if e != nil || created || got.ID != retry.ID {
			t.Fatal("same fresh check created multiple retries")
		}
	}
	if _, err = s.RequestCancel(ctx, "alice", retry.ID); err != nil {
		t.Fatal(err)
	}
	if got, created, e := s.AdmitMonitorVersion(ctx, "alice", m.ID, v.ID, MonitorRunInput{Pins: pinsTest(), Config: m.Config}); e != nil || created || got.ID != retry.ID {
		t.Fatal("same check was reused after its retry was cancelled")
	}
}
