package runtimeapp

import (
	"finrun/internal/history"
	"math/big"
	"strconv"
)

// Only compare verified consolidated amounts from matching CN fiscal stages.
// A balance is a point-in-time stock. It is never subtracted from a flow.
func (b *financialBrief) workingCapital(p history.AnalysisInput, current history.AnalysisPeriod) {
	if p.Company.Market != "CN" || !history.ValidDate(current.End) {
		return
	}
	year, _ := strconv.Atoi(current.End[:4])
	priorEnd := strconv.Itoa(year-1) + current.End[4:]
	var prior history.AnalysisPeriod
	for _, period := range p.Periods {
		if period.End == priorEnd {
			prior = period
		}
	}
	if prior.End == "" {
		return
	}
	base := current.Plans["revenue"]
	if base.Standard == "" || base.Stage == "" || base.Calendar != "calendar:12-31" {
		return
	}
	type change struct {
		now, prior string
		rate       *big.Rat
		ids        []string
	}
	values := map[string]change{}
	for _, spec := range [][3]string{{"revenue", "营业收入", "year_to_date"}, {"parent_net_profit", "归母净利润", "year_to_date"}, {"operating_cash_flow", "经营现金流净额", "year_to_date"}, {"accounts_receivable", "应收账款", "instant"}, {"inventory", "存货", "instant"}} {
		key, label, basis := spec[0], spec[1], spec[2]
		var amounts []*big.Rat
		var sources []briefSource
		var ids []string
		for i, row := range []history.AnalysisPeriod{current, prior} {
			f, plan := row.Fields[key], row.Plans[key]
			if plan.State != "verified" || plan.Scope != "consolidated" || plan.Basis != basis || plan.Stage != base.Stage || plan.Calendar != base.Calendar || plan.Standard != base.Standard || plan.Definition == "" || plan.Definition != current.Plans[key].Definition || plan.FiscalYear != year-i || plan.EvidenceID == "" || f.Currency == nil || *f.Currency != "CNY" || f.AmountUnit != "native_currency_unit" || f.End != row.End || f.Value == nil {
				break
			}
			period := row.End
			if basis == "year_to_date" {
				if f.Start == nil || *f.Start != row.End[:4]+"-01-01" {
					break
				}
				period = *f.Start + "至" + row.End
			}
			n := briefNumber(*f.Value)
			if n == nil {
				break
			}
			id := "same_stage_" + key + "_" + row.End
			ids = append(ids, id)
			amounts = append(amounts, n)
			sources = append(sources, briefSource{id, label, period, quickAmount(n, "CNY"), *f.Value, f.AmountUnit, "CNY", plan.EvidenceID})
		}
		if len(amounts) != 2 {
			continue
		}
		a, z := amounts[0], amounts[1]
		item := change{sources[0].Value, sources[1].Value, nil, ids}
		delta := "基数非正"
		if z.Sign() > 0 {
			item.rate = new(big.Rat).Quo(new(big.Rat).Sub(a, z), z)
			delta = new(big.Rat).Mul(item.rate, big.NewRat(100, 1)).FloatString(2) + "%"
		}
		if key == "parent_net_profit" && a.Sign()*z.Sign() < 0 {
			delta = "由盈转亏"
			if a.Sign() > 0 {
				delta = "扭亏为盈"
			}
			b.Findings = append(b.Findings, briefFinding{"累计归母净利润" + delta, "上年同期 " + sources[1].Value + "，本期累计 " + sources[0].Value + "。请核对减值、费用和非经常性损益。", ids})
		}
		if key == "operating_cash_flow" && a.Sign()*z.Sign() < 0 {
			delta = "转为净流出"
			if a.Sign() > 0 {
				delta = "转为净流入"
			}
		}
		values[key] = item
		group := "本年累计"
		if basis == "instant" {
			group = "期末余额"
		}
		b.Rows = append(b.Rows, briefRow{group, label, sources[0].Value, delta, ids})
		b.Sources = append(b.Sources, sources...)
	}
	rev := values["revenue"]
	for _, pair := range [][2]string{{"accounts_receivable", "应收账款"}, {"inventory", "存货"}} {
		x := values[pair[0]]
		if rev.rate == nil || x.rate == nil || x.rate.Sign() <= 0 || x.rate.Cmp(rev.rate) <= 0 {
			continue
		}
		label := pair[1]
		question := "下期核对应收账款账龄、坏账准备及实际收款。"
		if pair[0] == "inventory" {
			question = "下期核对存货构成、周转及跌价准备。"
		}
		b.Findings = append(b.Findings, briefFinding{label + "余额增长快于累计收入", "期末" + label + "从上年同期的 " + x.prior + " 增至 " + x.now + "，同比增长 " + new(big.Rat).Mul(x.rate, big.NewRat(100, 1)).FloatString(2) + "%，高于累计收入同比增速 " + briefSpread(briefFact{number: x.rate}, briefFact{number: rev.rate}) + "。余额与期间收入的增速差仅供核查，不能直接认定减值或现金流变化原因。", append(x.ids, rev.ids...)})
		b.Questions = append(b.Questions, question)
	}
}
