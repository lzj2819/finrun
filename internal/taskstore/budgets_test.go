package taskstore

import (
	"testing"
	"time"

	"finrun/internal/artifacts"
)

func TestBudgetProfilesPerPipeline(t *testing.T) {
	cases := []struct {
		pipeline   string
		active     time.Duration
		modelSends int
	}{
		{"history_view", 2 * time.Minute, 0},
		{"history_check", 5 * time.Minute, 2},
		{"history_investigation", 15 * time.Minute, 5},
		{"history_research", 15 * time.Minute, 7},
		{"legacy_research", ActiveBudget, 6},
	}
	for _, c := range cases {
		p := BudgetFor(c.pipeline)
		if p.ActiveUS != c.active.Microseconds() || p.ModelSends != c.modelSends {
			t.Fatalf("%s: got %d/%d want %d/%d", c.pipeline, p.ActiveUS, p.ModelSends, c.active.Microseconds(), c.modelSends)
		}
	}
}

func TestPostgresRunsCarryPipelineBudgets(t *testing.T) {
	ctx, s := dbStore(t)
	view, _, err := s.SubmitHistory(ctx, "alice", "budget-view", "history_view", HistoryRequest{Market: "CN", Code: "600519"})
	if err != nil {
		t.Fatal(err)
	}
	if view.ActiveBudgetUS != (2*time.Minute).Microseconds() || view.ModelBudgetLimit != 0 {
		t.Fatal("history_view budget", view.ActiveBudgetUS, view.ModelBudgetLimit)
	}
	research, _, err := s.SubmitHistory(ctx, "alice", "budget-research", "history_research", HistoryRequest{Market: "CN", Code: "600519"})
	if err != nil {
		t.Fatal(err)
	}
	if research.ActiveBudgetUS != (15*time.Minute).Microseconds() || research.ModelBudgetLimit != 7 {
		t.Fatal("history_research budget", research.ActiveBudgetUS, research.ModelBudgetLimit)
	}
	ref := artifacts.Ref{SHA256: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", Size: 128}
	canary, _, err := s.SubmitHistory(ctx, "alice", "budget-investigation", "history_research", HistoryRequest{Market: "US", Code: "SYNTH", InvestigationInputRef: &ref, InvestigationSourceMode: "sample"})
	if err != nil || canary.ActiveBudgetUS != (15*time.Minute).Microseconds() || canary.ModelBudgetLimit != 5 || canary.SourceMode != "sample" {
		t.Fatal("history_investigation budget/provenance", canary, err)
	}
	if _, _, err = s.SubmitHistory(ctx, "alice", "budget-investigation-view", "history_view", HistoryRequest{Market: "US", Code: "SYNTH", InvestigationInputRef: &ref, InvestigationSourceMode: "sample"}); err == nil {
		t.Fatal("canary input crossed data-only pipeline")
	}
	legacy := submitTest(t, ctx, s, "budget-legacy")
	if legacy.ActiveBudgetUS != ActiveBudget.Microseconds() || legacy.ModelBudgetLimit != 6 {
		t.Fatal("legacy budget", legacy.ActiveBudgetUS, legacy.ModelBudgetLimit)
	}
}
