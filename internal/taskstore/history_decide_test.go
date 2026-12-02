package taskstore

import "testing"

// The full publication decision matrix. Baseline states are limited to
// triggered/not_triggered because unknown never advances a baseline.
func TestDecideRulePublicationMatrix(t *testing.T) {
	ruleStates := []string{"triggered", "not_triggered"}
	baselineStates := []string{"triggered", "not_triggered"}
	type scenario struct {
		name                              string
		disabled, removed, late           bool
		ruleState                         string
		hasBaseline                       bool
		baselineState                     string
		older, otherScope                 bool
		wantKind                          string
		wantAdvance                       bool
	}
	// First-observation rows (no baseline under the same scope).
	first := func(name, ruleState string, otherScope bool, wantKind string) scenario {
		return scenario{name: name, ruleState: ruleState, otherScope: otherScope, wantKind: wantKind, wantAdvance: true}
	}
	cases := []scenario{
		first("first triggered", "triggered", false, "rule_first_observed"),
		first("first not triggered", "not_triggered", false, "rule_first_observed"),
		first("incomparable triggered", "triggered", true, "rule_incomparable_first_observed"),
		first("incomparable not triggered", "not_triggered", true, "rule_incomparable_first_observed"),
	}
	// Unknown never advances, whatever the baseline situation.
	for _, otherScope := range []bool{false, true} {
		cases = append(cases,
			scenario{name: "unknown first", ruleState: "unknown", otherScope: otherScope, wantKind: "rule_unknown"},
			scenario{name: "unknown with baseline", ruleState: "unknown", hasBaseline: true, baselineState: "triggered", otherScope: otherScope, wantKind: "rule_unknown"},
		)
	}
	// Disabled/removed/late keep history without advancing, before any other branch.
	for name, flag := range map[string]func(*scenario){"disabled": func(s *scenario) { s.disabled = true }, "removed": func(s *scenario) { s.removed = true }, "late": func(s *scenario) { s.late = true }} {
		for _, ruleState := range append(ruleStates, "unknown") {
			s := scenario{name: name + " " + ruleState, ruleState: ruleState, wantKind: "rule_historical"}
			flag(&s)
			cases = append(cases, s)
			s2 := scenario{name: name + " " + ruleState + " with baseline", ruleState: ruleState, hasBaseline: true, baselineState: "triggered", wantKind: "rule_historical"}
			flag(&s2)
			cases = append(cases, s2)
		}
	}
	// Baseline transitions.
	for _, b := range baselineStates {
		for _, r := range ruleStates {
			want := RuleDecision{Kind: "rule_clear", Advance: true}
			switch {
			case b == "triggered" && r == "not_triggered":
				want = RuleDecision{Kind: "rule_resolved", Advance: true}
			case b == "triggered":
				want = RuleDecision{Kind: "rule_continuing", Advance: true}
			case r == "triggered":
				want = RuleDecision{Kind: "rule_new", Advance: true}
			}
			cases = append(cases, scenario{
				name: "baseline " + b + " rule " + r, ruleState: r,
				hasBaseline: true, baselineState: b,
				wantKind: want.Kind, wantAdvance: want.Advance,
			})
		}
	}
	// An older version than the baseline is always historical.
	for _, b := range baselineStates {
		for _, r := range ruleStates {
			cases = append(cases, scenario{
				name: "older baseline " + b + " rule " + r, ruleState: r,
				hasBaseline: true, baselineState: b, older: true,
				wantKind: "rule_historical",
			})
		}
	}
	for _, c := range cases {
		got := DecideRulePublication(RuleDecisionInput{
			Disabled: c.disabled, Removed: c.removed, Late: c.late,
			RuleState: c.ruleState, HasBaseline: c.hasBaseline, BaselineState: c.baselineState,
			OlderVersion: c.older, OtherScopeBaseline: c.otherScope,
		})
		if got.Kind != c.wantKind || got.Advance != c.wantAdvance {
			t.Errorf("%s: got %s/%v want %s/%v", c.name, got.Kind, got.Advance, c.wantKind, c.wantAdvance)
		}
	}
}
