package runtimeapp

import (
	"fmt"
	"strings"
)

var disclosureGaps = map[string]string{
	"not_applicable": "公司在变动原因栏勾选了“不适用”。",
	"quarter_only":   "此处说明的是本季度，未用于解释本财年累计变化。",
	"missing_inputs": "缺少同口径的本期或上年同期财务数据。",
	"no_row":         "未能定位口径、单位和期间明确的累计金额行。",
	"mismatch":       "公告与财务快照的金额、单位或同比未能同时核对。",
	"no_reason":      "选页中未能将具体原因与累计同比对应。",
	"ambiguous":      "存在多处候选说明，无法确定唯一依据。",
	"no_bridge":      "未取得可与两期金额勾稽的现金流量调节表。同比说明不能解释同期差额。",
}

func (d *disclosureNotes) validateCoverage(selected map[int]bool) bool {
	current := d.Schema == "finrun-disclosure.2"
	read := map[int]bool{}
	if current {
		if d.ReadPages == nil || len(d.ReadPages) > len(selected) || len(d.Gaps)+len(d.Items) != 4 {
			return false
		}
		prev := 0
		for _, n := range d.ReadPages {
			if n <= prev || !selected[n] {
				return false
			}
			read[n] = true
			prev = n
		}
	} else {
		if len(d.Items) == 0 || d.Gaps != nil || d.ReadPages != nil {
			return false
		}
		read = selected
	}
	topics := map[string]string{"revenue": "营业收入", "profit": "归母净利润", "cash": "经营现金流变化", "bridge": "净利润与经营现金流差额"}
	changes, bridge := 0, false
	for i, v := range d.Items {
		label := topics[v.Topic]
		if label == "" || !read[v.Page] || strings.TrimSpace(v.Quote) == "" || len(v.Quote) > 8192 || strings.TrimSpace(v.Section) == "" || strings.TrimSpace(v.Note) == "" {
			return false
		}
		if current && v.Topic != "bridge" {
			if !read[v.AmountPage] || len(v.AmountQuote) > 4096 || strings.TrimSpace(v.AmountQuote) == "" {
				return false
			}
		} else if v.AmountPage != 0 || v.AmountQuote != "" {
			return false
		}
		if v.Topic == "bridge" {
			bridge = true
		} else {
			changes++
		}
		d.Items[i].Label = label
		delete(topics, v.Topic)
	}
	if !current {
		d.Coverage = "历史摘录，未按新规则逐条核对金额列和同比。可在基础速读中重新核查。"
		return true
	}
	for i, g := range d.Gaps {
		label, explanation := topics[g.Topic], disclosureGaps[g.Reason]
		needsPage := g.Reason == "not_applicable" || g.Reason == "quarter_only"
		if label == "" || explanation == "" || (needsPage && !read[g.Page]) || (!needsPage && g.Page != 0) {
			return false
		}
		if g.Topic == "bridge" {
			if g.Reason != "no_bridge" && g.Reason != "mismatch" && g.Reason != "ambiguous" {
				return false
			}
		} else if g.Reason == "no_bridge" {
			return false
		}
		d.Gaps[i].Label = label
		d.Gaps[i].Explanation = explanation
		delete(topics, g.Topic)
	}
	if len(topics) > 0 {
		return false
	}
	d.Coverage = fmt.Sprintf("3 项累计同比中，%d 项有可定位的公司说明。", changes)
	if bridge {
		d.Coverage += "同期利润与现金流差额可由调节表核对。"
	} else {
		d.Coverage += "同期利润与现金流差额仍待核实。"
	}
	if len(read) < len(selected) {
		d.Coverage += "部分选页无法读取完整文字。"
	}
	d.Coverage += "仅覆盖所列页面，不推断滚动期原因。"
	return true
}
