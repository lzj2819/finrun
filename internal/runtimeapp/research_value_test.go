package runtimeapp

import (
	"strings"
	"testing"
)

func TestResearchValueRequiresApprovedClaimsAndSeparatesPeriods(t *testing.T) {
	fact := func(anchor, value string) briefFact {
		return briefFact{briefSource: briefSource{Anchor: anchor, Currency: "CNY", Value: value}, number: briefNumber(value)}
	}
	ids := []any{"cash", "profit"}
	hypothesis := "累计差额为负，需核对回款期间。"
	item := map[string]any{"observation": "滚动差额为正。", "hypothesis": hypothesis, "statement_ids": ids}
	claim := map[string]any{"derivation": "interpreter_relation", "text": item["observation"], "hypothesis": hypothesis, "source_statement_ids": ids, "evidence_anchors": []any{"e1", "e2"}}
	reader := map[string]any{"sections": []any{map[string]any{"claims": []any{claim, claim}}}}
	research := map[string]any{
		"analyst":     map[string]any{"question_results": []any{map[string]any{"status": "answered"}, map[string]any{"status": "partially_answered"}, map[string]any{"status": "blocked"}}},
		"interpreter": map[string]any{"schema_version": "research-interpret.2", "items": []any{item}},
	}
	current := map[string]briefFact{"net_profit_ttm": fact("e1", "1"), "operating_cash_flow_ttm": fact("e2", "4"), "cashflow_profit_gap": fact("e3", "-5")}
	accepted := map[string]bool{"cash": true, "profit": true}
	render := func() *researchValue {
		b := financialBrief{Sources: []briefSource{current["net_profit_ttm"].briefSource}}
		b.highlightResearch(reader, research, accepted, current)
		if len(b.Research.Checks) > 0 && len(b.Sources) != len(b.Research.Checks[0].Anchors) {
			t.Fatal("missing or duplicate sources")
		}
		return b.Research
	}
	r := render()
	if len(r.Checks) != 1 || !strings.Contains(r.Coverage, "1 个已回答，1 个部分回答，1 个受数据或范围限制") {
		t.Fatalf("incorrect coverage: %+v", r)
	}
	c := r.Checks[0]
	if c.Hypothesis != hypothesis || !strings.Contains(c.Text, "本财年累计差额为 -5") || strings.Join(c.Anchors, ",") != "e1,e2,e3" {
		t.Fatalf("missing cumulative support: %+v", c)
	}
	current["cashflow_profit_gap"] = fact("e3", "5")
	if render().Checks[0].Hypothesis != "" {
		t.Fatal("contradictory hypothesis")
	}
	delete(current, "cashflow_profit_gap")
	if c = render().Checks[0]; c.Hypothesis != "" || len(c.Anchors) != 2 {
		t.Fatal("unsupported hypothesis")
	}
	accepted["cash"] = false
	if len(render().Checks) != 0 {
		t.Fatal("unapproved statement")
	}
	accepted["cash"] = true
	claim["source_statement_ids"] = []any{"profit", "other"}
	if len(render().Checks) != 0 {
		t.Fatal("mismatched statement")
	}
	claim["source_statement_ids"] = ids
	claim["hypothesis"] = "另一个推测"
	if len(render().Checks) != 0 {
		t.Fatal("mismatched hypothesis")
	}
}
