package taskstore

import (
	"context"
	"errors"
	"fmt"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

func pinsTest() VersionPins {
	return VersionPins{WorkerImage: "sha256:" + digest("worker"), ToolImage: "sha256:" + digest("tool"), WorkflowVersion: "finrun-agent-0.1.0", PromptVersion: "financial-claims-0.5.0", RulesVersion: "demo-0.1.0", ModelName: "deepseek-flash", RuntimeVersion: "finrun-runtime-0.1.0"}
}

func startPinnedTest(t *testing.T, ctx context.Context, s *Store) Attempt {
	t.Helper()
	a, err := s.Claim(ctx)
	if err != nil {
		t.Fatal(err)
	}
	if err = s.PinVersions(ctx, a.ID, a.Token, pinsTest()); err != nil {
		t.Fatal(err)
	}
	if err = s.PrepareWorker(ctx, a.ID, a.Token, "finrun-"+a.ID, pinsTest().WorkerImage); err != nil {
		t.Fatal(err)
	}
	if err = s.ConfirmWorker(ctx, a.ID, a.Token, "container-"+a.ID); err != nil {
		t.Fatal(err)
	}
	if err = s.StartAttempt(ctx, a.ID, a.Token, time.Now().Add(-time.Millisecond)); err != nil {
		t.Fatal(err)
	}
	current, err := s.Authorize(ctx, a.ID, a.Token)
	if err != nil {
		t.Fatal(err)
	}
	current.Token = a.Token
	return current
}

func pauseFinishTest(t *testing.T, ctx context.Context, s *Store, a Attempt) Run {
	t.Helper()
	if _, err := s.RequestPause(ctx, a.Run.OwnerID, a.RunID); err != nil {
		t.Fatal(err)
	}
	if err := s.FinishAttempt(ctx, a.ID, a.Token, proofTest(a), "paused"); err != nil {
		t.Fatal(err)
	}
	r, err := s.Get(ctx, a.Run.OwnerID, a.RunID)
	if err != nil || r.Status != "paused" {
		t.Fatal("pause completion missing")
	}
	return r
}

func TestPostgresS5QueuedControlsAndOwner(t *testing.T) {
	ctx, s := dbStore(t)
	r := submitTest(t, ctx, s, "queued-controls")
	if _, _, err := s.Resume(ctx, "alice", r.ID, pinsTest()); !errors.Is(err, ErrConflict) {
		t.Fatal("fresh queued task accepted resume")
	}
	if _, err := s.RequestPause(ctx, "bob", r.ID); !errors.Is(err, ErrNotFound) {
		t.Fatal("cross-owner pause accepted")
	}
	p, err := s.RequestPause(ctx, "alice", r.ID)
	if err != nil || p.Status != "paused" || p.ControlIntent != "pause" {
		t.Fatal("queued pause did not complete immediately")
	}
	if _, err = s.Claim(ctx); !errors.Is(err, ErrNoWork) {
		t.Fatal("paused task was dispatched")
	}
	if _, err = s.RequestPause(ctx, "alice", r.ID); err != nil {
		t.Fatal(err)
	}
	if _, _, err = s.Resume(ctx, "bob", r.ID, pinsTest()); !errors.Is(err, ErrNotFound) {
		t.Fatal("cross-owner resume accepted")
	}
	resumed, fresh, err := s.Resume(ctx, "alice", r.ID, pinsTest())
	if err != nil || !fresh || resumed.Status != "queued" || resumed.Epoch != 0 || resumed.VersionPins != pinsTest() {
		t.Fatal("never-started pause resume failed")
	}
	if _, err = s.RequestPause(ctx, "alice", r.ID); err != nil {
		t.Fatal(err)
	}
	cancelled, err := s.RequestCancel(ctx, "alice", r.ID)
	if err != nil || cancelled.Status != "cancelled" {
		t.Fatal("paused cancellation did not complete")
	}
	if _, err = s.RequestCancel(ctx, "alice", r.ID); err != nil {
		t.Fatal(err)
	}
	if _, _, err = s.Resume(ctx, "alice", r.ID, pinsTest()); !errors.Is(err, ErrConflict) {
		t.Fatal("cancelled task resumed")
	}
}

func TestPostgresS5PauseCurrentGateAndCancelCleanup(t *testing.T) {
	ctx, s := dbStore(t)
	submitTest(t, ctx, s, "active-controls")
	a := startPinnedTest(t, ctx, s)
	old, err := s.Permit(ctx, a.ID, a.Token, "metrics", digest("metrics"))
	if err != nil {
		t.Fatal(err)
	}
	current, err := s.Permit(ctx, a.ID, a.Token, "explain", digest("explain"))
	if err != nil {
		t.Fatal(err)
	}
	var wg sync.WaitGroup
	var failures atomic.Int32
	for i := 0; i < 16; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			if _, err := s.RequestPause(ctx, "alice", a.RunID); err != nil {
				failures.Add(1)
			}
		}()
	}
	wg.Wait()
	if failures.Load() != 0 {
		t.Fatal("repeated pause failed")
	}
	if _, err = s.Permit(ctx, a.ID, a.Token, "new", digest("new")); !errors.Is(err, ErrPauseRequested) {
		t.Fatal("pause issued new gate")
	}
	if _, err = s.ValidateStep(ctx, a.ID, a.Token, old.StepID, old.Token); !errors.Is(err, ErrPauseRequested) {
		t.Fatal("old step retained pause authority")
	}
	if _, _, err = s.BeginOperation(ctx, a.ID, a.Token, "no-gate", "no-gate", "tool", digest("x")); !errors.Is(err, ErrPauseRequested) {
		t.Fatal("unbound operation dispatched after pause")
	}
	op, fresh, err := s.BeginStepOperation(ctx, a.ID, a.Token, "explain", "physical-explain", "model", digest("explain"), current.StepID, current.Token)
	if err != nil || !fresh {
		t.Fatal("approved current step could not finish after pause")
	}
	ref := digest("bounded-result")
	if err = s.RegisterArtifacts(ctx, a.ID, a.Token, []Artifact{{ref, 4, "response"}}); err != nil {
		t.Fatal(err)
	}
	if err = s.CompleteOperation(ctx, a.ID, a.Token, op.ID, ref); err != nil {
		t.Fatal("pause blocked approved response persistence")
	}
	if _, err = s.RequestCancel(ctx, "alice", a.RunID); err != nil {
		t.Fatal(err)
	}
	if _, err = s.RequestPause(ctx, "alice", a.RunID); !errors.Is(err, ErrCancelRequested) {
		t.Fatal("pause downgraded cancellation")
	}
	if _, err = s.ValidateStep(ctx, a.ID, a.Token, current.StepID, current.Token); !errors.Is(err, ErrCancelRequested) {
		t.Fatal("cancel accepted step business callback")
	}
	if err = s.CompleteOperation(ctx, a.ID, a.Token, op.ID, ref); !errors.Is(err, ErrCancelRequested) {
		t.Fatal("cancel accepted late successful result")
	}
	if err = s.RegisterArtifacts(ctx, a.ID, a.Token, []Artifact{{digest("cleanup"), 2, "cleanup"}}); err != nil {
		t.Fatal("cancel blocked audit persistence")
	}
	if err = s.FinishAttempt(ctx, a.ID, a.Token, proofTest(a), "failed"); err != nil {
		t.Fatal(err)
	}
	got, err := s.Get(ctx, "alice", a.RunID)
	if err != nil || got.Status != "cancelled" {
		t.Fatal("stop intent did not determine cleanup outcome")
	}
	var count int
	if err = s.pool.QueryRow(ctx, `SELECT count(*) FROM app.run_events WHERE run_id=$1 AND kind='pause_requested'`, a.RunID).Scan(&count); err != nil || count != 1 {
		t.Fatal("pause events duplicated")
	}
}

func TestPostgresS5ResumeConcurrentFIFOAndReuse(t *testing.T) {
	ctx, s := dbStore(t)
	r := submitTest(t, ctx, s, "resume-fifo")
	a := startPinnedTest(t, ctx, s)
	ref := digest("cached-model")
	if err := s.RegisterArtifacts(ctx, a.ID, a.Token, []Artifact{{ref, 3, "model_response"}}); err != nil {
		t.Fatal(err)
	}
	op, _, err := s.BeginOperation(ctx, a.ID, a.Token, "model.explain", "model-old", "model", digest("request"))
	if err != nil {
		t.Fatal(err)
	}
	if err = s.CompleteOperation(ctx, a.ID, a.Token, op.ID, ref); err != nil {
		t.Fatal(err)
	}
	permit, err := s.Permit(ctx, a.ID, a.Token, "explain", digest("gate"))
	if err != nil {
		t.Fatal(err)
	}
	if _, err = s.pool.Exec(ctx, `UPDATE app.runs SET model_budget_used=6 WHERE id=$1`, r.ID); err != nil {
		t.Fatal(err)
	}
	paused := pauseFinishTest(t, ctx, s, a)
	other := submitTest(t, ctx, s, "older-queued")
	var wg sync.WaitGroup
	var fresh, failed atomic.Int32
	for i := 0; i < 24; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			_, created, e := s.Resume(ctx, "alice", r.ID, pinsTest())
			if e != nil {
				failed.Add(1)
			} else if created {
				fresh.Add(1)
			}
		}()
	}
	wg.Wait()
	if fresh.Load() != 1 || failed.Load() != 0 {
		t.Fatal("concurrent resume did not admit once")
	}
	queued, err := s.Get(ctx, "alice", r.ID)
	if err != nil || queued.Epoch != 1 || queued.ModelBudgetUsed != 6 || queued.ActiveElapsedUS != paused.ActiveElapsedUS {
		t.Fatal("resume changed epoch/budget before claim")
	}
	first := startPinnedTest(t, ctx, s)
	if first.RunID != other.ID {
		t.Fatal("resume jumped FIFO")
	}
	if err = s.RecoverAttempt(ctx, first.ID, proofTest(first)); err != nil {
		t.Fatal(err)
	}
	next := startPinnedTest(t, ctx, s)
	if next.RunID != r.ID || next.Epoch != 2 || next.Token == a.Token {
		t.Fatal("claim did not advance resumed identity")
	}
	if _, err = s.Authorize(ctx, a.ID, a.Token); !errors.Is(err, ErrUnauthorized) {
		t.Fatal("old attempt remained authorized")
	}
	newPermit, err := s.Permit(ctx, next.ID, next.Token, "explain", digest("gate"))
	if err != nil || newPermit.Token == permit.Token {
		t.Fatal("new attempt reused old gate credential")
	}
	if _, err = s.ValidateStep(ctx, next.ID, next.Token, "explain", permit.Token); !errors.Is(err, ErrUnauthorized) {
		t.Fatal("old gate credential accepted")
	}
	reused, created, err := s.BeginStepOperation(ctx, next.ID, next.Token, "model.explain", "model-new", "model", digest("request"), newPermit.StepID, newPermit.Token)
	if err != nil || created || reused.ResultRef != ref {
		t.Fatal("saved model response not reused at six calls")
	}
	if _, _, err = s.BeginOperation(ctx, next.ID, next.Token, "model.seventh", "seventh", "model", digest("new")); !errors.Is(err, ErrBudget) {
		t.Fatal("resume reset model budget")
	}
}

func TestPostgresS5ResumePinsBudgetAndQueue(t *testing.T) {
	ctx, s := dbStore(t)
	r := submitTest(t, ctx, s, "resume-guards")
	a := startPinnedTest(t, ctx, s)
	pauseFinishTest(t, ctx, s, a)
	for _, change := range []func(*VersionPins){func(p *VersionPins) { p.WorkerImage = "sha256:" + digest("different") }, func(p *VersionPins) { p.ModelName = "different-model" }, func(p *VersionPins) { p.RuntimeVersion = "finrun-runtime-0.2.0" }, func(p *VersionPins) { p.PromptVersion = "other" }} {
		pins := pinsTest()
		change(&pins)
		if _, _, err := s.Resume(ctx, "alice", r.ID, pins); !errors.Is(err, ErrIncompatible) {
			t.Fatal("incompatible versions resumed")
		}
	}
	for i := 0; i < 20; i++ {
		submitTest(t, ctx, s, fmt.Sprintf("full-%d", i))
	}
	if _, _, err := s.Resume(ctx, "alice", r.ID, pinsTest()); !errors.Is(err, ErrQueueFull) {
		t.Fatal("resume bypassed queue limit")
	}
	if _, err := s.pool.Exec(ctx, `UPDATE app.runs SET active_elapsed_us=active_budget_us WHERE id=$1`, r.ID); err != nil {
		t.Fatal(err)
	}
	if _, _, err := s.Resume(ctx, "alice", r.ID, pinsTest()); !errors.Is(err, ErrBudget) {
		t.Fatal("expired budget resumed")
	}
}

func TestPostgresS5UnknownModelBlocksRecoveryButReleasesSlot(t *testing.T) {
	ctx, s := dbStore(t)
	r := submitTest(t, ctx, s, "unknown-model")
	a := startPinnedTest(t, ctx, s)
	op, _, err := s.BeginOperation(ctx, a.ID, a.Token, "model.explain", "unknown-model", "model", digest("request"))
	if err != nil {
		t.Fatal(err)
	}
	if err = s.RecoverAttempt(ctx, a.ID, proofTest(a)); !errors.Is(err, ErrConflict) {
		t.Fatal("unknown execution released slot")
	}
	if _, _, err = s.Resume(ctx, "alice", r.ID, pinsTest()); !errors.Is(err, ErrConflict) {
		t.Fatal("active execution resumed")
	}
	if err = s.ReconcileOperation(ctx, a.ID, op.ID, ""); err != nil {
		t.Fatal(err)
	}
	if err = s.RecoverAttempt(ctx, a.ID, proofTest(a)); err != nil {
		t.Fatal(err)
	}
	if _, _, err = s.Resume(ctx, "alice", r.ID, pinsTest()); !errors.Is(err, ErrUnsafeRecovery) {
		t.Fatal("unrecorded model response silently resent")
	}
	got, err := s.Get(ctx, "alice", r.ID)
	if err != nil || got.RecoveryBlockReason != "MODEL_RESULT_UNRECORDED" || got.ModelBudgetUsed != 1 {
		t.Fatal("ambiguous send reason/budget not persisted")
	}
	active, err := s.Active(ctx)
	if err != nil || active != nil {
		t.Fatal("confirmed local model exit held global slot forever")
	}
	if _, err = s.RequestCancel(ctx, "alice", r.ID); err != nil {
		t.Fatal("quiescent interrupted task could not be cancelled")
	}
}

func TestPostgresS5FailedToolRetryKeepsPhysicalAudit(t *testing.T) {
	ctx, s := dbStore(t)
	r := submitTest(t, ctx, s, "retry-tool")
	a := startPinnedTest(t, ctx, s)
	op, _, err := s.BeginOperation(ctx, a.ID, a.Token, "tool.metrics", "old-physical", "tool", digest("fixed-input"))
	if err != nil {
		t.Fatal(err)
	}
	if err = s.FailOperation(ctx, a.ID, a.Token, op.ID, "", true); err != nil {
		t.Fatal(err)
	}
	if err = s.RecoverAttempt(ctx, a.ID, proofTest(a)); err != nil {
		t.Fatal(err)
	}
	if _, _, err = s.Resume(ctx, "alice", r.ID, pinsTest()); err != nil {
		t.Fatal(err)
	}
	next := startPinnedTest(t, ctx, s)
	retry, fresh, err := s.BeginOperation(ctx, next.ID, next.Token, "tool.metrics", "new-physical", "tool", digest("fixed-input"))
	if err != nil || !fresh || retry.ID != op.ID || retry.AttemptID != next.ID {
		t.Fatal("confirmed failed tool not retried in new attempt")
	}
	var oldAttempt, oldPhysical string
	if err = s.pool.QueryRow(ctx, `SELECT attempt_id,execution->>'physical_id' FROM app.operation_history WHERE run_id=$1 AND physical_id='old-physical'`, r.ID).Scan(&oldAttempt, &oldPhysical); err != nil || oldAttempt != a.ID || oldPhysical != "old-physical" {
		t.Fatal("old physical identity overwritten")
	}
	if _, _, err = s.BeginOperation(ctx, next.ID, next.Token, "different.key", "old-physical", "tool", digest("other")); !errors.Is(err, ErrConflict) {
		t.Fatal("archived physical identity reused")
	}
	if err = s.CompleteOperation(ctx, a.ID, a.Token, op.ID, digest("late")); !errors.Is(err, ErrUnauthorized) {
		t.Fatal("old attempt changed retried operation")
	}
	if _, err = s.RequestCancel(ctx, "alice", r.ID); err != nil {
		t.Fatal(err)
	}
	if err = s.FailOperation(ctx, next.ID, next.Token, retry.ID, "", true); err != nil {
		t.Fatal("cancel blocked controller operation cleanup")
	}
	if err = s.FinishAttempt(ctx, next.ID, next.Token, proofTest(next), "cancelled"); err != nil {
		t.Fatal(err)
	}
}

func TestPostgresS5CandidateAdoptionAndCancelPublishRace(t *testing.T) {
	ctx, s := dbStore(t)
	r := submitTest(t, ctx, s, "candidate-recovery")
	a := startPinnedTest(t, ctx, s)
	in := reportFixture(t, ctx, s, a)
	if err := s.StageReport(ctx, a.ID, a.Token, in); err != nil {
		t.Fatal(err)
	}
	if _, err := s.GetReportCandidate(ctx, "bob", r.ID); !errors.Is(err, ErrNotFound) {
		t.Fatal("candidate owner leak")
	}
	pauseFinishTest(t, ctx, s, a)
	if _, _, err := s.Resume(ctx, "alice", r.ID, pinsTest()); err != nil {
		t.Fatal(err)
	}
	next := startPinnedTest(t, ctx, s)
	candidate, err := s.GetReportCandidate(ctx, "alice", r.ID)
	if err != nil || !sameReportInput(candidate, in) {
		t.Fatal("candidate refs changed during recovery")
	}
	if err = s.AdoptReportCandidate(ctx, next.ID, next.Token, candidate); err != nil {
		t.Fatal(err)
	}
	proof := proofTest(next)
	var wg sync.WaitGroup
	var published, cancelled bool
	var pubErr, cancelErr error
	wg.Add(2)
	go func() {
		defer wg.Done()
		pubErr = s.CompleteReportAttempt(ctx, next.ID, next.Token, proof)
		published = pubErr == nil
	}()
	go func() {
		defer wg.Done()
		_, cancelErr = s.RequestCancel(ctx, "alice", r.ID)
		cancelled = cancelErr == nil
	}()
	wg.Wait()
	if published == cancelled {
		t.Fatalf("cancel/publication race did not select one result: pub=%v cancel=%v", pubErr, cancelErr)
	}
	if cancelled {
		if !errors.Is(pubErr, ErrCancelRequested) {
			t.Fatal("cancel did not fence publication")
		}
		if err = s.FinishAttempt(ctx, next.ID, next.Token, proof, "cancelled"); err != nil {
			t.Fatal(err)
		}
		if _, err = s.GetReport(ctx, "alice", r.ID); !errors.Is(err, ErrNotFound) {
			t.Fatal("cancelled task published")
		}
	} else {
		if !errors.Is(cancelErr, ErrConflict) {
			t.Fatal("published task accepted cancellation")
		}
		if _, err = s.GetReport(ctx, "alice", r.ID); err != nil {
			t.Fatal(err)
		}
	}
}

func TestPostgresS5LegacyPinsAndRecoverIntent(t *testing.T) {
	ctx, s := dbStore(t)
	r := submitTest(t, ctx, s, "legacy-executed")
	a := startTest(t, ctx, s)
	if _, err := s.RequestPause(ctx, "alice", r.ID); err != nil {
		t.Fatal(err)
	}
	if err := s.RecoverAttempt(ctx, a.ID, proofTest(a)); err != nil {
		t.Fatal(err)
	}
	got, err := s.Get(ctx, "alice", r.ID)
	if err != nil || got.Status != "paused" {
		t.Fatal("restart ignored saved pause intent")
	}
	if _, _, err = s.Resume(ctx, "alice", r.ID, pinsTest()); !errors.Is(err, ErrIncompatible) {
		t.Fatal("executed legacy unpinned run resumed")
	}
	if _, err = s.RequestCancel(ctx, "alice", r.ID); err != nil {
		t.Fatal(err)
	}
	second := submitTest(t, ctx, s, "recover-cancel")
	b := startPinnedTest(t, ctx, s)
	if _, err = s.RequestCancel(ctx, "alice", second.ID); err != nil {
		t.Fatal(err)
	}
	if err = s.RecoverAttempt(ctx, b.ID, proofTest(b)); err != nil {
		t.Fatal(err)
	}
	got, err = s.Get(ctx, "alice", second.ID)
	if err != nil || got.Status != "cancelled" {
		t.Fatal("restart ignored saved cancel intent")
	}
}

func TestPostgresS5PauseAfterProposePermitSavesOnlyCandidate(t *testing.T) {
	ctx, s := dbStore(t)
	r := submitTest(t, ctx, s, "pause-propose-window")
	a := startPinnedTest(t, ctx, s)
	in := reportFixture(t, ctx, s, a)
	if _, err := s.RequestPause(ctx, "alice", r.ID); err != nil {
		t.Fatal(err)
	}
	if err := s.StageReport(ctx, a.ID, a.Token, in); !errors.Is(err, ErrPauseRequested) {
		t.Fatal("pause allowed an unapproved proposal")
	}
	// The same control window with an already-approved propose step may persist
	// its immutable candidate, but no formal report can escape the pause fence.
	if err := s.FinishAttempt(ctx, a.ID, a.Token, proofTest(a), "paused"); err != nil {
		t.Fatal(err)
	}
	if _, _, err := s.Resume(ctx, "alice", r.ID, pinsTest()); err != nil {
		t.Fatal(err)
	}
	a = startPinnedTest(t, ctx, s)
	if _, err := s.Permit(ctx, a.ID, a.Token, "propose", digest("proposal-input")); err != nil {
		t.Fatal(err)
	}
	if _, err := s.RequestPause(ctx, "alice", r.ID); err != nil {
		t.Fatal(err)
	}
	if err := s.StageReport(ctx, a.ID, a.Token, in); err != nil {
		t.Fatal("pause interrupted the approved proposal's bounded persistence")
	}
	if _, err := s.GetReportCandidate(ctx, "alice", r.ID); err != nil {
		t.Fatal(err)
	}
	if err := s.CompleteReportAttempt(ctx, a.ID, a.Token, proofTest(a)); !errors.Is(err, ErrPauseRequested) {
		t.Fatal("pause allowed formal publication")
	}
	if _, err := s.GetReport(ctx, "alice", r.ID); !errors.Is(err, ErrNotFound) {
		t.Fatal("paused proposal appeared as formal report")
	}
	if _, err := s.RequestCancel(ctx, "alice", r.ID); err != nil {
		t.Fatal(err)
	}
	if err := s.StageReport(ctx, a.ID, a.Token, in); !errors.Is(err, ErrCancelRequested) {
		t.Fatal("cancel allowed even the approved proposal")
	}
	if err := s.FinishAttempt(ctx, a.ID, a.Token, proofTest(a), "cancelled"); err != nil {
		t.Fatal(err)
	}
}
