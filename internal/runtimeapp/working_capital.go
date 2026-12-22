package runtimeapp

import (
	"math/big"
	"slices"
	"strings"
	"time"

	"finrun/internal/history"
)

type periodAnalysis struct {
	brief     *financialBrief
	cmp       *briefComparison
	pairs     map[string]periodPair
	findings  []briefFinding
	questions []string
}

func (d *periodAnalysis) add(title, text string, pairs ...periodPair) {
	var ids []string
	for _, p := range pairs {
		for _, id := range p.anchors() {
			if !slices.Contains(ids, id) {
				ids = append(ids, id)
			}
		}
	}
	d.findings = append(d.findings, briefFinding{title, text, ids})
}

func profitState(p periodPair) string {
	a, z := p.now.amount.Sign(), p.old.amount.Sign()
	switch {
	case z > 0 && a < 0:
		return "由盈转亏"
	case z < 0 && a > 0:
		return "扭亏为盈"
	case z > 0 && a == 0:
		return "由盈利降至盈亏平衡"
	case z < 0 && a == 0:
		return "亏损收窄至盈亏平衡"
	case z == 0 && a < 0:
		return "由盈亏平衡转为亏损"
	case z == 0 && a > 0:
		return "由盈亏平衡转为盈利"
	case z < 0 && a < 0:
		switch p.delta().Sign() {
		case 1:
			return "亏损收窄"
		case -1:
			return "亏损扩大"
		default:
			return "亏损持平"
		}
	}
	return ""
}

func (d *periodAnalysis) earnings() {
	p, ok := d.pairs["parent_net_profit"]
	if !ok {
		d.cmp.Limits = append(d.cmp.Limits, "缺少可比的归母净利润，不能判断归母盈亏变化。")
		return
	}
	state := profitState(p)
	if state == "" && p.delta().Sign() >= 0 {
		return
	}
	if state == "" {
		state = "下降"
	}
	c := d.cmp.Currency
	title := d.cmp.Stage + "归母净利润" + state
	text := "归母净利润上年同期 " + p.old.source.Value + "，本期 " + p.now.source.Value + "，" + amountChange(p.delta(), c) + "。"
	if rate := p.growth(); rate != nil && p.now.amount.Sign() > 0 {
		text += "同比下降 " + asPercent(absRat(rate)) + "。"
	}
	refs := []periodPair{p}
	if net, ok := d.pairs["net_profit"]; ok && net.delta().Sign() != p.delta().Sign() {
		text += "同期合并净利润" + amountChange(net.delta(), c) + "，应核对少数股东损益对归属口径的影响。"
		refs = append(refs, net)
	}
	if rev, ok := d.pairs["revenue"]; ok && rev.delta().Sign() != 0 && p.delta().Sign() < 0 {
		verb := "增长"
		if rev.delta().Sign() < 0 {
			verb = "下降"
		}
		title = d.cmp.Stage + "收入" + verb + "，归母净利润" + state
		if rev.delta().Sign() < 0 && state == "下降" {
			title = d.cmp.Stage + "收入与归母净利润均下降"
			if rev.growth() != nil && p.growth() != nil && p.growth().Cmp(rev.growth()) < 0 {
				title += "，利润降幅更大"
			}
		}
		text += "同期营业收入" + amountChange(rev.delta(), c)
		if r := rev.growth(); r != nil && rev.now.amount.Sign() >= 0 {
			text += "（" + asPercent(r) + "）"
		}
		text += "。"
		refs = append(refs, rev)
	}
	d.add(title, text, refs...)
	if p.now.amount.Sign() < 0 {
		d.questions = append(d.questions, "亏损集中在哪些业务？核对分部利润、资产减值和非经常性损益，区分持续经营压力与一次性损失。")
	} else if p.old.amount.Sign() <= 0 && p.now.amount.Sign() > 0 {
		d.questions = append(d.questions, "本期盈利能否延续？对照扣除非经常性损益后的利润和经营现金流，核实是否依靠一次性收益。")
	}
}

// Change in profit = change in revenue × prior margin + current revenue ×
// change in margin. The identity is an arithmetic split, never causal proof.
func (d *periodAnalysis) salesAndMargins() {
	revenue, ok := d.pairs["revenue"]
	if !ok {
		d.cmp.Limits = append(d.cmp.Limits, "缺少同口径收入，无法比较收入和利润率。")
		return
	}
	c := d.cmp.Currency
	if revenue.delta().Sign() < 0 {
		text := "由上年同期 " + revenue.old.source.Value + " 降至 " + revenue.now.source.Value + "，" + amountChange(revenue.delta(), c) + "。"
		if rate := revenue.growth(); rate != nil && revenue.now.amount.Sign() >= 0 {
			text += "同比下降 " + asPercent(absRat(rate)) + "。"
		}
		if parent, ok := d.pairs["parent_net_profit"]; !ok || parent.delta().Sign() >= 0 {
			d.add(d.cmp.Stage+"营业收入下降", text, revenue)
		}
		d.questions = append(d.questions, "收入下降集中在哪些产品或地区？对照分部收入、销量、单价及合并范围变化，核实各项影响。")
	}
	if revenue.now.amount.Sign() <= 0 || revenue.old.amount.Sign() <= 0 {
		d.cmp.Limits = append(d.cmp.Limits, "有一期收入非正，跳过利润率及收入影响拆分。")
		return
	}
	cost, hasCost := d.pairs["operating_cost"]
	net, hasNet := d.pairs["net_profit"]
	parent, hasParent := d.pairs["parent_net_profit"]
	if !hasCost {
		d.cmp.Limits = append(d.cmp.Limits, "营业成本缺少同期可比值，无法判断毛利率的影响。")
	}
	if !hasNet {
		d.cmp.Limits = append(d.cmp.Limits, "缺少可比的合并净利润，无法核对同期净利率及现金流与利润的差额变化。")
	}
	if !hasCost && !hasNet {
		return
	}
	margin := func(label string, a, z *big.Rat, p periodPair) (*big.Rat, *big.Rat) {
		old := new(big.Rat).Quo(z, revenue.old.amount)
		current := new(big.Rat).Quo(a, revenue.now.amount)
		d.cmp.Rows = append(d.cmp.Rows, comparisonRow{label, asPercent(old), asPercent(current), points(diffRat(current, old)), append(revenue.anchors(), p.anchors()...)})
		return old, diffRat(current, old)
	}
	var before, after, priorMargin, marginDelta *big.Rat
	name := "毛利"
	refs := []periodPair{revenue}
	if hasCost {
		before = diffRat(revenue.old.amount, cost.old.amount)
		after = diffRat(revenue.now.amount, cost.now.amount)
		d.cmp.Rows = append(d.cmp.Rows, comparisonRow{"毛利", quickAmount(before, c), quickAmount(after, c), amountChange(diffRat(after, before), c), append(revenue.anchors(), cost.anchors()...)})
		priorMargin, marginDelta = margin("毛利率", after, before, cost)
		refs = append(refs, cost)
	}
	var netChange *big.Rat
	if hasNet {
		old, change := margin("合并净利率", net.now.amount, net.old.amount, net)
		netChange = change
		refs = append(refs, net)
		if !hasCost {
			name = "合并净利"
			after, before = net.now.amount, net.old.amount
			priorMargin, marginDelta = old, change
		}
	}
	total := diffRat(after, before)
	if total.Sign() >= 0 && marginDelta.Sign() >= 0 && (!hasNet || (netChange.Sign() >= 0 && net.delta().Sign() >= 0)) &&
		(!hasParent || parent.delta().Sign() >= 0) && revenue.delta().Sign() >= 0 {
		return
	}
	title := d.cmp.Stage + name + "率" + points(marginDelta)
	sales := new(big.Rat).Mul(revenue.delta(), priorMargin)
	mix := new(big.Rat).Mul(revenue.now.amount, marginDelta)
	profitLabel := "毛利"
	if !hasCost {
		profitLabel = "合并净利润"
	}
	text := profitLabel + amountChange(total, c) + "。按上年同期" + name + "率测算，收入变动对应" + profitLabel + amountChange(sales, c) + "。按本期收入测算，" + name + "率变动对应" + profitLabel + amountChange(mix, c) + "。"
	if hasNet && hasCost {
		residual := diffRat(net.delta(), total)
		if netChange.Sign() < 0 && marginDelta.Sign() >= 0 {
			title = d.cmp.Stage + "毛利率" + points(marginDelta) + "，合并净利率" + points(netChange)
		}
		if residual.Sign() != 0 {
			text += "合并净利润" + amountChange(net.delta(), c) + "。扣除毛利变动，其他项目合计影响为 " + quickAmount(residual, c) + "，尚需分项核实。"
		}
		if residual.Sign() < 0 {
			d.questions = append(d.questions, "毛利之外的净影响为何为负？逐项核对期间费用、减值、投资收益、其他收益及所得税的同比变动。")
		}
	}
	if marginDelta.Sign() < 0 && hasCost {
		d.questions = append(d.questions, "毛利率下滑来自哪里？先核对分产品毛利率和收入占比，再查售价、采购成本及成本列报变化。")
	} else if !hasCost && marginDelta.Sign() < 0 {
		d.questions = append(d.questions, "合并净利率下降涉及哪些项目？先核对营业成本，再查费用、减值和税项明细。")
	}
	d.add(title, text, refs...)
}

func (d *periodAnalysis) cash() {
	cash, ok := d.pairs["operating_cash_flow"]
	if !ok {
		d.cmp.Limits = append(d.cmp.Limits, "经营现金流缺少可比的累计金额，不能判断现金流与利润差额是否扩大。")
		return
	}
	net, ok := d.pairs["net_profit"]
	if !ok {
		return
	}
	a, z := diffRat(cash.now.amount, net.now.amount), diffRat(cash.old.amount, net.old.amount)
	move := diffRat(a, z)
	c := d.cmp.Currency
	d.cmp.Rows = append(d.cmp.Rows, comparisonRow{"经营现金流减合并净利润", quickAmount(z, c), quickAmount(a, c), amountChange(move, c), append(cash.anchors(), net.anchors()...)})
	if a.Sign() >= 0 && !(cash.delta().Sign() < 0 && net.delta().Sign() > 0) {
		return
	}
	title := d.cmp.Stage + "经营现金流低于合并净利润"
	switch {
	case cash.now.amount.Sign() < 0 && net.now.amount.Sign() > 0:
		title = d.cmp.Stage + "合并净利润为正，经营现金净流出"
	case cash.delta().Sign() < 0 && net.delta().Sign() > 0:
		title = d.cmp.Stage + "合并净利润上升，经营现金流下降"
	case z.Sign() < 0 && move.Sign() < 0:
		title = d.cmp.Stage + "经营现金流相对利润的缺口扩大"
	case z.Sign() < 0 && move.Sign() > 0:
		title = d.cmp.Stage + "经营现金流仍低于利润，缺口收窄"
	}
	text := "经营现金流净额 " + cash.now.source.Value + "，同比" + amountChange(cash.delta(), c) + "。合并净利润 " + net.now.source.Value + "，同比" + amountChange(net.delta(), c) + "。"
	if z.Sign() < 0 && a.Sign() < 0 {
		text += "经营现金流与利润的缺口由 " + quickAmount(absRat(z), c) + " 变为 " + quickAmount(absRat(a), c) + "。"
	} else {
		text += "经营现金流减合并净利润的差额由 " + quickAmount(z, c) + " 变为 " + quickAmount(a, c) + "。"
	}
	if a.Sign() < 0 && z.Sign() < 0 && move.Sign() != 0 {
		text += "缺口同比" + amountChange(new(big.Rat).Neg(move), c) + "。"
	}
	d.add(title, text, cash, net)
	b := d.brief
	if b.cashGap.number != nil && b.cashGap.Currency == c && b.cashGap.number.Cmp(a) == 0 {
		for i, old := range b.Findings {
			if len(old.Anchors) == 0 || old.Anchors[0] != b.cashGap.Anchor {
				continue
			}
			fresh := &d.findings[len(d.findings)-1]
			fresh.Text += b.cashDetail
			fresh.Anchors = append(fresh.Anchors, old.Anchors...)
			b.Findings = slices.Delete(b.Findings, i, i+1)
			break
		}
	}
	d.questions = append(d.questions, "现金流与利润的差额如何形成？对照现金流量表补充资料，核实折旧、减值、存货及经营性应收和应付项目的调节金额。")
}

// Balance movements are leads for follow-up, never components of a cash bridge.
func (d *periodAnalysis) workingCapital() {
	rev, ok := d.pairs["revenue"]
	if !ok || rev.growth() == nil {
		return
	}
	for _, key := range []string{"accounts_receivable", "inventory"} {
		x, ok := d.pairs[key]
		if !ok || x.growth() == nil || x.delta().Sign() <= 0 || x.growth().Cmp(rev.growth()) <= 0 {
			continue
		}
		label := x.now.source.Label
		text := "期末" + label + "从上年同期的 " + x.old.source.Value + " 增至 " + x.now.source.Value + "，同比增长 " + asPercent(x.growth()) + "，高于累计收入增速 " + briefSpread(briefFact{number: x.growth()}, briefFact{number: rev.growth()}) + "。余额变动不能直接解释经营现金流差额。"
		d.add(label+"增长快于累计收入", text, x, rev)
		if key == "inventory" {
			d.questions = append(d.questions, "存货增加集中在哪些品类？核对原材料、在产品、产成品、周转情况和跌价准备。")
		} else {
			d.questions = append(d.questions, "应收账款能否按期收回？核对账龄、坏账准备、信用政策和期后回款。")
		}
	}
}

func (d *periodAnalysis) finish() {
	b := d.brief
	if len(d.findings) > 0 {
		// Keep longer-horizon findings explicitly separate from fiscal-stage results.
		for i, f := range b.Findings {
			if strings.HasPrefix(f.Text, "最近 12 个月") {
				b.Findings[i].Title = "最近 12 个月" + f.Title
			}
		}
		d.cmp.Highlights = len(d.findings)
		b.Findings = append(d.findings, b.Findings...)
		b.Title = b.Findings[0].Title
	}
	for _, q := range b.Questions {
		if q == checkMargin && (len(d.questions) > 0 || d.pairs["operating_cost"].now.amount != nil) ||
			q == checkSpread && len(d.questions) > 0 || q == checkCash && d.pairs["operating_cash_flow"].now.amount != nil && d.pairs["net_profit"].now.amount != nil {
			continue
		}
		d.questions = append(d.questions, q)
	}
	b.Questions = d.questions
}

// Derive one quarter only from two adjacent verified YTD stages for each
// fiscal year. A half-year disclosure alone never counts as a quarter.
func (d *periodAnalysis) latestQuarter(p history.AnalysisInput) {
	for _, key := range []string{"revenue", "parent_net_profit"} {
		pair, ok := d.pairs[key]
		if !ok {
			continue
		}
		previous := map[string]string{"H1": "Q1", "Q3": "H1", "FY": "Q3"}[pair.now.plan.Stage]
		if previous == "" {
			continue
		}
		var row history.AnalysisPeriod
		for _, r := range p.Periods {
			pl := r.Plans[key]
			if pl.Stage == previous && pl.FiscalYear == pair.now.plan.FiscalYear {
				if row.End != "" {
					return
				}
				row = r
			}
		}
		if row.End == "" {
			continue
		}
		base, ok := sameStage(p, row, key, pair.now.source.Label, false)
		if !ok || base.now.source.Currency != pair.now.source.Currency || base.now.plan.Calendar != pair.now.plan.Calendar ||
			base.now.plan.Standard != pair.now.plan.Standard || base.now.plan.Definition != pair.now.plan.Definition ||
			base.now.plan.FiscalStart != pair.now.plan.FiscalStart || base.old.plan.FiscalStart != pair.old.plan.FiscalStart {
			continue
		}
		length := durationDays(pair.now) - durationDays(base.now)
		if length < 80 || length > 100 || durationDays(pair.old)-durationDays(base.old) < 80 || durationDays(pair.old)-durationDays(base.old) > 100 {
			continue
		}
		now := diffRat(pair.now.amount, base.now.amount)
		old := diffRat(pair.old.amount, base.old.amount)
		delta := diffRat(now, old)
		if delta.Sign() >= 0 && pair.delta().Sign() >= 0 {
			continue
		}
		start, _ := time.Parse(time.DateOnly, base.now.end)
		c, label := d.cmp.Currency, pair.now.source.Label
		title := "最近单季" + label
		switch {
		case key == "parent_net_profit" && now.Sign() < 0 && old.Sign() > 0:
			title += "由盈转亏"
		case delta.Sign() < 0 && base.delta().Sign() >= 0:
			title += "同比下降，此前累计未降"
		case delta.Sign() >= 0:
			title += "同比未降，累计仍下降"
		default:
			title += "仍低于上年同期"
		}
		text := start.AddDate(0, 0, 1).Format(time.DateOnly) + " 至 " + pair.now.end + " 的" + label + "为 " + quickAmount(now, c) + "，上年同季 " + quickAmount(old, c) + "。截至 " + base.now.end + " 累计同比" + amountChange(base.delta(), c) + "，最近单季同比" + amountChange(delta, c) + "。"
		d.add(title, text, pair, base)
		d.brief.Sources = append(d.brief.Sources, base.now.source, base.old.source)
	}
}
