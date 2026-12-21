package runtimeapp

import (
	"context"
	"encoding/json"
	"finrun/internal/history"
	"finrun/internal/taskstore"
	"math/big"
	"strings"
)

func (r *Runtime) quickResult(ctx context.Context, run taskstore.Run, in taskstore.HistoryInput) (*financialBrief, string, string) {
	a := taskstore.Attempt{Run: run, RunID: run.ID}
	raw, err := r.load(ctx, a, run.SnapshotRef)
	var p history.AnalysisInput
	if err != nil || json.Unmarshal(raw, &p) != nil || p.HistoryHash != in.InputHash || run.SourceMode != "online" || p.Company.Market != run.Market || p.Company.Code != run.CompanyCode || p.Company.Exchange != in.Exchange {
		return nil, "unverified", ""
	}
	if p.Eligibility.State != "nonfinancial" {
		if p.Eligibility.State == "financial" {
			return nil, "display_only", "financial"
		}
		return nil, "display_only", "unconfirmed"
	}
	ref, err := r.operationResult(ctx, a, "history_observation", "tool")
	if err != nil {
		return nil, "unverified", ""
	}
	data, err := r.toolData(ctx, a, ref)
	if err != nil {
		return nil, "unverified", ""
	}
	b, err := quickBrief(p, data, "在线快照")
	if err != nil {
		return nil, "unverified", ""
	}
	r.addDisclosures(run, b)
	return b, "ready", "nonfinancial"
}

func quickAmount(n *big.Rat, c string) string {
	if new(big.Rat).Abs(n).Cmp(big.NewRat(100000000, 1)) < 0 {
		if new(big.Rat).Abs(n).Cmp(big.NewRat(10000, 1)) >= 0 {
			return new(big.Rat).Quo(n, big.NewRat(10000, 1)).FloatString(2) + " 万 " + c
		}
		return n.FloatString(2) + " " + c
	}
	return new(big.Rat).Quo(n, big.NewRat(100000000, 1)).FloatString(2) + " 亿 " + c
}

func quickBrief(p history.AnalysisInput, data map[string]any, source string) (*financialBrief, error) {
	if p.Eligibility.State != "nonfinancial" || p.HistoryHash == "" || str(data, "history_input_hash") != p.HistoryHash || str(data, "schema_version") != "history-metrics.1.0" || len(p.DisplayPeriods) == 0 {
		return nil, invalidBrief
	}
	end := p.DisplayPeriods[0]
	var current history.AnalysisPeriod
	for _, row := range p.Periods {
		if row.End == end {
			current = row
		}
	}
	rows := briefArray(data["periods"])
	if !history.ValidDate(end) || current.End != end || len(rows) == 0 || str(briefObject(rows[0]), "period_end") != end {
		return nil, invalidBrief
	}
	metrics := briefObject(briefObject(rows[0])["metrics"])
	b := &financialBrief{Version: "finrun-brief.1", SourceHash: p.HistoryHash, Company: strings.Join([]string{p.Company.Name, p.Company.Market, p.Company.Code}, " · "), Period: end, Provenance: source + " · 基础速读 · 未调用模型 · " + p.ObservedAt}
	m := map[string]briefFact{}
	for _, item := range [][2]string{{"revenue_ttm", "营业收入"}, {"parent_net_profit_ttm", "归母净利润"}, {"net_profit_ttm", "合并净利润"}, {"operating_cash_flow_ttm", "经营现金流净额"}, {"debt_ratio", "资产负债率"}, {"current_ratio", "流动比率"}, {"gross_margin", "毛利率"}, {"cashflow_profit_coverage", "现金流利润覆盖率"}} {
		for _, suffix := range []string{"", "_yoy"} {
			key := item[0] + suffix
			if suffix != "" && !strings.HasSuffix(item[0], "_ttm") {
				continue
			}
			v := briefObject(metrics[key])
			if str(v, "metric_id") != key || str(v, "period_end") != end || str(v, "formula_id") != "history-metrics.1.0:"+key {
				return nil, invalidBrief
			}
			period := end + " 报告日"
			label := item[1]
			if strings.Contains(key, "_ttm") {
				period = "截至 " + end + " 的最近 12 个月"
			}
			if suffix != "" {
				label += "同比"
			}
			if key == "cashflow_profit_coverage" || key == "gross_margin" {
				intervals := briefArray(v["intervals"])
				if len(intervals) == 0 {
					continue
				}
				period = str(briefObject(intervals[0]), "period_start") + "至" + end + "，累计期间"
			}
			raw, c, unit := str(v, "value_decimal"), str(v, "currency"), str(v, "unit")
			n := briefNumber(raw)
			value := "无法确认"
			if str(v, "state") == "available" {
				if n == nil || c == "" {
					return nil, invalidBrief
				}
				switch {
				case strings.HasSuffix(key, "_ttm"):
					if unit != "native_currency_unit" {
						return nil, invalidBrief
					}
					value = quickAmount(n, c)
				case unit != "ratio":
					return nil, invalidBrief
				case key == "current_ratio" || key == "cashflow_profit_coverage":
					value = n.FloatString(3) + " 倍"
				default:
					value = new(big.Rat).Mul(n, big.NewRat(100, 1)).FloatString(2) + "%"
				}
			} else if str(v, "state") != "unknown" || n != nil {
				return nil, invalidBrief
			}
			deps := []string{}
			for _, d := range briefArray(v["dependencies"]) {
				if id, ok := d.(string); ok {
					deps = append(deps, id)
				}
			}
			if n != nil && len(deps) == 0 {
				return nil, invalidBrief
			}
			s := briefSource{key, label, period, value, raw, unit, c, str(v, "formula_id") + " " + str(v, "reason") + " " + strings.Join(deps, ", ")}
			m[key] = briefFact{s, n}
			b.Sources = append(b.Sources, s)
		}
	}
	var charts []any
	// Only compare verified consolidated amounts over the identical YTD interval.
	cash, profit := current.Fields["operating_cash_flow"], current.Fields["net_profit"]
	cp, pp := current.Plans["operating_cash_flow"], current.Plans["net_profit"]
	if cp.State == "verified" && pp.State == "verified" && cp.Basis == "year_to_date" && pp.Basis == cp.Basis && cp.Calendar != "" && cp.Calendar == pp.Calendar && cp.Standard != "" && cp.Standard == pp.Standard && cp.Scope == "consolidated" && cp.Scope == pp.Scope && cash.Currency != nil && profit.Currency != nil && *cash.Currency == *profit.Currency && cash.AmountUnit == "native_currency_unit" && profit.AmountUnit == cash.AmountUnit && cash.Start != nil && profit.Start != nil && *cash.Start == *profit.Start && cash.End == end && profit.End == end && cash.Value != nil && profit.Value != nil {
		x, y := briefNumber(*cash.Value), briefNumber(*profit.Value)
		if x == nil || y == nil {
			return nil, invalidBrief
		}
		diff := new(big.Rat).Sub(x, y)
		c := *cash.Currency
		places := func(raw string) int { _, f, _ := strings.Cut(raw, "."); return len(f) }
		raw := diff.FloatString(max(places(*cash.Value), places(*profit.Value)))
		s := briefSource{"cashflow_profit_gap", "经营现金流减合并净利润", *cash.Start + "至" + end + "，累计期间", quickAmount(diff, c), raw, cash.AmountUnit, c, cp.EvidenceID + " − " + pp.EvidenceID}
		m[s.Anchor] = briefFact{s, diff}
		b.Sources = append(b.Sources, s)
		row := func(label, raw string, n *big.Rat) any {
			return map[string]any{"period_end": end, "currency": c, "unit": cash.AmountUnit, "state": "available", "raw_decimal": raw, "label": label, "text": quickAmount(n, c)}
		}
		charts = []any{map[string]any{"metric": "latest_ytd_cash_profit", "label": "累计经营现金流与合并净利润", "chart_id": s.Source, "rows": []any{row("经营活动净现金流", *cash.Value, x), row("合并净利润", *profit.Value, y)}}}
	}
	if p.Company.Market == "CN" {
		for _, entry := range [][2]string{{"monetary_funds", "货币资金"}, {"short_term_borrowings", "短期借款"}, {"long_term_borrowings", "长期借款"}, {"noncurrent_liabilities_due_one_year", "一年内到期的非流动负债"}} {
			key := entry[0]
			plan, f := current.Plans[key], current.Fields[key]
			if plan.State != "verified" || plan.Basis != "instant" || plan.Scope != "consolidated" || plan.Standard == "" || plan.Standard != current.Plans["total_assets"].Standard || plan.EvidenceID == "" || f.AmountUnit != "native_currency_unit" || f.Currency == nil || *f.Currency != "CNY" || f.End != end || f.Value == nil {
				continue
			}
			n := briefNumber(*f.Value)
			if n == nil || n.Sign() < 0 {
				continue
			}
			src := briefSource{key, entry[1], end + " 报告日", quickAmount(n, "CNY"), *f.Value, f.AmountUnit, "CNY", plan.EvidenceID}
			b.Sources = append(b.Sources, src)
			m[key] = briefFact{src, n}
		}
	}
	b.compose(m, charts, briefArray(data["rules"]), metrics)
	funds, short, due := m["monetary_funds"], m["short_term_borrowings"], m["noncurrent_liabilities_due_one_year"]
	if funds.number != nil && short.number != nil && due.number != nil {
		amount := new(big.Rat).Add(short.number, due.number)
		if funds.number.Cmp(amount) < 0 {
			b.Findings = append(b.Findings, briefFinding{"货币资金低于两项近期债务合计", "报告日货币资金 " + funds.Value + "，短期借款与一年内到期的非流动负债合计 " + quickAmount(amount, "CNY") + "。需另查受限资金、授信及还款安排，不能据此认定违约。", []string{funds.Anchor, short.Anchor, due.Anchor}})
		}
	}
	b.workingCapital(p, current)
	b.trends(p, rows)
	if len(b.Findings) > 0 {
		b.Title = b.Findings[0].Title
	}
	if len(b.Findings) == 0 {
		for _, row := range b.Rows {
			f := m[row.Anchors[0]]
			if f.number == nil {
				continue
			}
			text := row.Group + "，" + row.Label + "为 " + row.Value
			if len(row.Anchors) > 1 && m[row.Anchors[1]].number != nil {
				text += "，同比 " + row.Change
			}
			b.Title = row.Label + "可核实，其他可比数据有限"
			b.Findings = append(b.Findings, briefFinding{b.Title, text + "。现有数据不足以比较收入、利润与现金流的增长情况。", row.Anchors})
			break
		}
	}
	if len(b.Findings) == 0 {
		b.Title = "暂无可核实的核心指标"
		b.Questions = []string{"本期缺少可比金额或完整财务期间，不能据此判断增长和偿债情况。请查看原始字段及缺失原因。"}
	}
	if len(b.Rows) == 0 {
		return nil, invalidBrief
	}
	return sealBrief(b)
}
