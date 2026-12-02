package taskstore

import "time"

// BudgetProfile assigns time and model-send budgets per pipeline kind. The
// watermarked counter stays the execution gate; only the ceiling differs.
// Legacy runs keep the historical 10-minute/6-send defaults (those are the
// column defaults and are not restated at their insert sites).
type BudgetProfile struct {
	ActiveUS   int64
	ModelSends int
}

func BudgetFor(pipelineKind string) BudgetProfile {
	switch pipelineKind {
	case "history_view":
		// Data-only fetch: short ceiling, no model sends.
		return BudgetProfile{ActiveUS: (2 * time.Minute).Microseconds(), ModelSends: 0}
	case "history_check":
		// Monitor source checks never send model requests; the two-send
		// ceiling is a defensive backstop, not an allowance.
		return BudgetProfile{ActiveUS: (5 * time.Minute).Microseconds(), ModelSends: 2}
	case "history_investigation":
		// 冻结证据 canary：一次补查或一次修正均包含在 5 次发送内。
		return BudgetProfile{ActiveUS: (15 * time.Minute).Microseconds(), ModelSends: 5}
	case "history_research":
		// Four-role research (planner/analyst/reviewer/interpreter, era 3.1)
		// with up to 7 sends and 180s single-step model timeouts needs more
		// than the legacy ten minutes.
		return BudgetProfile{ActiveUS: (15 * time.Minute).Microseconds(), ModelSends: 7}
	default:
		return BudgetProfile{ActiveUS: ActiveBudget.Microseconds(), ModelSends: 6}
	}
}
