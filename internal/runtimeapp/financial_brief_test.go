package runtimeapp

import (
	"archive/zip"
	"bytes"
	"encoding/json"
	"math/big"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestBriefReader5(t *testing.T) {
	raw, err := os.ReadFile("../../contracts/fixtures/research-reader5-controlled.json")
	if err != nil {
		t.Fatal(err)
	}
	b, err := buildFinancialBrief(raw)
	if err != nil {
		t.Fatal(err)
	}
	if len(b.Rows) < 6 || len(b.Findings) == 0 || len(b.Sources) < 6 || !strings.Contains(b.Provenance, "模拟") {
		t.Fatalf("%+v", b)
	}
	b.Company = "<script>alert(1)</script>"
	for _, format := range []string{"brief", "html", "brief_bundle"} {
		result, err := b.export(format)
		if err != nil {
			t.Fatal(err)
		}
		if format == "brief_bundle" {
			z, err := zip.NewReader(bytes.NewReader(result.Data), int64(len(result.Data)))
			if err != nil || len(z.File) != 3 {
				t.Fatal("invalid archive")
			}
		} else if bytes.Contains(result.Data, []byte("<script>")) || !bytes.Contains(result.Data, []byte(b.Digest)) {
			t.Fatal("unsafe or unbound export")
		}
	}
	var v map[string]any
	json.Unmarshal(raw, &v)
	for _, key := range []string{"reading", "company"} {
		obj := briefObject(v[key])
		obj["unexpected"] = true
		bad, _ := json.Marshal(v)
		if _, err := buildFinancialBrief(bad); err == nil {
			t.Fatal("accepted tampered " + key)
		}
		delete(obj, "unexpected")
	}
}
func TestBriefComparisonBoundaries(t *testing.T) {
	f := func(value, currency string) briefFact {
		return briefFact{briefSource{Currency: currency, Value: value}, briefNumber(value)}
	}
	m := map[string]briefFact{"revenue_ttm_yoy": f("0.119741821874", "CNY"), "parent_net_profit_ttm_yoy": f("0.132233669707", "CNY"), "operating_cash_flow_ttm_yoy": f("0.079483849108", "CNY")}
	b := &financialBrief{}
	b.compose(m, nil, nil, nil)
	if len(b.Findings) != 1 || !strings.Contains(b.Findings[0].Text, "5.27 个百分点") {
		t.Fatal(b)
	}
	m["revenue_ttm_yoy"] = f("0.1", "USD")
	b = &financialBrief{}
	b.compose(m, nil, nil, nil)
	if len(b.Findings) != 0 {
		t.Fatal("mixed currency")
	}
	if briefNumber("NaN") != nil || briefNumber("0").Cmp(big.NewRat(0, 1)) != 0 {
		t.Fatal("bad decimal")
	}
}
func TestBriefReplay(t *testing.T) {
	path := os.Getenv("FINRUN_BRIEF_FIXTURE")
	if path == "" {
		t.Skip("optional frozen report")
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	b, err := buildFinancialBrief(raw)
	if err != nil {
		t.Fatal(err)
	}
	t.Log(b.Company, b.Findings, b.Questions, len(b.Rows))
	if dir := os.Getenv("FINRUN_BRIEF_OUTPUT"); dir != "" {
		if err = os.MkdirAll(dir, 0755); err != nil {
			t.Fatal(err)
		}
		for format, name := range map[string]string{"html": "index.html", "brief": "brief.md", "brief_bundle": "brief.zip"} {
			result, err := b.export(format)
			if err != nil {
				t.Fatal(err)
			}
			if err = os.WriteFile(filepath.Join(dir, name), result.Data, 0644); err != nil {
				t.Fatal(err)
			}
		}
		data, _ := json.MarshalIndent(b, "", "  ")
		if err = os.WriteFile(filepath.Join(dir, "brief.json"), data, 0644); err != nil {
			t.Fatal(err)
		}
	}
}

func TestBriefCashflowPeriods(t *testing.T) {
	const end = "2026-09-30"
	b := &financialBrief{Period: end}
	m := map[string]briefFact{
		"cashflow_profit_gap":     {briefSource{Period: "截至" + end + "累计", Currency: "CNY", Anchor: "gap", Value: "-8元"}, briefNumber("-8")},
		"operating_cash_flow_ttm": {briefSource{Currency: "CNY", Value: "9元", Anchor: "ttm"}, briefNumber("9")},
	}
	row := func(label, raw string) map[string]any {
		return map[string]any{"label": label, "period_end": end, "currency": "CNY", "unit": "native_currency_unit", "state": "available", "raw_decimal": raw, "text": raw + "元"}
	}
	cash := row("经营活动净现金流", "-5")
	charts := []any{map[string]any{"metric": "latest_ytd_cash_profit", "rows": []any{cash, row("合并净利润", "3")}}}
	b.cashflow(m, charts, true)
	if !strings.Contains(b.Findings[0].Text, "净流出 5元") || !strings.Contains(b.Findings[0].Text, "9元") {
		t.Fatal(b.Findings)
	}
	for k, v := range map[string]string{"currency": "USD", "raw_decimal": "-3", "period_end": "2025-09-30"} {
		old := cash[k]
		cash[k] = v
		bad := &financialBrief{Period: end}
		bad.cashflow(m, charts, true)
		if len(bad.Sources) != 0 || len(bad.Findings[0].Anchors) != 1 {
			t.Fatal("mixed basis", k)
		}
		cash[k] = old
	}
}
