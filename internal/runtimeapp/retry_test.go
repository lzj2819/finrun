package runtimeapp

import (
	"finrun/internal/artifacts"
	"finrun/internal/snapshot"
	"finrun/internal/taskstore"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestPGS7RetryRebindsIdentityAndKeepsFinancialInput(t *testing.T) {
	ctx, r, a := regressionRuntime(t)
	r.cfg.SampleFile = filepath.Join(filepath.Dir(monitorFixture(t)), "tool_metrics_sample.json")
	r.cfg.SampleVariant = "cashflow"
	x := &activeAttempt{a: a, ctx: ctx, cancel: func() {}}
	if _, e := r.fetch(x, a); e != nil {
		t.Fatal(e)
	}
	old, e := r.tasks.Get(ctx, a.Run.OwnerID, a.RunID)
	if e != nil {
		t.Fatal(e)
	}
	ref, e := r.tasks.Artifact(ctx, a.Run.OwnerID, a.RunID, old.SnapshotRef)
	if e != nil {
		t.Fatal(e)
	}
	raw, e := r.files.Get(artifacts.Ref{SHA256: ref.SHA256, Size: ref.Size})
	if e != nil {
		t.Fatal(e)
	}
	before, e := snapshot.DecodeObject(raw)
	if e != nil {
		t.Fatal(e)
	}
	if e = r.tasks.FinishAttempt(ctx, a.ID, a.Token, taskstore.ExitProof{ContainerID: "regression-worker-no-container", WorkerExited: true, WorkerRemoved: true, ExitedAt: time.Now().UTC(), ExitCode: 1}, "failed"); e != nil {
		t.Fatal(e)
	}
	child, _, e := r.tasks.Retry(ctx, a.Run.OwnerID, a.RunID, "frozen-retry")
	if e != nil {
		t.Fatal(e)
	}
	b, e := r.tasks.Claim(ctx)
	if e != nil {
		t.Fatal(e)
	}
	image := "sha256:" + strings.Repeat("a", 64)
	if e = r.tasks.PrepareWorker(ctx, b.ID, b.Token, "finrun-"+b.ID, image); e != nil {
		t.Fatal(e)
	}
	if e = r.tasks.ConfirmWorker(ctx, b.ID, b.Token, "retry-no-container"); e != nil {
		t.Fatal(e)
	}
	if e = r.tasks.StartAttempt(ctx, b.ID, b.Token, time.Now().UTC()); e != nil {
		t.Fatal(e)
	}
	r.cfg.SampleVariant = "debt"
	r.cfg.DataURL = "http://unreachable.invalid"
	if _, e = r.fetch(&activeAttempt{a: b, ctx: ctx, cancel: func() {}}, b); e != nil {
		t.Fatal(e)
	}
	fresh, e := r.tasks.Get(ctx, a.Run.OwnerID, child.ID)
	if e != nil || fresh.SnapshotRef == old.SnapshotRef {
		t.Fatal("identity was not rebound", e)
	}
	rr, e := r.tasks.Artifact(ctx, a.Run.OwnerID, child.ID, fresh.SnapshotRef)
	if e != nil {
		t.Fatal(e)
	}
	data, e := r.files.Get(artifacts.Ref{SHA256: rr.SHA256, Size: rr.Size})
	if e != nil {
		t.Fatal(e)
	}
	after, e := snapshot.DecodeObject(data)
	if e != nil {
		t.Fatal(e)
	}
	h1, _ := monitorHash(before)
	h2, _ := monitorHash(after)
	if h1 != h2 || after["snapshot_id"] != child.ID {
		t.Fatal("retry fetched newer values or retained old identity")
	}
}
