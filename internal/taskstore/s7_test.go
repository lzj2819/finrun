package taskstore

import (
	"errors"
	"sync"
	"testing"
	"time"
)

func TestPostgresS7RetryFrozenInputOwnerIdempotencyBudgetAndCapacity(t *testing.T) {
	ctx, s := dbStore(t)
	r := submitTest(t, ctx, s, "retry-parent")
	a := startPinnedTest(t, ctx, s)
	ref := Artifact{SHA256: digest("snapshot"), Size: 100, Kind: "sample_snapshot"}
	if e := s.RegisterArtifacts(ctx, a.ID, a.Token, []Artifact{ref}); e != nil {
		t.Fatal(e)
	}
	if e := s.FreezeSnapshot(ctx, a.ID, a.Token, ref.SHA256); e != nil {
		t.Fatal(e)
	}
	if _, _, e := s.Retry(ctx, "bob", r.ID, "retry-1"); !errors.Is(e, ErrNotFound) {
		t.Fatal("owner bypass", e)
	}
	if _, _, e := s.Retry(ctx, "alice", r.ID, "retry-1"); !errors.Is(e, ErrConflict) {
		t.Fatal("live parent accepted", e)
	}
	if e := s.FinishAttempt(ctx, a.ID, a.Token, proofTest(a), "failed"); e != nil {
		t.Fatal(e)
	}
	// Every concurrent same-key caller sees one child and a completely new budget.
	var wg sync.WaitGroup
	ids := make(chan string, 12)
	errs := make(chan error, 12)
	for i := 0; i < 12; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			v, _, e := s.Retry(ctx, "alice", r.ID, "retry-1")
			if e != nil {
				errs <- e
			} else {
				ids <- v.ID
			}
		}()
	}
	wg.Wait()
	close(ids)
	close(errs)
	for e := range errs {
		t.Fatal(e)
	}
	child := ""
	for id := range ids {
		if child != "" && child != id {
			t.Fatal("duplicate child")
		}
		child = id
	}
	v, e := s.Get(ctx, "alice", child)
	if e != nil || v.RetryOf != r.ID || v.FrozenInputRef != ref.SHA256 || v.SnapshotRef != "" || v.ModelBudgetUsed != 0 || v.ActiveElapsedUS != 0 || v.VersionPins != (VersionPins{}) || v.Origin != "manual" {
		t.Fatal("bad fresh retry", e)
	}
	if _, _, e = s.Retry(ctx, "alice", r.ID, "different-key"); !errors.Is(e, ErrConflict) {
		t.Fatal("parallel retry accepted", e)
	}
	if _, e = s.Artifact(ctx, "alice", child, ref.SHA256); e != nil {
		t.Fatal("provenance missing", e)
	}
	if _, _, e = s.Submit(ctx, "alice", "retry-1", "000000", "sample"); !errors.Is(e, ErrConflict) {
		t.Fatal("normal key collision accepted", e)
	}
	if _, e = s.RequestCancel(ctx, "alice", child); e != nil {
		t.Fatal(e)
	}
	for i := 0; i < QueueCapacity; i++ {
		submitTest(t, ctx, s, "full-"+time.Now().Format("150405.000000000"))
	}
	if _, _, e = s.Retry(ctx, "alice", r.ID, "full-retry"); !errors.Is(e, ErrQueueFull) {
		t.Fatal("capacity bypass", e)
	}
	if got, created, e := s.Retry(ctx, "alice", r.ID, "retry-1"); e != nil || created || got.ID != child {
		t.Fatal("full queue blocked replay", e)
	}
}
func TestPostgresS7RetryRejectsNoSnapshotAndUnknownExecution(t *testing.T) {
	ctx, s := dbStore(t)
	r := submitTest(t, ctx, s, "early-failure")
	a := startPinnedTest(t, ctx, s)
	if e := s.FinishAttempt(ctx, a.ID, a.Token, proofTest(a), "failed"); e != nil {
		t.Fatal(e)
	}
	if _, _, e := s.Retry(ctx, "alice", r.ID, "retry-early"); !errors.Is(e, ErrConflict) {
		t.Fatal("invented frozen version", e)
	}
}
