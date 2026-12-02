package runtimeapp

import (
	"context"
	"encoding/json"
	"strings"
	"testing"
	"time"

	"finrun/internal/taskstore"
	"finrun/internal/worker"
)

func research27Attempt(t *testing.T) (context.Context, *Runtime, taskstore.Attempt) {
	t.Helper()
	ctx, r, old := regressionRuntime(t)
	if err := r.tasks.FinishAttempt(ctx, old.ID, old.Token, taskstore.ExitProof{ContainerID: "regression-worker-no-container", WorkerExited: true, WorkerRemoved: true, ExitedAt: time.Now().UTC(), ExitCode: 1}, "failed"); err != nil {
		t.Fatal(err)
	}
	if _, _, err := r.tasks.SubmitHistory(ctx, old.Run.OwnerID, "research27-binding", "history_research", taskstore.HistoryRequest{Market: "CN", Code: "600519"}); err != nil {
		t.Fatal(err)
	}
	a, err := r.tasks.Claim(ctx)
	if err != nil {
		t.Fatal(err)
	}
	r.cfg.ResearchV27Enabled = true
	r.cfg.HistoryWorkerImage = "sha256:" + strings.Repeat("a", 64)
	r.cfg.ModelMode = "mock"
	r.cfg.ModelName = "deepseek-flash"
	r.historyFiles, err = r.files.History()
	if err != nil {
		t.Fatal(err)
	}
	if err = r.tasks.PinVersions(ctx, a.ID, a.Token, r.versionsForRun(a.Run)); err != nil {
		t.Fatal(err)
	}
	if err = r.tasks.PrepareWorker(ctx, a.ID, a.Token, worker.Name(intent(a)), r.cfg.HistoryWorkerImage); err != nil {
		t.Fatal(err)
	}
	if err = r.tasks.ConfirmWorker(ctx, a.ID, a.Token, "research27-controlled-no-container"); err != nil {
		t.Fatal(err)
	}
	if err = r.tasks.StartAttempt(ctx, a.ID, a.Token, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	token := a.Token
	a, err = r.tasks.Authorize(ctx, a.ID, token)
	if err != nil {
		t.Fatal(err)
	}
	a.Token = token
	r.active.a = a
	return ctx, r, a
}

func TestPGResearch27DispatchBindingIsDurableImmutableAndAuthorized(t *testing.T) {
	ctx, r, a := research27Attempt(t)
	ref, err := r.save(ctx, a, []byte(`{"frozen":"dispatch"}`), "research_review_dispatch_context")
	if err != nil {
		t.Fatal(err)
	}
	other, err := r.save(ctx, a, []byte(`{"frozen":"other"}`), "research_review_dispatch_context")
	if err != nil {
		t.Fatal(err)
	}
	hash := strings.Repeat("b", 64)
	for i := 0; i < 2; i++ {
		if err = r.tasks.BindResearchModelContext(ctx, a.ID, a.Token, "r_reviewer_1", hash, ref.SHA256); err != nil {
			t.Fatal(err)
		}
	}
	for _, test := range []struct{ token, key, hash, ref string }{
		{a.Token, "r_reviewer_1", strings.Repeat("c", 64), ref.SHA256},
		{a.Token, "r_reviewer_1", hash, other.SHA256},
		{"untrusted", "r_reviewer_1", hash, ref.SHA256},
		{a.Token, "r_planner_1", hash, ref.SHA256},
		{a.Token, "r_reviewer_2", hash, strings.Repeat("d", 64)},
	} {
		if err = r.tasks.BindResearchModelContext(ctx, a.ID, test.token, test.key, test.hash, test.ref); err == nil {
			t.Fatal("accepted binding mutation/foreign artifact")
		}
	}
	var count int
	var stored string
	if err = r.pool.QueryRow(ctx, `SELECT count(*),min(context_ref) FROM app.research_model_contexts WHERE run_id=$1`, a.RunID).Scan(&count, &stored); err != nil || count != 1 || stored != ref.SHA256 {
		t.Fatal("persistent binding changed", err)
	}
	current, err := r.tasks.Get(ctx, a.Run.OwnerID, a.RunID)
	if err != nil || current.ModelBudgetUsed != 0 {
		t.Fatal("binding spent a send", err)
	}
}

func TestPGResearch27ReviewSourceRequiresExactCompletedOperationAndParents(t *testing.T) {
	ctx, r, a := research27Attempt(t)
	refs := map[string]any{"planner": strings.Repeat("b", 64), "analyst": strings.Repeat("c", 64)}
	tools := map[string]any{}
	value := map[string]any{"schema_version": "research-review-source.2.7", "node_refs": refs, "tool_refs": tools}
	raw, _ := json.Marshal(value)
	ref, err := r.save(ctx, a, raw, "research_review_dispatch_context")
	if err != nil {
		t.Fatal(err)
	}
	hash := strings.Repeat("e", 64)
	if err = r.tasks.BindResearchModelContext(ctx, a.ID, a.Token, "r_reviewer_1", hash, ref.SHA256); err != nil {
		t.Fatal(err)
	}
	op, created, err := r.tasks.BeginOperation(ctx, a.ID, a.Token, "r_reviewer_1", "m_"+a.ID+"_review", "model", hash)
	if err != nil || !created {
		t.Fatal(err)
	}
	modelRef, err := r.save(ctx, a, []byte(`{"message":{"content":"{}"}}`), "model_response")
	if err != nil {
		t.Fatal(err)
	}
	x := r.active
	if _, err = r.research27ReviewSource(x, a, "r_reviewer_1", modelRef.SHA256, refs, tools); err == nil {
		t.Fatal("pending operation accepted")
	}
	if err = r.completeExitedOperation(ctx, a, op.ID, modelRef.SHA256); err != nil {
		t.Fatal(err)
	}
	source, err := r.research27ReviewSource(x, a, "r_reviewer_1", modelRef.SHA256, refs, tools)
	if err != nil || source["operation_id"] != op.ID || source["attempt_id"] != a.ID || source["input_hash"] != hash || source["context_ref"] != ref.SHA256 {
		t.Fatal("completed provenance missing", err)
	}
	foreign := map[string]any{"planner": refs["planner"], "analyst": strings.Repeat("f", 64)}
	if _, err = r.research27ReviewSource(x, a, "r_reviewer_1", modelRef.SHA256, foreign, tools); err == nil {
		t.Fatal("changed parent accepted")
	}
	if _, err = r.research27ReviewSource(x, a, "r_reviewer_1", strings.Repeat("a", 64), refs, tools); err == nil {
		t.Fatal("different response accepted")
	}
	if _, err = r.research27ReviewSource(x, a, "r_reviewer_2", modelRef.SHA256, refs, tools); err == nil {
		t.Fatal("different operation accepted")
	}
}

func TestPGResearch27MissingDispatchContextCannotReserveModel(t *testing.T) {
	ctx, r, a := research27Attempt(t)
	hash := strings.Repeat("e", 64)
	permit, err := r.tasks.Permit(ctx, a.ID, a.Token, "r_reviewer_1", hash)
	if err != nil {
		t.Fatal(err)
	}
	reply := agentRequest(r, a.ID, a.Token, a.Epoch, "model_begin", map[string]any{"step_id": "r_reviewer_1", "step_token": permit.Token, "logical_key": "r_reviewer_1", "input_hash": hash})
	if reply.Code != 422 {
		t.Fatal("review dispatch without context accepted")
	}
	current, err := r.tasks.Get(ctx, a.Run.OwnerID, a.RunID)
	if err != nil || current.ModelBudgetUsed != 0 {
		t.Fatal("invalid context consumed send", err)
	}
}
