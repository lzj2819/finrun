package taskstore

// RuleDecisionInput carries every fact the publication branch depends on.
// All fields are plain values so the decision is testable without a database.
type RuleDecisionInput struct {
	// The monitor is paused (and not bootstrapping) or removed, or the version
	// is a late arrival behind the latest discovered period.
	Disabled bool
	Removed  bool
	Late     bool
	// Rule projection state for the published version.
	RuleState string
	// An existing baseline row for this rule under the same scope and version.
	HasBaseline   bool
	BaselineState string
	OlderVersion  bool
	// A baseline exists only under a different scope or rules version.
	OtherScopeBaseline bool
}

// RuleDecision is the publication outcome for one rule.
type RuleDecision struct {
	Kind    string
	Advance bool
}

// DecideRulePublication is the pure publication state machine extracted from
// publishHistoryMonitor. The SQL transaction only reads inputs and writes the
// outcome; every branch lives here.
//
// Invariants:
//   - unknown results and late versions never advance a baseline;
//   - a disabled/removed monitor keeps historical records without advancing;
//   - rule_resolved only occurs on triggered -> not_triggered;
//   - an older version than the baseline is always historical.
func DecideRulePublication(in RuleDecisionInput) RuleDecision {
	if in.Disabled || in.Removed || in.Late {
		return RuleDecision{Kind: "rule_historical", Advance: false}
	}
	if in.RuleState == "unknown" {
		return RuleDecision{Kind: "rule_unknown", Advance: false}
	}
	if in.HasBaseline {
		if in.OlderVersion {
			return RuleDecision{Kind: "rule_historical", Advance: false}
		}
		if in.BaselineState == "triggered" && in.RuleState == "not_triggered" {
			return RuleDecision{Kind: "rule_resolved", Advance: true}
		}
		if in.BaselineState == "triggered" {
			return RuleDecision{Kind: "rule_continuing", Advance: true}
		}
		if in.RuleState == "triggered" {
			return RuleDecision{Kind: "rule_new", Advance: true}
		}
		return RuleDecision{Kind: "rule_clear", Advance: true}
	}
	if in.OtherScopeBaseline {
		return RuleDecision{Kind: "rule_incomparable_first_observed", Advance: true}
	}
	return RuleDecision{Kind: "rule_first_observed", Advance: true}
}
