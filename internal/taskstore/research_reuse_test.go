package taskstore

import (
	"errors"
	"fmt"
	"testing"
)

func TestPostgresResearchCapAndReuse(t *testing.T) {
	ctx, s := dbStore(t)
	source, _, err := s.SubmitHistory(ctx, "reader", "view", "history_view", HistoryRequest{Market: "US", Code: "TSLA"})
	if err != nil {
		t.Fatal(err)
	}
	if _, err = s.pool.Exec(ctx, `UPDATE app.runs SET status='succeeded' WHERE id=$1`, source.ID); err != nil {
		t.Fatal(err)
	}
	if _, err = s.pool.Exec(ctx, `INSERT INTO app.history_inputs(run_id,security_id,market,code,exchange,input_hash,observed_at,mapping_version,receipt_ref,receipt_size,envelope_ref,envelope_size,cache_state) VALUES ($1,'us1','US','TSLA','NASDAQ',$2,now(),'test',$2,1,$2,1,'hit')`, source.ID, digest("sample")); err != nil {
		t.Fatal(err)
	}
	pins := VersionPins{WorkflowVersion: "workflow", PromptVersion: "new", RuntimeVersion: "mock", ModelName: "test"}
	in := HistoryRequest{Market: "US", Code: "TSLA", QueryID: source.ID, ModelLimit: 5, ReusePins: &pins}
	run, created, err := s.SubmitHistory(ctx, "reader", "first", "history_research", in)
	if err != nil || !created || run.ModelBudgetLimit != 5 {
		t.Fatal(err, run.ModelBudgetLimit)
	}
	in.NewStudy = true
	other, created, err := s.SubmitHistory(ctx, "reader", "other", "history_research", in)
	if err != nil || created || run.ID != other.ID {
		t.Fatal("duplicate active task", err)
	}
	if _, err = s.MatchingResearch(ctx, "someone", source.ID, pins); !errors.Is(err, ErrNotFound) {
		t.Fatal("cross-owner access", err)
	}
	if _, err = s.pool.Exec(ctx, `UPDATE app.runs SET status='interrupted',version_pins=$2 WHERE id=$1`, run.ID, pins); err != nil {
		t.Fatal(err)
	}
	if matched, err := s.MatchingResearch(ctx, "reader", source.ID, pins); err != nil || matched.ID != run.ID {
		t.Fatal("compatible checkpoint lost", err)
	}
	changed := pins
	changed.WorkerImage = "updated-image"
	if _, err := s.MatchingResearch(ctx, "reader", source.ID, changed); !errors.Is(err, ErrNotFound) {
		t.Fatal("incompatible checkpoint masked the new study", err)
	}
	if _, err = s.pool.Exec(ctx, `UPDATE app.runs SET status='succeeded',report_ref=$2,version_pins=$3 WHERE id=$1`, run.ID, digest("report"), pins); err != nil {
		t.Fatal(err)
	}
	in.NewStudy = false
	other, created, err = s.SubmitHistory(ctx, "reader", "newkey", "history_research", in)
	if err != nil || created || run.ID != other.ID {
		t.Fatal("reissued same research", err)
	}
	live := pins
	live.RuntimeVersion = "live"
	if _, err = s.MatchingResearch(ctx, "reader", source.ID, live); !errors.Is(err, ErrNotFound) {
		t.Fatal("mock reused for live", err)
	}
	in.NewStudy = true
	in.ModelLimit = 4
	next, created, err := s.SubmitHistory(ctx, "reader", "new-study", "history_research", in)
	if err != nil || !created || next.ID == run.ID || next.ModelBudgetLimit != 4 {
		t.Fatal("explicit new study", err)
	}
	a := startTest(t, ctx, s)
	for i := 1; i <= 5; i++ {
		id := fmt.Sprintf("model%d", i)
		_, created, err = s.BeginOperation(ctx, a.ID, a.Token, id, "physical-"+id, "model", digest(id))
		if (i <= 4 && (err != nil || !created)) || (i == 5 && !errors.Is(err, ErrBudget)) {
			t.Fatal(i, err)
		}
	}
}
func TestResearchBudgetRejectsInvalidCaps(t *testing.T) {
	for _, limit := range []int{-1, 1, 3, 6, 8, 100} {
		_, _, err := (*Store)(nil).SubmitHistory(t.Context(), "reader", "test", "history_research", HistoryRequest{Market: "HK", Code: "00700", ModelLimit: limit})
		if !errors.Is(err, ErrInvalid) {
			t.Fatal(limit, err)
		}
	}
}
