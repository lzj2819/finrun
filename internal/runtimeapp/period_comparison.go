package runtimeapp

import (
	"math/big"
	"strings"
	"time"

	"finrun/internal/history"
)

// These are deterministic comparisons of frozen statements. Keep them separate
// from reviewed model claims, monitoring rules and company quotations.
type briefComparison struct {
	Stage, Current, Prior, Currency string
	Rows                            []comparisonRow
	Limits                          []string `json:"Limits,omitempty"`
	Highlights                      int
}

type comparisonRow struct {
	Label, Prior, Current, Change string
	Anchors                       []string
}

type periodValue struct {
	plan   history.FactPlan
	source briefSource
	end    string
	amount *big.Rat
}

type periodPair struct {
	now, old periodValue
}

var comparisonFields = []struct {
	key, label string
	instant    bool
}{
	{"revenue", "营业收入", false}, {"operating_cost", "营业成本", false},
	{"parent_net_profit", "归母净利润", false}, {"net_profit", "合并净利润", false},
	{"operating_cash_flow", "经营现金流净额", false},
	{"accounts_receivable", "应收账款余额", true}, {"inventory", "存货余额", true},
}

var stageNames = map[string]string{"Q1": "一季度", "H1": "上半年", "Q3": "前三季度", "FY": "全年"}

func diffRat(a, b *big.Rat) *big.Rat { return new(big.Rat).Sub(a, b) }
func absRat(a *big.Rat) *big.Rat     { return new(big.Rat).Abs(a) }
func asPercent(n *big.Rat) string {
	return new(big.Rat).Mul(n, big.NewRat(100, 1)).FloatString(2) + "%"
}
func points(n *big.Rat) string {
	dir := "上升"
	if n.Sign() == 0 {
		return "持平"
	}
	if n.Sign() < 0 {
		dir = "下降"
	}
	return dir + " " + briefSpread(briefFact{number: n}, briefFact{number: new(big.Rat)})
}
func amountChange(n *big.Rat, c string) string {
	if n.Sign() == 0 {
		return "持平"
	}
	direction := "增加 "
	if n.Sign() < 0 {
		direction = "减少 "
	}
	return direction + quickAmount(absRat(n), c)
}
func (p periodPair) delta() *big.Rat { return diffRat(p.now.amount, p.old.amount) }
func (p periodPair) growth() *big.Rat {
	if p.old.amount.Sign() <= 0 {
		return nil
	}
	return new(big.Rat).Quo(p.delta(), p.old.amount)
}
func (p periodPair) anchors() []string { return []string{p.now.source.Anchor, p.old.source.Anchor} }
func (p periodPair) comparable(q periodPair) bool {
	return p.now.plan.FiscalYear == q.now.plan.FiscalYear && p.now.plan.Stage == q.now.plan.Stage &&
		p.now.plan.Standard == q.now.plan.Standard && p.now.plan.Calendar == q.now.plan.Calendar &&
		p.now.source.Currency == q.now.source.Currency && p.now.end == q.now.end && p.old.end == q.old.end &&
		p.now.plan.FiscalStart == q.now.plan.FiscalStart && p.old.plan.FiscalStart == q.old.plan.FiscalStart
}

func periodOperand(p history.AnalysisInput, row history.AnalysisPeriod, key, label string, instant bool) (periodValue, bool) {
	f, plan := row.Fields[key], row.Plans[key]
	if !history.ValidDate(row.End) || f.End != row.End || f.Value == nil || f.Currency == nil || *f.Currency == "" ||
		f.AmountUnit != "native_currency_unit" || plan.State != "verified" || plan.Scope != "consolidated" ||
		plan.Calendar == "" || plan.Standard == "" || plan.Definition == "" || plan.FiscalYear < 1 ||
		!history.ValidDate(plan.FiscalStart) || plan.FiscalStart > row.End || stageNames[plan.Stage] == "" ||
		plan.EvidenceID != "field:"+p.HistoryHash+":"+row.End+":"+key || f.SourceRef == nil || *f.SourceRef == "" ||
		(p.Company.Market == "CN" && *f.Currency != "CNY") ||
		(p.Company.Market == "HK" && key == "revenue" && p.MappingVersion == history.LegacyMappingVersion) {
		return periodValue{}, false
	}
	if r, ok := p.SourceRegistry[*f.SourceRef]; !ok || r.SHA256 != *f.SourceRef {
		return periodValue{}, false
	}
	interval := row.End + " 期末"
	if instant {
		if plan.Basis != "instant" || f.Basis != "instant" || f.Start != nil {
			return periodValue{}, false
		}
	} else {
		if plan.Basis != "year_to_date" || f.Basis != "duration" || f.Start == nil || *f.Start != plan.FiscalStart {
			return periodValue{}, false
		}
		interval = *f.Start + " 至 " + row.End
	}
	n := briefNumber(*f.Value)
	if n == nil || (instant && n.Sign() < 0) {
		return periodValue{}, false
	}
	src := briefSource{"same_stage_" + key + "_" + row.End, label, interval, quickAmount(n, *f.Currency), *f.Value, f.AmountUnit, *f.Currency,
		plan.EvidenceID + " · " + plan.Definition + " · SHA-256 " + *f.SourceRef}
	return periodValue{plan, src, row.End, n}, true
}

// Match by filing stage, not a fixed number of rows or a calendar quarter.
// Refuse duplicate stages, changed definitions and week-length distortions.
func sameStage(p history.AnalysisInput, current history.AnalysisPeriod, key, label string, instant bool) (periodPair, bool) {
	now, ok := periodOperand(p, current, key, label, instant)
	if !ok {
		return periodPair{}, false
	}
	var old periodValue
	for _, row := range p.Periods {
		plan := row.Plans[key]
		if plan.Stage == now.plan.Stage && plan.FiscalYear == now.plan.FiscalYear && row.End != now.end {
			return periodPair{}, false
		}
		if plan.Stage != now.plan.Stage || plan.FiscalYear != now.plan.FiscalYear-1 {
			continue
		}
		if old.amount != nil || row.End >= now.end || plan.Calendar != now.plan.Calendar || plan.Standard != now.plan.Standard ||
			plan.Definition != now.plan.Definition {
			return periodPair{}, false
		}
		old, ok = periodOperand(p, row, key, label, instant)
		if !ok || old.source.Currency != now.source.Currency {
			return periodPair{}, false
		}
	}
	if old.amount == nil {
		return periodPair{}, false
	}
	if strings.HasPrefix(now.plan.Calendar, "weeks:") {
		if durationDays(now) != durationDays(old) {
			return periodPair{}, false
		}
	} else if now.end[5:] != old.end[5:] || now.plan.FiscalStart[5:] != old.plan.FiscalStart[5:] {
		return periodPair{}, false
	}
	return periodPair{now, old}, true
}
func durationDays(v periodValue) int {
	start, _ := time.Parse(time.DateOnly, v.plan.FiscalStart)
	end, _ := time.Parse(time.DateOnly, v.end)
	return int(end.Sub(start).Hours()/24) + 1
}

func (b *financialBrief) comparePeriods(p history.AnalysisInput) {
	if p.Eligibility.State != "nonfinancial" || p.HistoryHash == "" || len(p.DisplayPeriods) == 0 || p.DisplayPeriods[0] != b.Period {
		return
	}
	var current history.AnalysisPeriod
	for _, row := range p.Periods {
		if row.End == b.Period {
			if current.End != "" {
				return
			}
			current = row
		}
	}
	pairs := map[string]periodPair{}
	var base periodPair
	cmp := &briefComparison{}
	for _, spec := range comparisonFields {
		pair, ok := sameStage(p, current, spec.key, spec.label, spec.instant)
		if !ok {
			continue
		}
		if base.now.amount == nil {
			if spec.instant || spec.key == "operating_cost" {
				continue
			}
			base = pair
			cmp.Stage = stageNames[pair.now.plan.Stage]
			cmp.Current = pair.now.source.Period
			cmp.Prior = pair.old.source.Period
			cmp.Currency = pair.now.source.Currency
		}
		if !pair.comparable(base) {
			continue
		}
		change := amountChange(pair.delta(), cmp.Currency)
		if rate := pair.growth(); rate != nil && pair.now.amount.Sign() >= 0 && rate.Sign() != 0 {
			change += "（" + asPercent(rate) + "）"
		}
		if spec.key == "parent_net_profit" || spec.key == "net_profit" {
			if transition := profitState(pair); transition != "" {
				change = transition + " · " + amountChange(pair.delta(), cmp.Currency)
			}
		}
		pairs[spec.key] = pair
		b.Sources = append(b.Sources, pair.now.source, pair.old.source)
		cmp.Rows = append(cmp.Rows, comparisonRow{spec.label, pair.old.source.Value, pair.now.source.Value, change, pair.anchors()})
	}
	if len(cmp.Rows) == 0 {
		b.Notices = append(b.Notices, "本期与上年同期的累计期间、会计口径或来源证据未能完全匹配，已省略同期拆分。滚动指标按各自的原始口径展示。")
		return
	}
	b.Comparison = cmp
	d := periodAnalysis{brief: b, cmp: cmp, pairs: pairs}
	d.earnings()
	net, hasNet := pairs["net_profit"]
	flow, hasFlow := pairs["operating_cash_flow"]
	outflow := hasNet && hasFlow && flow.now.amount.Sign() < 0 && net.now.amount.Sign() > 0
	if outflow {
		d.cash()
	}
	d.salesAndMargins()
	if !outflow {
		d.cash()
	}
	d.latestQuarter(p)
	d.workingCapital()
	d.finish()
}
