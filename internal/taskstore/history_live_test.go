package taskstore

import (
	"context"
	"errors"
	"fmt"
	"testing"
)

func TestPostgresHistoryLiveValidationDurableThreeRunsTwentyOneReservations(t *testing.T) {
	ctx, s := dbStore(t)
	scope := "controlled-" + s.deployment
	t.Cleanup(func() {
		c := context.Background()
		_, _ = s.pool.Exec(c, `DELETE FROM app.history_live_validation_runs WHERE scope=$1`, scope)
		_, _ = s.pool.Exec(c, `DELETE FROM app.history_live_validation_budget WHERE scope=$1`, scope)
	})
	for _, item := range []struct{ market, code string }{{"CN", "600519"}, {"HK", "00700"}, {"US", "AAPL"}} {
		r, _, err := s.SubmitHistory(ctx, "alice", "validation-"+item.market, "history_research", HistoryRequest{Market: item.market, Code: item.code})
		if err != nil {
			t.Fatal(err)
		}
		a := startTest(t, ctx, s)
		if err = s.reserveHistoryValidationRun(ctx, a.ID, a.Token, scope, "controlled approval"); err != nil {
			t.Fatal(err)
		}
		if err = s.reserveHistoryValidationRun(ctx, a.ID, a.Token, scope, "controlled approval"); err != nil {
			t.Fatal("reservation replay failed", err)
		}
		modelRef := digest("model-" + item.market)
		if err = s.RegisterArtifacts(ctx, a.ID, a.Token, []Artifact{{SHA256: modelRef, Size: 100, Kind: "model_response"}}); err != nil {
			t.Fatal(err)
		}
		for i := 0; i < 7; i++ {
			op, created, err := s.BeginOperation(ctx, a.ID, a.Token, fmt.Sprintf("model-%d", i), fmt.Sprintf("m_%s_%d", a.ID, i), "model", digest(fmt.Sprintf("request-%d", i)))
			if err != nil || !created {
				t.Fatal(err)
			}
			if i%2 == 0 {
				err = s.FailOperation(ctx, a.ID, a.Token, op.ID, modelRef, true)
			} else {
				err = s.CompleteOperation(ctx, a.ID, a.Token, op.ID, modelRef)
			}
			if err != nil {
				t.Fatal(err)
			}
		}
		if _, _, err = s.BeginOperation(ctx, a.ID, a.Token, "over-limit", "m_over_"+a.ID, "model", digest("over")); !errors.Is(err, ErrBudget) {
			t.Fatal("per-run cap not enforced", err)
		}
		after, err := s.Get(ctx, "alice", r.ID)
		if err != nil || after.ModelBudgetUsed != 7 {
			t.Fatal(after, err)
		}
		proof := proofTest(a)
		proof.ExitCode = 1
		proof.ErrorCode = "CONTROLLED_FAILURE"
		if err = s.FinishAttempt(ctx, a.ID, a.Token, proof, "failed"); err != nil {
			t.Fatal(err)
		}
	}
	var sends, runs int
	if err := s.pool.QueryRow(ctx, `SELECT sends_reserved,(SELECT count(*) FROM app.history_live_validation_runs WHERE scope=$1) FROM app.history_live_validation_budget WHERE scope=$1`, scope).Scan(&sends, &runs); err != nil || sends != 21 || runs != 3 {
		t.Fatal(sends, runs, err)
	}
	restarted, err := New(s.pool, s.deployment)
	if err != nil {
		t.Fatal(err)
	}
	if _, _, err = restarted.SubmitHistory(ctx, "alice", "extra-cn", "history_research", HistoryRequest{Market: "CN", Code: "600519"}); err != nil {
		t.Fatal(err)
	}
	a := startTest(t, ctx, restarted)
	if err = restarted.reserveHistoryValidationRun(ctx, a.ID, a.Token, scope, "controlled approval"); !errors.Is(err, ErrBudget) {
		t.Fatal("fourth run allowed after restart", err)
	}
	if err = restarted.pool.QueryRow(ctx, `SELECT sends_reserved FROM app.history_live_validation_budget WHERE scope=$1`, scope).Scan(&sends); err != nil || sends != 21 {
		t.Fatal("failed/unknown send refunded", sends, err)
	}
}

func TestPostgresResearchValidationHasSeparateScopeAndApproval(t *testing.T) {
	ctx, s := dbStore(t)
	if ResearchLiveValidationScope == HistoryLiveValidationScope || ResearchLiveApproval == historyLiveApproval {
		t.Fatal("new validation reused old approval")
	}
	// This test runs in the dedicated ephemeral regression DB, never the live ledger.
	t.Cleanup(func() {
		_, _ = s.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_runs WHERE scope=$1`, ResearchLiveValidationScope)
		_, _ = s.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_budget WHERE scope=$1`, ResearchLiveValidationScope)
	})
	_, _, err := s.SubmitHistory(ctx, "alice", "new-validation", "history_research", HistoryRequest{Market: "CN", Code: "600519"})
	if err != nil {
		t.Fatal(err)
	}
	a := startTest(t, ctx, s)
	if err = s.ReserveResearchValidationRun(ctx, a.ID, a.Token); err != nil {
		t.Fatal(err)
	}
	if err = s.ReserveResearchValidationRun(ctx, a.ID, a.Token); err != nil {
		t.Fatal("reservation was not idempotent", err)
	}
	var approval string
	var maxRuns, maxSends int
	if err = s.pool.QueryRow(ctx, `SELECT approval_ref,max_runs,max_sends FROM app.history_live_validation_budget WHERE scope=$1`, ResearchLiveValidationScope).Scan(&approval, &maxRuns, &maxSends); err != nil || approval != ResearchLiveApproval || maxRuns != 3 || maxSends != 21 {
		t.Fatal("new approval binding invalid", err)
	}
}

func TestPostgresResearch21ValidationIsIndependentAndPersistent(t *testing.T) {
	ctx, s := dbStore(t)
	if Research21LiveValidationScope == ResearchLiveValidationScope || Research21LiveValidationScope == HistoryLiveValidationScope || Research21LiveApproval == ResearchLiveApproval {
		t.Fatal("2.1 reused exhausted approval")
	}
	t.Cleanup(func() {
		_, _ = s.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_runs WHERE scope=$1`, Research21LiveValidationScope)
		_, _ = s.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_budget WHERE scope=$1`, Research21LiveValidationScope)
	})
	_, _, err := s.SubmitHistory(ctx, "alice", "approved-21", "history_research", HistoryRequest{Market: "CN", Code: "600519"})
	if err != nil {
		t.Fatal(err)
	}
	a := startTest(t, ctx, s)
	if err = s.ReserveResearch21ValidationRun(ctx, a.ID, a.Token); err != nil {
		t.Fatal(err)
	}
	restarted, err := New(s.pool, s.deployment)
	if err != nil {
		t.Fatal(err)
	}
	if err = restarted.ReserveResearch21ValidationRun(ctx, a.ID, a.Token); err != nil {
		t.Fatal("re-reserved stable run", err)
	}
	var approval string
	var runs, sends, limit int
	if err = s.pool.QueryRow(ctx, `SELECT approval_ref,sends_reserved,max_sends,(SELECT count(*) FROM app.history_live_validation_runs WHERE scope=$1) FROM app.history_live_validation_budget WHERE scope=$1`, Research21LiveValidationScope).Scan(&approval, &sends, &limit, &runs); err != nil || approval != Research21LiveApproval || sends != 0 || limit != 21 || runs != 1 {
		t.Fatal("wrong approval binding", err)
	}
	if err = s.reserveHistoryValidationRun(ctx, a.ID, a.Token, Research21LiveValidationScope, ResearchLiveApproval); !errors.Is(err, ErrConflict) {
		t.Fatal("old approval accepted", err)
	}
}

func TestPostgresResearch22ValidationIsIndependentAndPersistent(t *testing.T) {
	ctx, s := dbStore(t)
	if Research22LiveValidationScope == Research21LiveValidationScope || Research22LiveApproval == Research21LiveApproval || Research22LiveValidationScope == ResearchLiveValidationScope || Research22LiveValidationScope == HistoryLiveValidationScope || Research22LiveApproval == ResearchLiveApproval {
		t.Fatal("2.2 reused exhausted approval")
	}
	t.Cleanup(func() {
		_, _ = s.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_runs WHERE scope=$1`, Research22LiveValidationScope)
		_, _ = s.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_budget WHERE scope=$1`, Research22LiveValidationScope)
	})
	_, _, err := s.SubmitHistory(ctx, "alice", "approved-22", "history_research", HistoryRequest{Market: "CN", Code: "600519"})
	if err != nil {
		t.Fatal(err)
	}
	a := startTest(t, ctx, s)
	if err = s.ReserveResearch22ValidationRun(ctx, a.ID, a.Token); err != nil {
		t.Fatal(err)
	}
	restarted, err := New(s.pool, s.deployment)
	if err != nil {
		t.Fatal(err)
	}
	if err = restarted.ReserveResearch22ValidationRun(ctx, a.ID, a.Token); err != nil {
		t.Fatal("re-reserved stable run", err)
	}
	var approval string
	var runs, sends, limit int
	if err = s.pool.QueryRow(ctx, `SELECT approval_ref,sends_reserved,max_sends,(SELECT count(*) FROM app.history_live_validation_runs WHERE scope=$1) FROM app.history_live_validation_budget WHERE scope=$1`, Research22LiveValidationScope).Scan(&approval, &sends, &limit, &runs); err != nil || approval != Research22LiveApproval || sends != 0 || limit != 21 || runs != 1 {
		t.Fatal("wrong approval binding", err)
	}
	if err = s.reserveHistoryValidationRun(ctx, a.ID, a.Token, Research22LiveValidationScope, ResearchLiveApproval); !errors.Is(err, ErrConflict) {
		t.Fatal("old approval accepted", err)
	}
}

func TestPostgresResearch23ValidationIsIndependentAndPersistent(t *testing.T) {
	ctx, s := dbStore(t)
	if Research23LiveValidationScope == Research22LiveValidationScope || Research23LiveApproval == Research22LiveApproval || Research23LiveValidationScope == Research21LiveValidationScope || Research23LiveApproval == Research21LiveApproval || Research23LiveValidationScope == ResearchLiveValidationScope || Research23LiveValidationScope == HistoryLiveValidationScope || Research23LiveApproval == ResearchLiveApproval {
		t.Fatal("2.3 reused exhausted approval")
	}
	t.Cleanup(func() {
		_, _ = s.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_runs WHERE scope=$1`, Research23LiveValidationScope)
		_, _ = s.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_budget WHERE scope=$1`, Research23LiveValidationScope)
	})
	_, _, err := s.SubmitHistory(ctx, "alice", "approved-23", "history_research", HistoryRequest{Market: "CN", Code: "600519"})
	if err != nil {
		t.Fatal(err)
	}
	a := startTest(t, ctx, s)
	if err = s.ReserveResearch23ValidationRun(ctx, a.ID, a.Token); err != nil {
		t.Fatal(err)
	}
	restarted, err := New(s.pool, s.deployment)
	if err != nil {
		t.Fatal(err)
	}
	if err = restarted.ReserveResearch23ValidationRun(ctx, a.ID, a.Token); err != nil {
		t.Fatal("re-reserved stable run", err)
	}
	var approval string
	var runs, sends, limit int
	if err = s.pool.QueryRow(ctx, `SELECT approval_ref,sends_reserved,max_sends,(SELECT count(*) FROM app.history_live_validation_runs WHERE scope=$1) FROM app.history_live_validation_budget WHERE scope=$1`, Research23LiveValidationScope).Scan(&approval, &sends, &limit, &runs); err != nil || approval != Research23LiveApproval || sends != 0 || limit != 21 || runs != 1 {
		t.Fatal("wrong approval binding", err)
	}
	if err = s.reserveHistoryValidationRun(ctx, a.ID, a.Token, Research23LiveValidationScope, ResearchLiveApproval); !errors.Is(err, ErrConflict) {
		t.Fatal("old approval accepted", err)
	}
}

func TestPostgresResearch24ValidationIsIndependentAndPersistent(t *testing.T) {
	ctx, s := dbStore(t)
	if Research24LiveValidationScope == Research23LiveValidationScope || Research24LiveApproval == Research23LiveApproval || Research24LiveValidationScope == Research22LiveValidationScope || Research24LiveApproval == Research22LiveApproval || Research24LiveValidationScope == Research21LiveValidationScope || Research24LiveApproval == Research21LiveApproval || Research24LiveValidationScope == ResearchLiveValidationScope || Research24LiveValidationScope == HistoryLiveValidationScope || Research24LiveApproval == ResearchLiveApproval {
		t.Fatal("2.4 reused exhausted approval")
	}
	t.Cleanup(func() {
		_, _ = s.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_runs WHERE scope=$1`, Research24LiveValidationScope)
		_, _ = s.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_budget WHERE scope=$1`, Research24LiveValidationScope)
	})
	_, _, err := s.SubmitHistory(ctx, "alice", "approved-24", "history_research", HistoryRequest{Market: "CN", Code: "600519"})
	if err != nil {
		t.Fatal(err)
	}
	a := startTest(t, ctx, s)
	if err = s.ReserveResearch24ValidationRun(ctx, a.ID, a.Token); err != nil {
		t.Fatal(err)
	}
	restarted, err := New(s.pool, s.deployment)
	if err != nil {
		t.Fatal(err)
	}
	if err = restarted.ReserveResearch24ValidationRun(ctx, a.ID, a.Token); err != nil {
		t.Fatal("re-reserved stable run", err)
	}
	var approval string
	var runs, sends, limit int
	if err = s.pool.QueryRow(ctx, `SELECT approval_ref,sends_reserved,max_sends,(SELECT count(*) FROM app.history_live_validation_runs WHERE scope=$1) FROM app.history_live_validation_budget WHERE scope=$1`, Research24LiveValidationScope).Scan(&approval, &sends, &limit, &runs); err != nil || approval != Research24LiveApproval || sends != 0 || limit != 21 || runs != 1 {
		t.Fatal("wrong approval binding", err)
	}
	if err = s.reserveHistoryValidationRun(ctx, a.ID, a.Token, Research24LiveValidationScope, ResearchLiveApproval); !errors.Is(err, ErrConflict) {
		t.Fatal("old approval accepted", err)
	}
}

func TestPostgresResearch25ValidationIsIndependentAndPersistent(t *testing.T) {
	ctx, s := dbStore(t)
	if Research25LiveValidationScope == Research24LiveValidationScope || Research25LiveApproval == Research24LiveApproval || Research25LiveValidationScope == Research23LiveValidationScope || Research25LiveApproval == Research23LiveApproval || Research25LiveValidationScope == Research22LiveValidationScope || Research25LiveApproval == Research22LiveApproval || Research25LiveValidationScope == Research21LiveValidationScope || Research25LiveApproval == Research21LiveApproval || Research25LiveValidationScope == ResearchLiveValidationScope || Research25LiveValidationScope == HistoryLiveValidationScope || Research25LiveApproval == ResearchLiveApproval {
		t.Fatal("2.5 reused exhausted approval")
	}
	t.Cleanup(func() {
		_, _ = s.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_runs WHERE scope=$1`, Research25LiveValidationScope)
		_, _ = s.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_budget WHERE scope=$1`, Research25LiveValidationScope)
	})
	_, _, err := s.SubmitHistory(ctx, "alice", "approved-25", "history_research", HistoryRequest{Market: "CN", Code: "600519"})
	if err != nil {
		t.Fatal(err)
	}
	a := startTest(t, ctx, s)
	if err = s.ReserveResearch25ValidationRun(ctx, a.ID, a.Token); err != nil {
		t.Fatal(err)
	}
	restarted, err := New(s.pool, s.deployment)
	if err != nil {
		t.Fatal(err)
	}
	if err = restarted.ReserveResearch25ValidationRun(ctx, a.ID, a.Token); err != nil {
		t.Fatal("re-reserved stable run", err)
	}
	var approval string
	var runs, sends, limit int
	if err = s.pool.QueryRow(ctx, `SELECT approval_ref,sends_reserved,max_sends,(SELECT count(*) FROM app.history_live_validation_runs WHERE scope=$1) FROM app.history_live_validation_budget WHERE scope=$1`, Research25LiveValidationScope).Scan(&approval, &sends, &limit, &runs); err != nil || approval != Research25LiveApproval || sends != 0 || limit != 21 || runs != 1 {
		t.Fatal("wrong approval binding", err)
	}
	if err = s.reserveHistoryValidationRun(ctx, a.ID, a.Token, Research25LiveValidationScope, ResearchLiveApproval); !errors.Is(err, ErrConflict) {
		t.Fatal("old approval accepted", err)
	}
}

func TestPostgresResearch26ValidationIsIndependentAndPersistent(t *testing.T) {
	ctx, s := dbStore(t)
	if Research26LiveValidationScope == Research25LiveValidationScope || Research26LiveApproval == Research25LiveApproval || Research26LiveValidationScope == Research24LiveValidationScope || Research26LiveApproval == Research24LiveApproval || Research26LiveValidationScope == Research23LiveValidationScope || Research26LiveApproval == Research23LiveApproval || Research26LiveValidationScope == Research22LiveValidationScope || Research26LiveApproval == Research22LiveApproval || Research26LiveValidationScope == Research21LiveValidationScope || Research26LiveApproval == Research21LiveApproval || Research26LiveValidationScope == ResearchLiveValidationScope || Research26LiveValidationScope == HistoryLiveValidationScope || Research26LiveApproval == ResearchLiveApproval {
		t.Fatal("2.6 reused exhausted approval")
	}
	t.Cleanup(func() {
		_, _ = s.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_runs WHERE scope=$1`, Research26LiveValidationScope)
		_, _ = s.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_budget WHERE scope=$1`, Research26LiveValidationScope)
	})
	_, _, err := s.SubmitHistory(ctx, "alice", "approved-26", "history_research", HistoryRequest{Market: "CN", Code: "600519"})
	if err != nil {
		t.Fatal(err)
	}
	a := startTest(t, ctx, s)
	if err = s.ReserveResearch26ValidationRun(ctx, a.ID, a.Token); err != nil {
		t.Fatal(err)
	}
	restarted, err := New(s.pool, s.deployment)
	if err != nil {
		t.Fatal(err)
	}
	if err = restarted.ReserveResearch26ValidationRun(ctx, a.ID, a.Token); err != nil {
		t.Fatal("re-reserved stable run", err)
	}
	var approval string
	var runs, sends, limit int
	if err = s.pool.QueryRow(ctx, `SELECT approval_ref,sends_reserved,max_sends,(SELECT count(*) FROM app.history_live_validation_runs WHERE scope=$1) FROM app.history_live_validation_budget WHERE scope=$1`, Research26LiveValidationScope).Scan(&approval, &sends, &limit, &runs); err != nil || approval != Research26LiveApproval || sends != 0 || limit != 21 || runs != 1 {
		t.Fatal("wrong approval binding", err)
	}
	if err = s.reserveHistoryValidationRun(ctx, a.ID, a.Token, Research26LiveValidationScope, ResearchLiveApproval); !errors.Is(err, ErrConflict) {
		t.Fatal("old approval accepted", err)
	}
}

func TestPostgresResearch27ValidationIsIndependentAndPersistent(t *testing.T) {
	ctx, s := dbStore(t)
	if Research27LiveValidationScope == Research26LiveValidationScope || Research27LiveApproval == Research26LiveApproval || Research27LiveValidationScope == Research25LiveValidationScope || Research27LiveApproval == Research25LiveApproval || Research27LiveValidationScope == Research24LiveValidationScope || Research27LiveApproval == Research24LiveApproval || Research27LiveValidationScope == Research23LiveValidationScope || Research27LiveApproval == Research23LiveApproval || Research27LiveValidationScope == Research22LiveValidationScope || Research27LiveApproval == Research22LiveApproval || Research27LiveValidationScope == Research21LiveValidationScope || Research27LiveApproval == Research21LiveApproval || Research27LiveValidationScope == ResearchLiveValidationScope || Research27LiveValidationScope == HistoryLiveValidationScope || Research27LiveApproval == ResearchLiveApproval {
		t.Fatal("2.7 reused exhausted approval")
	}
	t.Cleanup(func() {
		_, _ = s.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_runs WHERE scope=$1`, Research27LiveValidationScope)
		_, _ = s.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_budget WHERE scope=$1`, Research27LiveValidationScope)
	})
	_, _, err := s.SubmitHistory(ctx, "alice", "approved-27", "history_research", HistoryRequest{Market: "CN", Code: "600519"})
	if err != nil {
		t.Fatal(err)
	}
	a := startTest(t, ctx, s)
	if err = s.ReserveResearch27ValidationRun(ctx, a.ID, a.Token); err != nil {
		t.Fatal(err)
	}
	restarted, err := New(s.pool, s.deployment)
	if err != nil {
		t.Fatal(err)
	}
	if err = restarted.ReserveResearch27ValidationRun(ctx, a.ID, a.Token); err != nil {
		t.Fatal("re-reserved stable run", err)
	}
	var approval string
	var runs, sends, limit int
	if err = s.pool.QueryRow(ctx, `SELECT approval_ref,sends_reserved,max_sends,(SELECT count(*) FROM app.history_live_validation_runs WHERE scope=$1) FROM app.history_live_validation_budget WHERE scope=$1`, Research27LiveValidationScope).Scan(&approval, &sends, &limit, &runs); err != nil || approval != Research27LiveApproval || sends != 0 || limit != 21 || runs != 1 {
		t.Fatal("wrong approval binding", err)
	}
	if err = s.reserveHistoryValidationRun(ctx, a.ID, a.Token, Research27LiveValidationScope, ResearchLiveApproval); !errors.Is(err, ErrConflict) {
		t.Fatal("old approval accepted", err)
	}
}

func TestPostgresResearch28ValidationIsIndependentAndPersistent(t *testing.T) {
	ctx, s := dbStore(t)
	if Research28LiveValidationScope == Research27LiveValidationScope || Research28LiveApproval == Research27LiveApproval || Research28LiveValidationScope == Research26LiveValidationScope || Research28LiveApproval == Research26LiveApproval || Research28LiveValidationScope == Research25LiveValidationScope || Research28LiveApproval == Research25LiveApproval || Research28LiveValidationScope == Research24LiveValidationScope || Research28LiveApproval == Research24LiveApproval || Research28LiveValidationScope == Research23LiveValidationScope || Research28LiveApproval == Research23LiveApproval || Research28LiveValidationScope == Research22LiveValidationScope || Research28LiveApproval == Research22LiveApproval || Research28LiveValidationScope == Research21LiveValidationScope || Research28LiveApproval == Research21LiveApproval || Research28LiveValidationScope == ResearchLiveValidationScope || Research28LiveValidationScope == HistoryLiveValidationScope || Research28LiveApproval == ResearchLiveApproval {
		t.Fatal("2.8 reused exhausted approval")
	}
	t.Cleanup(func() {
		_, _ = s.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_runs WHERE scope=$1`, Research28LiveValidationScope)
		_, _ = s.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_budget WHERE scope=$1`, Research28LiveValidationScope)
	})
	_, _, err := s.SubmitHistory(ctx, "alice", "approved-28", "history_research", HistoryRequest{Market: "CN", Code: "600519"})
	if err != nil {
		t.Fatal(err)
	}
	a := startTest(t, ctx, s)
	if err = s.ReserveResearch28ValidationRun(ctx, a.ID, a.Token); err != nil {
		t.Fatal(err)
	}
	restarted, err := New(s.pool, s.deployment)
	if err != nil {
		t.Fatal(err)
	}
	if err = restarted.ReserveResearch28ValidationRun(ctx, a.ID, a.Token); err != nil {
		t.Fatal("re-reserved stable run", err)
	}
	var approval string
	var runs, sends, limit int
	if err = s.pool.QueryRow(ctx, `SELECT approval_ref,sends_reserved,max_sends,(SELECT count(*) FROM app.history_live_validation_runs WHERE scope=$1) FROM app.history_live_validation_budget WHERE scope=$1`, Research28LiveValidationScope).Scan(&approval, &sends, &limit, &runs); err != nil || approval != Research28LiveApproval || sends != 0 || limit != 21 || runs != 1 {
		t.Fatal("wrong approval binding", err)
	}
	if err = s.reserveHistoryValidationRun(ctx, a.ID, a.Token, Research28LiveValidationScope, ResearchLiveApproval); !errors.Is(err, ErrConflict) {
		t.Fatal("old approval accepted", err)
	}
}

func TestPostgresResearch28RecoveryValidationIsIndependentAndPersistent(t *testing.T) {
	ctx, s := dbStore(t)
	if Research28RecoveryLiveValidationScope == Research28LiveValidationScope || Research28RecoveryLiveApproval == Research28LiveApproval || Research28RecoveryLiveValidationScope == Research27LiveValidationScope || Research28RecoveryLiveApproval == Research27LiveApproval || Research28RecoveryLiveValidationScope == Research26LiveValidationScope || Research28RecoveryLiveApproval == Research26LiveApproval || Research28RecoveryLiveValidationScope == Research25LiveValidationScope || Research28RecoveryLiveApproval == Research25LiveApproval || Research28RecoveryLiveValidationScope == Research24LiveValidationScope || Research28RecoveryLiveApproval == Research24LiveApproval || Research28RecoveryLiveValidationScope == Research23LiveValidationScope || Research28RecoveryLiveApproval == Research23LiveApproval || Research28RecoveryLiveValidationScope == Research22LiveValidationScope || Research28RecoveryLiveApproval == Research22LiveApproval || Research28RecoveryLiveValidationScope == Research21LiveValidationScope || Research28RecoveryLiveApproval == Research21LiveApproval || Research28RecoveryLiveValidationScope == ResearchLiveValidationScope || Research28RecoveryLiveValidationScope == HistoryLiveValidationScope || Research28RecoveryLiveApproval == ResearchLiveApproval {
		t.Fatal("2.8 reused exhausted approval")
	}
	t.Cleanup(func() {
		_, _ = s.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_runs WHERE scope=$1`, Research28RecoveryLiveValidationScope)
		_, _ = s.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_budget WHERE scope=$1`, Research28RecoveryLiveValidationScope)
	})
	_, _, err := s.SubmitHistory(ctx, "alice", "approved-28-recovery", "history_research", HistoryRequest{Market: "CN", Code: "600519"})
	if err != nil {
		t.Fatal(err)
	}
	a := startTest(t, ctx, s)
	if err = s.ReserveResearch28RecoveryValidationRun(ctx, a.ID, a.Token); err != nil {
		t.Fatal(err)
	}
	restarted, err := New(s.pool, s.deployment)
	if err != nil {
		t.Fatal(err)
	}
	if err = restarted.ReserveResearch28RecoveryValidationRun(ctx, a.ID, a.Token); err != nil {
		t.Fatal("re-reserved stable run", err)
	}
	var approval string
	var runs, sends, limit int
	if err = s.pool.QueryRow(ctx, `SELECT approval_ref,sends_reserved,max_sends,(SELECT count(*) FROM app.history_live_validation_runs WHERE scope=$1) FROM app.history_live_validation_budget WHERE scope=$1`, Research28RecoveryLiveValidationScope).Scan(&approval, &sends, &limit, &runs); err != nil || approval != Research28RecoveryLiveApproval || sends != 0 || limit != 21 || runs != 1 {
		t.Fatal("wrong approval binding", err)
	}
	if err = s.reserveHistoryValidationRun(ctx, a.ID, a.Token, Research28RecoveryLiveValidationScope, ResearchLiveApproval); !errors.Is(err, ErrConflict) {
		t.Fatal("old approval accepted", err)
	}
}

func TestPostgresResearch28Reading3ValidationIsIndependentAndPersistent(t *testing.T) {
	ctx, s := dbStore(t)
	if Research28Reading3LiveValidationScope == Research28RecoveryLiveValidationScope || Research28Reading3LiveApproval == Research28RecoveryLiveApproval || Research28Reading3LiveValidationScope == Research28LiveValidationScope || Research28Reading3LiveApproval == Research28LiveApproval || Research28Reading3LiveValidationScope == Research27LiveValidationScope || Research28Reading3LiveApproval == Research27LiveApproval || Research28Reading3LiveValidationScope == Research26LiveValidationScope || Research28Reading3LiveApproval == Research26LiveApproval || Research28Reading3LiveValidationScope == Research25LiveValidationScope || Research28Reading3LiveApproval == Research25LiveApproval || Research28Reading3LiveValidationScope == Research24LiveValidationScope || Research28Reading3LiveApproval == Research24LiveApproval || Research28Reading3LiveValidationScope == Research23LiveValidationScope || Research28Reading3LiveApproval == Research23LiveApproval || Research28Reading3LiveValidationScope == Research22LiveValidationScope || Research28Reading3LiveApproval == Research22LiveApproval || Research28Reading3LiveValidationScope == Research21LiveValidationScope || Research28Reading3LiveApproval == Research21LiveApproval || Research28Reading3LiveValidationScope == ResearchLiveValidationScope || Research28Reading3LiveValidationScope == HistoryLiveValidationScope || Research28Reading3LiveApproval == ResearchLiveApproval {
		t.Fatal("2.8 reused exhausted approval")
	}
	t.Cleanup(func() {
		_, _ = s.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_runs WHERE scope=$1`, Research28Reading3LiveValidationScope)
		_, _ = s.pool.Exec(context.Background(), `DELETE FROM app.history_live_validation_budget WHERE scope=$1`, Research28Reading3LiveValidationScope)
	})
	_, _, err := s.SubmitHistory(ctx, "alice", "approved-28-reading3", "history_research", HistoryRequest{Market: "CN", Code: "600519"})
	if err != nil {
		t.Fatal(err)
	}
	a := startTest(t, ctx, s)
	if err = s.ReserveResearch28Reading3ValidationRun(ctx, a.ID, a.Token); err != nil {
		t.Fatal(err)
	}
	restarted, err := New(s.pool, s.deployment)
	if err != nil {
		t.Fatal(err)
	}
	if err = restarted.ReserveResearch28Reading3ValidationRun(ctx, a.ID, a.Token); err != nil {
		t.Fatal("re-reserved stable run", err)
	}
	var approval string
	var runs, sends, limit int
	if err = s.pool.QueryRow(ctx, `SELECT approval_ref,sends_reserved,max_sends,(SELECT count(*) FROM app.history_live_validation_runs WHERE scope=$1) FROM app.history_live_validation_budget WHERE scope=$1`, Research28Reading3LiveValidationScope).Scan(&approval, &sends, &limit, &runs); err != nil || approval != Research28Reading3LiveApproval || sends != 0 || limit != 21 || runs != 1 {
		t.Fatal("wrong approval binding", err)
	}
	if err = s.reserveHistoryValidationRun(ctx, a.ID, a.Token, Research28Reading3LiveValidationScope, ResearchLiveApproval); !errors.Is(err, ErrConflict) {
		t.Fatal("old approval accepted", err)
	}
}
