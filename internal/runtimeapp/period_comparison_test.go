package runtimeapp

import (
	"archive/zip"
	"bytes"
	"encoding/json"
	"io"
	"strings"
	"testing"

	"finrun/internal/history"
)

func comparisonSample() history.AnalysisInput {
	p := history.AnalysisInput{HistoryHash: strings.Repeat("a", 64), Company: history.Security{Market: "HK", Code: "00123"}, MappingVersion: history.HKMappingVersion, Eligibility: history.Eligibility{State: "nonfinancial"}}
	ref := strings.Repeat("f", 64)
	p.SourceRegistry = map[string]history.SourceRecord{ref: {SHA256: ref}}
	for _, test := range []struct {
		end, start, stage string
		year              int
		amounts           []string
	}{
		{"2025-09-30", "2025-04-01", "H1", 2026, []string{"80", "64", "-6", "-5", "-12", "31", "12"}},
		{"2025-06-30", "2025-04-01", "Q1", 2026, []string{"52", "32", "5", "6", "4", "12", "5"}},
		{"2024-09-30", "2024-04-01", "H1", 2025, []string{"100", "70", "8", "10", "6", "25", "10"}},
		{"2024-06-30", "2024-04-01", "Q1", 2025, []string{"50", "35", "4", "5", "3", "8", "4"}},
	} {
		p.DisplayPeriods = append(p.DisplayPeriods, test.end)
		row := history.AnalysisPeriod{Period: history.Period{End: test.end, Fields: map[string]history.Fact{}}, Plans: map[string]history.FactPlan{}}
		for i, spec := range comparisonFields {
			key := spec.key
			c := "HKD"
			f := history.Fact{Currency: &c, SourceRef: &ref, End: test.end, Value: &test.amounts[i], Basis: "duration", Start: &test.start, AmountUnit: "native_currency_unit"}
			plan := history.FactPlan{State: "verified", Calendar: "calendar:03-31", FiscalYear: test.year, Stage: test.stage, FiscalStart: test.start, Standard: "IFRS", Definition: key + ":item", Scope: "consolidated", Basis: "year_to_date", EvidenceID: "field:" + p.HistoryHash + ":" + test.end + ":" + key}
			if spec.instant {
				plan.Basis = "instant"
				f.Basis = "instant"
				f.Start = nil
			}
			row.Fields[key] = f
			row.Plans[key] = plan
		}
		p.Periods = append(p.Periods, row)
	}
	return p
}
func compareForTest(p history.AnalysisInput) *financialBrief {
	b := &financialBrief{Period: p.DisplayPeriods[0], SourceHash: p.HistoryHash, Version: "finrun-brief.1"}
	b.comparePeriods(p)
	return b
}

func TestEarningsBridgeAndQuarterFromMatchingStatements(t *testing.T) {
	p := comparisonSample()
	b := compareForTest(p)
	if b.Comparison == nil || len(b.Comparison.Rows) != 11 || !strings.Contains(b.Title, "由盈转亏") {
		t.Fatal(b)
	}
	// Gross profit moves from 30 to 16. Revenue contributes -6,
	// the margin contributes -8. Net income falls 15, leaving -1.
	raw := string(b.markdown())
	for _, want := range []string{"减少 14.00 HKD", "毛利减少 6.00 HKD", "毛利减少 8.00 HKD", "其他项目合计影响为 -1.00 HKD",
		"下降 10.00 个百分点", "2025-07-01 至 2025-09-30", "最近单季同比减少 22.00 HKD", "上年同季 4.00 HKD", "缺口同比增加 3.00 HKD", "应收账款余额增长快于累计收入"} {
		if !strings.Contains(raw, want) {
			t.Errorf("missing %q", want)
		}
	}
	sources := map[string]bool{}
	for _, s := range b.Sources {
		if sources[s.Anchor] || !strings.Contains(s.Source, p.HistoryHash) || !strings.Contains(s.Source, strings.Repeat("f", 64)) {
			t.Fatal(s)
		}
		sources[s.Anchor] = true
	}
	check := func(ids []string) {
		if len(ids) < 2 {
			t.Fatal(ids)
		}
		for _, id := range ids {
			if !sources[id] {
				t.Fatal(id)
			}
		}
	}
	for _, r := range b.Comparison.Rows {
		check(r.Anchors)
	}
	for _, f := range b.Findings {
		check(f.Anchors)
	}
	if _, err := sealBrief(b); err != nil {
		t.Fatal(err)
	}
	a, err := b.export("brief_bundle")
	if err != nil {
		t.Fatal(err)
	}
	z, err := zip.NewReader(bytes.NewReader(a.Data), int64(len(a.Data)))
	if err != nil {
		t.Fatal(err)
	}
	for _, file := range z.File {
		r, err := file.Open()
		if err != nil {
			t.Fatal(err)
		}
		content, err := io.ReadAll(r)
		r.Close()
		if err != nil || !bytes.Contains(content, []byte("由盈转亏")) || !bytes.Contains(content, []byte("2024-04-01")) || !bytes.Contains(content, []byte(b.Digest)) {
			t.Fatal(file.Name)
		}
		if file.Name == "brief.json" {
			other := &financialBrief{}
			if json.Unmarshal(content, other) != nil || other.Comparison == nil {
				t.Fatal("no comparison")
			}
			other.Digest = ""
			if _, err = sealBrief(other); err != nil || other.Digest != b.Digest {
				t.Fatal("digest mismatch")
			}
		}
	}
}

func TestProfitTransitionsAndZeroBase(t *testing.T) {
	for _, tc := range []struct{ now, old, label string }{
		{"-3", "2", "由盈转亏"}, {"1", "-2", "扭亏为盈"}, {"-1", "-3", "亏损收窄"}, {"-3", "-1", "亏损扩大"},
		{"-1", "0", "由盈亏平衡转为亏损"}, {"0", "-1", "亏损收窄至盈亏平衡"}, {"0", "2", "由盈利降至盈亏平衡"}, {"3", "0", "由盈亏平衡转为盈利"},
	} {
		p := comparisonSample()
		*p.Periods[0].Fields["parent_net_profit"].Value = tc.now
		*p.Periods[2].Fields["parent_net_profit"].Value = tc.old
		b := compareForTest(p)
		if !strings.Contains(b.Title, tc.label) {
			t.Fatal(tc, b.Title)
		}
		for _, r := range b.Comparison.Rows {
			if r.Label == "归母净利润" && (strings.Contains(r.Change, "%") || !strings.Contains(r.Change, tc.label)) {
				t.Fatal(r)
			}
		}
	}
}

func TestComparisonRejectsConflictingSeries(t *testing.T) {
	for _, field := range []string{"currency", "scope", "definition", "calendar", "stage", "standard", "period", "missing", "unit", "unverified", "source", "anchor", "year"} {
		p := comparisonSample()
		key := "operating_cost"
		old := p.Periods[2]
		plan, f := old.Plans[key], old.Fields[key]
		switch field {
		case "currency":
			*f.Currency = "USD"
		case "scope":
			plan.Scope = "parent"
		case "definition":
			plan.Definition = "changed"
		case "calendar":
			plan.Calendar = "calendar:12-31"
		case "stage":
			plan.Stage = "FY"
		case "standard":
			plan.Standard = "other"
		case "period":
			start := "2024-07-01"
			f.Start = &start
		case "missing":
			f.Value = nil
		case "unit":
			f.AmountUnit = "thousands"
		case "unverified":
			plan.State = "unknown"
		case "source":
			f.SourceRef = nil
		case "anchor":
			plan.EvidenceID = "wrong"
		case "year":
			plan.FiscalYear -= 1
		}
		old.Plans[key] = plan
		old.Fields[key] = f
		b := compareForTest(p)
		if b.Comparison == nil || !strings.Contains(b.Title, "由盈转亏") {
			t.Fatal("unrelated series lost", field)
		}
		for _, r := range b.Comparison.Rows {
			if r.Label == "毛利率" || r.Label == "营业成本" || r.Label == "毛利" {
				t.Fatal(field, r)
			}
		}
		if !strings.Contains(string(b.markdown()), "合并净利率") {
			t.Fatal("lost net income comparison")
		}
	}
	p := comparisonSample()
	p.Periods = append(p.Periods, p.Periods[2])
	if compareForTest(p).Comparison != nil {
		t.Fatal("duplicate previous period")
	}
	p = comparisonSample()
	p.Eligibility.State = "financial"
	if compareForTest(p).Comparison != nil {
		t.Fatal("financial company")
	}
}

func TestCashGapUsesConsolidatedIncomeAndQuarterNeedsAdjacentData(t *testing.T) {
	p := comparisonSample()
	*p.Periods[0].Fields["net_profit"].Value = "11"
	*p.Periods[0].Fields["parent_net_profit"].Value = "9"
	p.Periods = p.Periods[:3]
	b := compareForTest(p)
	if !strings.Contains(b.Title, "经营现金净流出") || !strings.Contains(b.Findings[0].Text, "23.00 HKD") || strings.Contains(string(b.markdown()), "最近单季") {
		t.Fatal(b.Findings)
	}
	for _, id := range b.Findings[0].Anchors {
		if strings.Contains(id, "parent_net_profit") {
			t.Fatal(id)
		}
	}
	*p.Periods[2].Fields["revenue"].Value = "0"
	b = compareForTest(p)
	for _, r := range b.Comparison.Rows {
		if r.Label == "毛利率" || r.Label == "合并净利率" || (r.Label == "营业收入" && strings.Contains(r.Change, "%")) {
			t.Fatal(r)
		}
	}
}

func TestWeeklyAndUnmatchedFiscalWindows(t *testing.T) {
	p := comparisonSample()
	for i := range p.Periods {
		for key, plan := range p.Periods[i].Plans {
			plan.Calendar = "weeks:Saturday"
			if i == 2 {
				plan.FiscalStart = "2024-03-25"
				f := p.Periods[i].Fields[key]
				if f.Start != nil {
					f.Start = &plan.FiscalStart
					p.Periods[i].Fields[key] = f
				}
			}
			p.Periods[i].Plans[key] = plan
		}
	}
	b := compareForTest(p)
	if b.Comparison != nil || len(b.Notices) != 1 {
		t.Fatal("unequal weekly coverage was treated as comparable")
	}
}

func TestCashGapMergedWithoutLosingRollingContext(t *testing.T) {
	p := comparisonSample()
	b := financialBrief{Period: p.DisplayPeriods[0]}
	b.cashGap = briefFact{briefSource: briefSource{Anchor: "gap", Currency: "HKD"}, number: briefNumber("-7")}
	b.cashDetail = "滚动期为正。"
	b.Findings = []briefFinding{{"仅本期", "本期差额", []string{"gap", "rolling"}}}
	b.comparePeriods(p)
	seen := 0
	for _, f := range b.Findings {
		if f.Title == "仅本期" {
			t.Fatal("duplicated gap")
		}
		if strings.Contains(f.Text, "滚动期为正") && strings.Contains(f.Text, "缺口同比增加") && len(f.Anchors) == 6 {
			seen++
		}
	}
	if seen != 1 {
		t.Fatal(b.Findings)
	}
}

func TestNoGrowthSpeedComparisonAcrossLoss(t *testing.T) {
	b := financialBrief{}
	values := map[string]briefFact{}
	for k, v := range map[string]string{"revenue_ttm_yoy": "0.12", "parent_net_profit_ttm_yoy": "-1.2", "parent_net_profit_ttm": "-10"} {
		values[k] = briefFact{briefSource: briefSource{Anchor: k, Currency: "CNY"}, number: briefNumber(v)}
	}
	b.compose(values, nil, nil, nil)
	if len(b.Findings) != 0 || len(b.Rows) != 1 || b.Rows[0].Change != "由盈转亏" {
		t.Fatal(b)
	}
}
