package runtimeapp

import (
	"encoding/json"
	"errors"
	"math/big"
	"regexp"
	"strings"

	"finrun/internal/history"
	"finrun/internal/snapshot"
)

// A read-only projection of a released reading5. It never enters the research
// claims, changes the published digest, or substitutes for a missing review.
type financialBrief struct {
	Research *researchValue `json:"Research,omitempty"`
	// Preserve coverage and rolling context when a two-period gap replaces
	// the single-period finding. Only the merged finding is published.
	cashGap                                                 briefFact
	cashDetail                                              string
	Comparison                                              *briefComparison `json:"Comparison,omitempty"`
	Trends                                                  []briefTrend     `json:"Trends,omitempty"`
	Disclosures                                             *disclosureNotes `json:"Disclosures,omitempty"`
	Version, SourceHash, Title, Company, Period, Provenance string
	Findings                                                []briefFinding
	Notices                                                 []string
	Questions                                               []string
	Rows                                                    []briefRow
	Sources                                                 []briefSource
	Digest                                                  string
}
type briefFinding struct {
	Title, Text string
	Anchors     []string
}
type briefRow struct {
	Group, Label, Value, Change string
	Anchors                     []string
}
type briefSource struct{ Anchor, Label, Period, Value, Raw, Unit, Currency, Source string }
type briefFact struct {
	briefSource
	number *big.Rat
}

const (
	checkCash   = "利润为何未转化为经营现金流？先查现金流量表补充资料中的应收、存货和应付变动。公司对同比变化的解释未必能解释同期差额。"
	checkMargin = "本次未确认毛利率。要判断成本是否影响利润，请核对同期营业成本及分部披露。"
	checkSpread = "收入与利润变化为何不同？对照同期费用、投资收益和减值明细，区分经营与非经营项目。"
)

var invalidBrief = errors.New("unverified financial brief")
var briefDecimal = regexp.MustCompile("^-?[0-9]{1,100}([.][0-9]{1,100})?$")

func briefNumber(v string) *big.Rat {
	if !briefDecimal.MatchString(v) {
		return nil
	}
	n, _ := new(big.Rat).SetString(v)
	return n
}
func briefObject(v any) map[string]any { m, _ := v.(map[string]any); return m }
func briefArray(v any) []any           { a, _ := v.([]any); return a }

func buildFinancialBrief(raw []byte) (*financialBrief, error) {
	return buildResearchBrief(raw, nil)
}

// Supplement the read-only summary from the same frozen plan as the parent.
// The approved claims, coverage map and published reader remain immutable.
func buildResearchBrief(raw []byte, plan *history.AnalysisInput) (*financialBrief, error) {
	doc, err := snapshot.DecodeObject(raw)
	if err != nil {
		return nil, err
	}
	reading := briefObject(doc["reading"])
	if str(reading, "schema_version") != "research-reading.5.0" || str(doc, "schema_version") != "history-report.2.8" ||
		str(reading, "snapshot_hash") != str(doc, "input_hash") || verifyReadingHashes(doc, reading) != nil {
		return nil, invalidBrief
	}
	r := briefObject(reading["reader"])
	period := str(reading, "latest_period_end")
	if !history.ValidDate(period) || str(r, "period") != period {
		return nil, invalidBrief
	}
	company := briefObject(doc["company"])
	b := &financialBrief{Version: "finrun-brief.1", SourceHash: str(reading, "content_hash"), Period: period,
		Company: strings.Join([]string{str(company, "name"), str(company, "market"), str(company, "code")}, " · ")}
	mode := map[string]string{"live": "真实模型", "mock": "模拟模型"}[str(briefObject(doc["metadata"]), "model_mode")]
	source := map[string]string{"online": "在线数据快照", "sample": "样例数据"}[str(doc, "source_mode")]
	if mode == "" || source == "" {
		return nil, invalidBrief
	}
	b.Provenance = source + " · " + mode + " · " + str(doc, "observed_at")
	research := briefObject(doc["research"])
	review, analyst := briefObject(research["reviewer"]), briefObject(research["analyst"])
	if str(review, "status") != "pass" {
		return nil, invalidBrief
	}
	accepted := map[string]bool{}
	for _, v := range briefArray(review["decisions"]) {
		d := briefObject(v)
		accepted[str(d, "target_id")] = str(d, "decision") == "accept"
	}
	for _, v := range briefArray(analyst["question_results"]) {
		if !accepted[str(briefObject(v), "question_id")] {
			return nil, invalidBrief
		}
	}
	supported := map[string]bool{}
	for _, v := range briefArray(analyst["statements"]) {
		st := briefObject(v)
		id := str(st, "statement_id")
		if !accepted[id] || briefObject(reading["coverage_map"])[id] == nil {
			return nil, invalidBrief
		}
		for _, fid := range briefArray(st["fact_ids"]) {
			if key, ok := fid.(string); ok {
				supported[key] = true
			}
		}
	}
	facts := map[string]map[string]any{}
	for _, v := range briefArray(analyst["facts"]) {
		f := briefObject(v)
		facts[str(f, "fact_id")] = f
	}
	current := map[string]briefFact{}
	for _, v := range briefArray(r["evidence"]) {
		e := briefObject(v)
		id := str(e, "fact_id")
		f := facts[id]
		date, key, ok := strings.Cut(str(f, "metric_ref"), ":")
		if !ok || date != period || !supported[id] {
			continue
		}
		if str(f, "period_end") != period || str(f, "value_decimal") != str(e, "raw_value") {
			return nil, invalidBrief
		}
		s := briefSource{str(e, "anchor"), str(e, "label"), str(e, "period"), str(e, "value"), str(e, "raw_value"), str(e, "raw_unit"), str(f, "currency"), str(e, "source")}
		n := briefNumber(s.Raw)
		if e["raw_value"] != nil && (n == nil || str(f, "state") != "available") {
			return nil, invalidBrief
		}
		if _, exists := current[key]; exists || s.Anchor == "" {
			return nil, invalidBrief
		}
		current[key] = briefFact{s, n}
	}
	if len(current) == 0 {
		return nil, invalidBrief
	}
	var metrics map[string]any
	for _, item := range briefArray(doc["periods"]) {
		row := briefObject(item)
		if str(row, "period_end") == period {
			metrics = briefObject(row["metrics"])
		}
	}
	b.compose(current, briefArray(reading["charts"]), briefArray(doc["rules"]), metrics)
	used := map[string]bool{}
	for _, row := range b.Rows {
		for _, a := range row.Anchors {
			used[a] = true
		}
	}
	for _, f := range b.Findings {
		for _, a := range f.Anchors {
			used[a] = true
		}
	}
	for _, v := range briefArray(r["evidence"]) {
		e := briefObject(v)
		a := str(e, "anchor")
		if !used[a] {
			continue
		}
		_, key, _ := strings.Cut(str(facts[str(e, "fact_id")], "metric_ref"), ":")
		b.Sources = append(b.Sources, current[key].briefSource)
		delete(used, a)
	}
	if len(used) != 0 {
		return nil, invalidBrief
	}
	if str(briefObject(doc["metadata"]), "prompt_version") == research28Prompt {
		b.highlightResearch(r, research, accepted, current)
	}
	if plan != nil {
		c := plan.Company
		if plan.HistoryHash == "" || plan.HistoryHash != str(doc, "history_input_hash") ||
			c.Code != str(company, "code") || c.Market != str(company, "market") || c.Exchange != str(company, "exchange") ||
			c.SourceID != str(company, "source_company_id") || len(plan.DisplayPeriods) == 0 || plan.DisplayPeriods[0] != b.Period {
			return nil, invalidBrief
		}
		b.comparePeriods(*plan)
	}
	return sealBrief(b)
}
func sealBrief(b *financialBrief) (*financialBrief, error) {
	data, err := json.Marshal(b)
	if err != nil {
		return nil, err
	}
	obj, err := snapshot.DecodeObject(data)
	if err != nil {
		return nil, err
	}
	b.Digest, err = agentHash(obj)
	return b, err
}

func briefSpread(a, b briefFact) string {
	n := new(big.Rat).Sub(a.number, b.number)
	n.Abs(n).Mul(n, big.NewRat(100, 1))
	if n.Sign() != 0 && n.FloatString(2) == "0.00" {
		return "不足 0.01 个百分点"
	}
	return n.FloatString(2) + " 个百分点"
}

// Rule inputs live in the hash-bound financial periods, separately from TTM claims.
func (b *financialBrief) cumulativeNotice(metric map[string]any, id, key, label string, limit int64) {
	intervals := briefArray(metric["intervals"])
	if len(intervals) != 2 || str(metric, "unit") != "ratio" {
		return
	}
	now, prior := briefObject(intervals[0]), briefObject(intervals[1])
	start := str(now, "period_start")
	if !history.ValidDate(start) || str(now, "period_end") != b.Period || str(now, "basis") != "year_to_date" ||
		str(prior, "basis") != "year_to_date" || str(now, "stage") != str(prior, "stage") || str(prior, "period_end") >= b.Period {
		return
	}
	raw := str(metric, "value_decimal")
	n := briefNumber(raw)
	value := ""
	if id == "R-02" && str(metric, "profit_transition") == "profit_to_loss" {
		value = "由盈转亏"
	} else if str(metric, "state") == "available" && n != nil && n.Cmp(big.NewRat(-limit, 100)) <= 0 {
		value = "同比下降 " + new(big.Rat).Mul(n, big.NewRat(-100, 1)).FloatString(2) + "%"
	} else {
		return
	}
	period := start + "至" + b.Period
	b.Notices = append(b.Notices, id+" · "+period+" 累计"+label+value+"。")
	b.Sources = append(b.Sources, briefSource{id, label + "累计同比", period, value, raw, "比例", str(metric, "currency"), "periods.metrics." + key + " · 对比期 " + str(prior, "period_start") + "至" + str(prior, "period_end")})
}

func (b *financialBrief) compose(m map[string]briefFact, charts, rules []any, metrics map[string]any) {
	signal := map[string]bool{}
	for _, item := range rules {
		rule := briefObject(item)
		if str(rule, "period_end") == b.Period && str(rule, "state") == "triggered" {
			signal[str(rule, "rule_id")] = true
		}
	}
	if signal["R-01"] {
		b.cumulativeNotice(briefObject(metrics["revenue_yoy"]), "R-01", "revenue_yoy", "营业收入", 10)
	}
	if signal["R-02"] {
		b.cumulativeNotice(briefObject(metrics["parent_net_profit_yoy"]), "R-02", "parent_net_profit_yoy", "归母净利润", 20)
	}
	b.cashflow(m, charts, signal["R-03"])
	if signal["R-03"] && len(b.Findings) == 0 {
		b.Notices = append(b.Notices, "R-03 · 累计合并净利润为正，经营现金流为负。差额未核实。")
	}
	rev, profit, cash := m["revenue_ttm_yoy"], m["parent_net_profit_ttm_yoy"], m["operating_cash_flow_ttm_yoy"]
	// A sign change is not a useful comparison of growth speeds.
	comparableGrowth := rev.number != nil && profit.number != nil && rev.Currency != "" && rev.Currency == profit.Currency &&
		profit.number.Cmp(big.NewRat(-1, 1)) > 0 && rev.number.Cmp(big.NewRat(-1, 1)) > 0
	if comparableGrowth {
		title := "收入与归母净利润同比增速相同"
		switch profit.number.Cmp(rev.number) {
		case 1:
			title = "归母净利润增速高于收入"
		case -1:
			title = "归母净利润增速低于收入"
		}
		if profit.number.Sign() < 0 && rev.number.Sign() < 0 {
			title = "收入与归母净利润均下降"
			if profit.number.Cmp(rev.number) < 0 {
				title += "，利润降幅更大"
			}
		} else if profit.number.Sign() < 0 && rev.number.Sign() > 0 {
			title = "收入增长，归母净利润下降"
		}
		text := "最近 12 个月，收入同比 " + rev.Value + "，归母净利润同比 " + profit.Value + "。"
		if profit.number.Cmp(rev.number) != 0 {
			text += "两者相差 " + briefSpread(profit, rev) + "。"
		}
		ids := []string{rev.Anchor, profit.Anchor}
		if cash.number != nil && cash.number.Cmp(big.NewRat(-1, 1)) > 0 && cash.Currency == profit.Currency && cash.number.Cmp(profit.number) != 0 {
			direction := "高于"
			if cash.number.Cmp(profit.number) < 0 {
				direction = "低于"
			}
			text += "经营现金流净额同比 " + cash.Value + "，增速" + direction + "归母净利润 " + briefSpread(cash, profit) + "。"
			ids = append(ids, cash.Anchor)
		}
		growth := briefFinding{title, text, ids}
		if signal["R-03"] {
			b.Findings = append(b.Findings, growth)
		} else {
			b.Findings = append([]briefFinding{growth}, b.Findings...)
		}
	}
	debt, liquid := m["debt_ratio"], m["current_ratio"]
	if signal["R-04"] && debt.number != nil && debt.number.Cmp(big.NewRat(7, 10)) >= 0 {
		b.Findings = append(b.Findings, briefFinding{"负债占比达到关注线", "报告日资产负债率为 " + debt.Value + "，达到项目设定的 70% 提醒线。该阈值不能单独说明偿债能力。", []string{debt.Anchor}})
		b.Questions = append(b.Questions, "未来一年需要偿还多少债务？查借款到期表与受限资金附注，不能只看负债率。")
	}
	if len(b.Findings) > 0 {
		b.Title = b.Findings[0].Title
	} else {
		b.Title = "可比数据不足，先核对可用指标"
	}
	if signal["R-03"] {
		b.Questions = append([]string{checkCash}, b.Questions...)
	}
	if m["gross_margin"].number == nil {
		b.Questions = append(b.Questions, checkMargin)
	} else if comparableGrowth && rev.number.Cmp(profit.number) != 0 {
		b.Questions = append(b.Questions, checkSpread)
	}
	if m["monetary_funds"].number == nil || m["noncurrent_liabilities_due_one_year"].number == nil {
		b.Questions = append(b.Questions, "可用资金或到期债务信息不全，暂不能判断现金能否覆盖近期偿债需求。")
	}
	for _, pair := range [][2]string{{"revenue_ttm", "营业收入"}, {"parent_net_profit_ttm", "归母净利润"}, {"net_profit_ttm", "合并净利润"}, {"operating_cash_flow_ttm", "经营现金流净额"}} {
		f, y := m[pair[0]], m[pair[0]+"_yoy"]
		if f.Anchor == "" {
			continue
		}
		row := briefRow{"最近 12 个月", pair[1], f.Value, "无法确认", []string{f.Anchor}}
		if y.Anchor != "" && (y.number == nil || y.Currency == f.Currency) {
			row.Change = y.Value
			if y.number != nil && y.number.Cmp(big.NewRat(-1, 1)) < 0 && f.number != nil && f.number.Sign() < 0 {
				switch pair[0] {
				case "parent_net_profit_ttm", "net_profit_ttm":
					row.Change = "由盈转亏"
				case "operating_cash_flow_ttm":
					row.Change = "转为净流出"
				}
			}
			row.Anchors = append(row.Anchors, y.Anchor)
		}
		b.Rows = append(b.Rows, row)
	}
	for _, f := range []briefFact{debt, liquid, m["monetary_funds"], m["short_term_borrowings"], m["long_term_borrowings"], m["noncurrent_liabilities_due_one_year"]} {
		if f.Anchor != "" && f.number != nil {
			b.Rows = append(b.Rows, briefRow{"报告日", f.Label, f.Value, "—", []string{f.Anchor}})
		}
	}
}

func (b *financialBrief) cashflow(m map[string]briefFact, charts []any, triggered bool) {
	gap, coverage := m["cashflow_profit_gap"], m["cashflow_profit_coverage"]
	if gap.number == nil || gap.Currency == "" || !strings.Contains(gap.Period, b.Period) || !strings.Contains(gap.Period, "累计") {
		return
	}
	positiveProfit := false
	ids := []string{gap.Anchor}
	title := "累计经营现金流与合并净利润持平"
	if gap.number.Sign() > 0 {
		title = "累计经营现金流高于合并净利润"
	} else if gap.number.Sign() < 0 {
		title = "累计经营现金流低于合并净利润"
	}
	period := strings.TrimSuffix(gap.Period, "，累计期间") + " 累计"
	text := period + "，经营现金流净额减合并净利润为 " + gap.Value + "。"
	for _, item := range charts {
		chart := briefObject(item)
		if str(chart, "metric") != "latest_ytd_cash_profit" {
			continue
		}
		rows := briefArray(chart["rows"])
		if len(rows) != 2 {
			continue
		}
		a, p := briefObject(rows[0]), briefObject(rows[1])
		valid := func(r map[string]any) bool {
			return str(r, "period_end") == b.Period && str(r, "currency") == gap.Currency && str(r, "unit") == "native_currency_unit" && str(r, "state") == "available"
		}
		x, y := briefNumber(str(a, "raw_decimal")), briefNumber(str(p, "raw_decimal"))
		if !valid(a) || !valid(p) || x == nil || y == nil || str(a, "label") != "经营活动净现金流" || str(p, "label") != "合并净利润" || new(big.Rat).Sub(x, y).Cmp(gap.number) != 0 {
			continue
		}
		positiveProfit = y.Sign() > 0
		cash := "经营现金流净额为 " + str(a, "text")
		if triggered && x.Sign() < 0 && y.Sign() > 0 {
			title = "合并净利润为正，经营现金却净流出"
			cash = "经营现金净流出 " + strings.TrimPrefix(str(a, "text"), "-")
		}
		text = period + "，合并净利润为 " + str(p, "text") + "，" + cash + "。两者差额（经营现金流减利润）为 " + gap.Value + "。"
		b.Sources = append(b.Sources, briefSource{gap.Anchor, str(chart, "label"), gap.Period, str(a, "text") + " / " + str(p, "text"), str(a, "raw_decimal") + " / " + str(p, "raw_decimal"), "原币元，经营现金流 / 合并净利润", gap.Currency, str(chart, "chart_id")})
		ttm := m["operating_cash_flow_ttm"]
		if ttm.number != nil && ttm.Currency == gap.Currency && ttm.number.Sign()*x.Sign() < 0 {
			b.cashDetail = "最近 12 个月经营现金流净额为 " + ttm.Value + "。滚动期还包括上财年末的一段时间，因此两种口径的方向可以相反。"
			ids = append(ids, ttm.Anchor)
		}
		break
	}
	if positiveProfit && coverage.number != nil && coverage.number.Sign() > 0 && coverage.Period == gap.Period && coverage.Currency == gap.Currency {
		b.cashDetail += "同期现金流利润覆盖率为 " + coverage.Value + "。"
		ids = append(ids, coverage.Anchor)
	}
	b.cashGap = gap
	b.Findings = append(b.Findings, briefFinding{title, text + b.cashDetail, ids})
}
