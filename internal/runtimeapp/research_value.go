package runtimeapp

import (
	"fmt"
	"strings"
)

// A reading aid, downstream of the frozen report, reviewer and digest checks.
// Only display model-selected relations present in the published narrative.
type researchValue struct {
	Coverage string
	Checks   []researchCheck
}

type researchCheck struct {
	Title, Text, Hypothesis string
	Anchors                 []string
}

func (b *financialBrief) highlightResearch(reader, research map[string]any, accepted map[string]bool, current map[string]briefFact) {
	questions := briefArray(briefObject(research["analyst"])["question_results"])
	if len(questions) == 0 || str(briefObject(research["interpreter"]), "schema_version") != "research-interpret.2" {
		return
	}
	evidence := map[string]briefFact{}
	metrics := map[string]string{}
	for k, f := range current {
		evidence[f.Anchor] = f
		metrics[f.Anchor] = k
	}
	counts := map[string]int{}
	for _, v := range questions {
		counts[str(briefObject(v), "status")]++
	}
	result := &researchValue{Checks: []researchCheck{}, Coverage: fmt.Sprintf("%d 个财务问题中，%d 个已回答，%d 个部分回答，%d 个受数据或范围限制。回答情况只反映指标覆盖，经营原因仍需核查。", len(questions), counts["answered"], counts["partially_answered"], len(questions)-counts["answered"]-counts["partially_answered"])}
	selected := map[string]map[string]any{}
	for _, v := range briefArray(briefObject(research["interpreter"])["items"]) {
		item := briefObject(v)
		selected[str(item, "observation")] = item
	}
	seen := map[string]bool{}
	for _, s := range b.Sources {
		seen[s.Anchor] = true
	}
	for _, section := range briefArray(reader["sections"]) {
		for _, raw := range briefArray(briefObject(section)["claims"]) {
			claim := briefObject(raw)
			text := str(claim, "text")
			item, ok := selected[text]
			if !ok || str(claim, "derivation") != "interpreter_relation" || text == "" || str(item, "hypothesis") != str(claim, "hypothesis") {
				continue
			}
			refs := map[string]bool{}
			for _, sid := range briefArray(item["statement_ids"]) {
				if id, ok := sid.(string); ok && accepted[id] {
					refs[id] = true
				}
			}
			if len(refs) < 2 || len(refs) != len(briefArray(item["statement_ids"])) || len(refs) != len(briefArray(claim["source_statement_ids"])) {
				continue
			}
			for _, sid := range briefArray(claim["source_statement_ids"]) {
				id, _ := sid.(string)
				delete(refs, id)
			}
			if len(refs) != 0 {
				continue
			}
			check := researchCheck{Text: text, Hypothesis: str(item, "hypothesis")}
			keys := map[string]bool{}
			growth := true
			var sources []briefSource
			for _, a := range briefArray(claim["evidence_anchors"]) {
				anchor, _ := a.(string)
				f, found := evidence[anchor]
				key := metrics[anchor]
				if !found || f.number == nil || keys[key] {
					continue
				}
				keys[key] = true
				growth = growth && strings.HasSuffix(key, "_ttm_yoy")
				sources = append(sources, f.briefSource)
				check.Anchors = append(check.Anchors, anchor)
			}
			if len(check.Anchors) < 2 || len(check.Anchors) != len(briefArray(claim["evidence_anchors"])) {
				continue
			}
			switch {
			case len(keys) == 3 && keys["monetary_funds"] && keys["short_term_borrowings"] && keys["noncurrent_liabilities_due_one_year"]:
				check.Title = "货币资金与近期负债"
			case len(keys) == 2 && keys["operating_cash_flow_ttm"] && keys["net_profit_ttm"]:
				check.Title = "滚动现金流与合并利润"
				// Expose both bases when a hypothesis mentions the cumulative gap.
				if gap := current["cashflow_profit_gap"]; gap.number != nil && gap.Currency == current["net_profit_ttm"].Currency {
					check.Text += " 本财年累计差额为 " + gap.Value + "。"
					check.Anchors = append(check.Anchors, gap.Anchor)
					sources = append(sources, gap.briefSource)
					if (strings.Contains(check.Hypothesis, "累计差额为负") && gap.number.Sign() >= 0) || (strings.Contains(check.Hypothesis, "累计差额为正") && gap.number.Sign() <= 0) {
						check.Hypothesis = ""
					}
				} else if strings.Contains(check.Hypothesis, "累计") {
					check.Hypothesis = ""
				}
			case len(keys) == 2 && keys["net_profit_ttm"] && keys["parent_net_profit_ttm"]:
				check.Title = "合并与归母利润差额"
			case len(keys) == 2 && growth:
				check.Title = "滚动增速对照"
			default:
				continue
			}
			for _, s := range sources {
				if !seen[s.Anchor] {
					b.Sources = append(b.Sources, s)
					seen[s.Anchor] = true
				}
			}
			result.Checks = append(result.Checks, check)
			delete(selected, text)
		}
	}
	if len(result.Checks) == 0 {
		result.Coverage += "未取得可单列的新增对照，原报告保留问题明细与证据。"
	}
	b.Research = result
}
