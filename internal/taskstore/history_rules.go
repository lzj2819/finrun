package taskstore

import (
	"encoding/json"
	"reflect"
	"time"
)

type HistoryRule struct {
	ID           string           `json:"rule_id"`
	Version      string           `json:"rule_version"`
	PeriodEnd    string           `json:"period_end"`
	State        string           `json:"state"`
	Reason       *string          `json:"reason"`
	Dependencies []string         `json:"dependencies"`
	Scope        string           `json:"comparison_domain"`
	Domain       []map[string]any `json:"domain"`
}
type HistoryRuleProjection struct {
	Version       string        `json:"schema_version"`
	Rules         []HistoryRule `json:"rules"`
	EffectiveHash string        `json:"effective_hash"`
	SignalHash    string        `json:"signal_hash,omitempty"`
	Quality       string        `json:"analysis_quality"`
}

func ParseHistoryRules(raw []byte) (HistoryRuleProjection, error) {
	var p HistoryRuleProjection
	if len(raw) > 65536 || json.Unmarshal(raw, &p) != nil || p.Version != "history-rule-projection.1.0" || len(p.Rules) != 4 || !hashPattern.MatchString(p.EffectiveHash) || p.SignalHash != "" && !hashPattern.MatchString(p.SignalHash) || (p.Quality != "complete" && p.Quality != "partial") {
		return p, ErrInvalid
	}
	seen := map[string]bool{}
	end := ""
	for _, r := range p.Rules {
		if seen[r.ID] || r.ID != "R-01" && r.ID != "R-02" && r.ID != "R-03" && r.ID != "R-04" || r.Version != "history-demo.1.0" || !hashPattern.MatchString(r.Scope) || (r.State != "triggered" && r.State != "not_triggered" && r.State != "unknown") || len(r.Dependencies) < 1 || len(r.Dependencies) > 128 || len(r.Domain) < 1 || len(r.Domain) > 4 {
			return p, ErrInvalid
		}
		if t, err := time.Parse("2006-01-02", r.PeriodEnd); err != nil || t.Format("2006-01-02") != r.PeriodEnd {
			return p, ErrInvalid
		}
		if end != "" && end != r.PeriodEnd {
			return p, ErrInvalid
		}
		end = r.PeriodEnd
		seen[r.ID] = true
	}
	return p, nil
}
func historyRulesEqual(a, b []byte) bool {
	var x, y map[string]any
	if len(a) == 0 {
		a = []byte(`{}`)
	}
	if len(b) == 0 {
		b = []byte(`{}`)
	}
	return json.Unmarshal(a, &x) == nil && json.Unmarshal(b, &y) == nil && reflect.DeepEqual(x, y)
}
func historyRulesJSON(raw []byte) string {
	if len(raw) == 0 {
		return "{}"
	}
	return string(raw)
}
