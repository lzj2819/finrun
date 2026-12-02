package runtimeapp

import (
	"os"
	"path/filepath"
	goruntime "runtime"
	"strings"
	"testing"
	"time"

	"finrun/internal/artifacts"
	"finrun/internal/snapshot"
	"finrun/internal/taskstore"
)

func monitorFixture(t *testing.T) string {
	t.Helper()
	_, file, _, _ := goruntime.Caller(0)
	return filepath.Join(filepath.Dir(file), "..", "..", "contracts", "fixtures", "monitor_sample_versions.json")
}
func monitorFixtureCase(t *testing.T, name string) map[string]any {
	t.Helper()
	raw, e := os.ReadFile(monitorFixture(t))
	if e != nil {
		t.Fatal(e)
	}
	obj, e := snapshot.DecodeObject(raw)
	if e != nil {
		t.Fatal(e)
	}
	return obj["cases"].(map[string]any)[name].(map[string]any)
}

func TestMonitorHashIgnoresIdentityWithoutMutatingInput(t *testing.T) {
	snap := monitorFixtureCase(t, "V1")["snapshot"].(map[string]any)
	raw, _ := snapshot.Canonical(snap)
	before := string(raw)
	first, e := monitorHash(snap)
	if e != nil {
		t.Fatal(e)
	}
	raw, _ = snapshot.Canonical(snap)
	if string(raw) != before {
		t.Fatal("hash mutated checked source input")
	}
	snap["snapshot_id"] = "another_snapshot"
	snap["company"].(map[string]any)["name"] = "另一个显示名"
	second, e := monitorHash(snap)
	if e != nil || first != second {
		t.Fatal("nonfinancial metadata made a new version")
	}
	fields := snap["previous"].(map[string]any)["fields"].(map[string]any)
	fields["revenue"].(map[string]any)["value_decimal"] = "999"
	changed, e := monitorHash(snap)
	if e != nil || changed == first {
		t.Fatal("comparison input restatement was not versioned")
	}
}

func TestMonitorScheduleUsesBeijingNineAndNoHistoricalCatchup(t *testing.T) {
	for _, test := range []struct{ now, want string }{{"2026-10-15T00:59:59Z", "2026-10-15T01:00:00Z"}, {"2026-10-15T01:00:00Z", "2026-10-16T01:00:00Z"}, {"2026-10-18T12:00:00Z", "2026-10-19T01:00:00Z"}} {
		now, _ := time.Parse(time.RFC3339, test.now)
		if nextMonitorSchedule(now).Format(time.RFC3339) != test.want {
			t.Fatal("daily schedule or missed-day behavior differs")
		}
	}
}

func TestPGMonitorFetchUsesFrozenBundleAcrossLaterFixtureChange(t *testing.T) {
	ctx, r, old := regressionRuntime(t)
	proof := taskstore.ExitProof{ContainerID: old.WorkerID, WorkerExited: true, WorkerRemoved: true, ExitedAt: time.Now().UTC(), ExitCode: 0}
	// regressionRuntime returns a detached copy from before ConfirmWorker.
	proof.ContainerID = "regression-worker-no-container"
	if _, e := r.tasks.RequestCancel(ctx, old.Run.OwnerID, old.RunID); e != nil {
		t.Fatal(e)
	}
	if e := r.tasks.FinishAttempt(ctx, old.ID, old.Token, proof, "cancelled"); e != nil {
		t.Fatal(e)
	}
	r.cfg.MonitorEnabled = true
	r.cfg.MonitorSampleFile = monitorFixture(t)
	r.cfg.WorkerImage = "sha256:" + strings.Repeat("a", 64)
	r.cfg.ToolImage = "sha256:" + strings.Repeat("b", 64)
	r.cfg.ModelName = "controlled"
	r.cfg.ModelMode = "mock"
	m, _, e := r.tasks.CreateMonitor(ctx, "regression-owner", taskstore.MonitorInput{CompanyCode: "000000", SourceMode: "sample", Config: monitorConfig()}, nil)
	if e != nil {
		t.Fatal(e)
	}
	check, _, e := r.tasks.BeginMonitorCheck(ctx, m.OwnerID, m.ID, "create")
	if e != nil {
		t.Fatal(e)
	}
	if e = r.processMonitorCheck(ctx, check); e != nil {
		t.Fatal(e)
	}
	versions, e := r.tasks.MonitorVersions(ctx, m.OwnerID, m.ID)
	if e != nil || len(versions) != 1 {
		t.Fatal("checked version missing", e)
	}
	queued, e := r.tasks.Get(ctx, m.OwnerID, versions[0].LatestRunID)
	if e != nil || queued.FrozenInputRef == "" || queued.FrozenInputSize <= 0 || queued.SnapshotRef != "" {
		t.Fatal("input was not frozen before admission", e)
	}
	input, e := r.files.Get(artifacts.Ref{SHA256: queued.FrozenInputRef, Size: queued.FrozenInputSize})
	if e != nil {
		t.Fatal(e)
	}
	bundle, e := snapshot.DecodeObject(input)
	if e != nil || bundle["announcement"].(map[string]any)["is_full_report"] != true {
		t.Fatal("frozen input lost typed announcement metadata", e)
	}
	r.cfg.MonitorSampleCaseFile = filepath.Join(t.TempDir(), "case.json")
	if e = os.WriteFile(r.cfg.MonitorSampleCaseFile, []byte(`{"case":"V2"}`), 0600); e != nil {
		t.Fatal(e)
	}
	a, e := r.tasks.Claim(ctx)
	if e != nil {
		t.Fatal(e)
	}
	if e = r.tasks.PrepareWorker(ctx, a.ID, a.Token, "finrun-worker-"+a.ID, r.cfg.WorkerImage); e != nil {
		t.Fatal(e)
	}
	if e = r.tasks.ConfirmWorker(ctx, a.ID, a.Token, "monitor-test-no-container"); e != nil {
		t.Fatal(e)
	}
	if e = r.tasks.StartAttempt(ctx, a.ID, a.Token, time.Now().UTC()); e != nil {
		t.Fatal(e)
	}
	x := &activeAttempt{a: a, ctx: ctx, cancel: func() {}}
	if _, e = r.fetch(x, a); e != nil {
		t.Fatal(e)
	}
	after, e := r.tasks.Get(ctx, m.OwnerID, a.RunID)
	if e != nil {
		t.Fatal(e)
	}
	ref, e := r.tasks.Artifact(ctx, m.OwnerID, a.RunID, after.SnapshotRef)
	if e != nil {
		t.Fatal(e)
	}
	body, e := r.files.Get(artifacts.Ref{SHA256: ref.SHA256, Size: ref.Size})
	if e != nil {
		t.Fatal(e)
	}
	frozen, e := snapshot.DecodeObject(body)
	if e != nil {
		t.Fatal(e)
	}
	want := monitorFixtureCase(t, "V1")["snapshot"].(map[string]any)
	hash, _ := monitorHash(frozen)
	expected, _ := monitorHash(want)
	if hash != expected || frozen["snapshot_id"] != a.RunID {
		t.Fatal("late source change replaced frozen values or run identity")
	}
	if n := func() int {
		var n int
		_ = r.pool.QueryRow(ctx, `SELECT count(*) FROM app.operations WHERE run_id=$1 AND kind='data'`, a.RunID).Scan(&n)
		return n
	}(); n != 0 {
		t.Fatal("frozen monitor run initiated another source operation")
	}
}

func TestMonitorSampleFixtureHasExplicitWaitingAndFailure(t *testing.T) {
	for _, name := range []string{"waiting", "revision", "failure"} {
		entry := monitorFixtureCase(t, name)
		if entry["snapshot"] != nil || entry["error_code"] == "" {
			t.Fatal("nonready sample contains fabricated financial input")
		}
	}
	m := map[string]any{"unexpected": true}
	if _, _, e := monitorSnapshot(m); e == nil {
		t.Fatal("untyped bundle accepted")
	}
}
