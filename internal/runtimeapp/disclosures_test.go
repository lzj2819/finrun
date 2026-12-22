package runtimeapp

import (
	"encoding/json"
	"finrun/internal/history"
	"finrun/internal/snapshot"
	"finrun/internal/taskstore"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestDisclosureOverlay(t *testing.T) {
	dir := t.TempDir()
	run := taskstore.Run{CompanyCode: "601668", AnalysisRef: strings.Repeat("a", 64), SourceMode: "online", Market: "CN"}
	d := disclosureNotes{Schema: "finrun-disclosure.1", Analysis: run.AnalysisRef, Code: "601668", Company: "甲", Period: "2026-09-30", Disclosed: "2026-10-31T00:00:00+08:00", URL: "https://static.cninfo.com.cn/finalpage/2026-10-31/123.PDF", PDF: strings.Repeat("b", 64), Pages: []int{4}, Total: 9, Items: []disclosureItem{{Topic: "cash", Page: 4, Section: "财务数据", Quote: "回款减少", Note: "仅同比"}}}
	for _, test := range []string{"ok", "tamper", "page", "period", "issuer", "origin", "sample", "snapshot"} {
		x := d
		a := run
		switch test {
		case "page":
			x.Pages = []int{3}
		case "issuer":
			x.Company = "乙"
		case "period":
			x.Period = "2025-09-30"
		case "origin":
			x.URL = "https://example.org/a.PDF"
		case "sample":
			a.SourceMode = "sample"
		case "snapshot":
			x.Analysis = strings.Repeat("f", 64)
		}
		raw, _ := json.Marshal(x)
		obj, _ := snapshot.DecodeObject(raw)
		delete(obj, "checksum")
		x.Checksum, _ = agentHash(obj)
		raw, _ = json.Marshal(x)
		if test == "tamper" {
			raw = []byte(strings.ReplaceAll(string(raw), "回款减少", "回款增加"))
		}
		if err := os.WriteFile(filepath.Join(dir, run.AnalysisRef+".disclosures-v1.json"), raw, 0600); err != nil {
			t.Fatal(err)
		}
		b := financialBrief{Company: "甲 · CN · 601668", Period: d.Period, Digest: "original"}
		attachNotes(dir, a, &b)
		if (b.Disclosures != nil) != (test == "ok") || (b.Digest != "original") != (test == "ok") {
			t.Fatal(test)
		}
	}
}

func TestSameStageBoundaries(t *testing.T) {
	var p history.AnalysisInput
	p.HistoryHash = strings.Repeat("a", 64)
	p.Eligibility.State = "nonfinancial"
	p.DisplayPeriods = []string{"2026-09-30", "2025-09-30"}
	ref := strings.Repeat("c", 64)
	p.SourceRegistry = map[string]history.SourceRecord{ref: {SHA256: ref}}
	p.Company.Market = "CN"
	currency := "CNY"
	for i, end := range []string{"2026-09-30", "2025-09-30"} {
		period := history.AnalysisPeriod{Period: history.Period{End: end, Fields: map[string]history.Fact{}}, Plans: map[string]history.FactPlan{}}
		for name, amounts := range map[string][]string{"revenue": {"110", "100"}, "accounts_receivable": {"125", "100"}, "parent_net_profit": {"-10", "20"}} {
			amount := amounts[i]
			start := end[:4] + "-01-01"
			basis := "year_to_date"
			if name == "accounts_receivable" {
				basis = "instant"
			}
			period.Fields[name] = history.Fact{End: end, Value: &amount, Currency: &currency, Start: &start, Basis: "duration", SourceRef: &ref, AmountUnit: "native_currency_unit"}
			if basis == "instant" {
				f := period.Fields[name]
				f.Start = nil
				f.Basis = "instant"
				period.Fields[name] = f
			}
			period.Plans[name] = history.FactPlan{State: "verified", Calendar: "calendar:12-31", Scope: "consolidated", Definition: name, Standard: "cn", Stage: "Q3", FiscalYear: 2026 - i, Basis: basis, FiscalStart: start, EvidenceID: "field:" + p.HistoryHash + ":" + end + ":" + name}
		}
		p.Periods = append(p.Periods, period)
	}
	b := financialBrief{Period: p.DisplayPeriods[0]}
	b.comparePeriods(p)
	if len(b.Findings) != 2 || !strings.Contains(b.Findings[0].Title, "由盈转亏") || !strings.Contains(b.Findings[1].Text, "15.00 个百分点") {
		t.Fatal(b.Findings)
	}
	currency = "USD"
	b = financialBrief{Period: p.DisplayPeriods[0]}
	b.comparePeriods(p)
	if b.Comparison != nil || len(b.Findings) != 0 {
		t.Fatal("unexpected currency")
	}
}

func TestHistoryFailureOnlyPublishesKnownCodes(t *testing.T) {
	for _, code := range []string{"DATA_PERIOD_MISMATCH", "SOURCE_RESPONSE_TOO_LARGE", "HISTORY_PERIOD_UNCONFIRMED", "DATA_VERSION_AMBIGUOUS", "LATEST_DATA_PENDING", "SOURCE_RATE_LIMITED"} {
		if publicHistoryFailure(code) != code {
			t.Fatal(code)
		}
	}
	for _, code := range []string{"unknown", "error: provider details", "DATA_PERIOD_MISMATCH details"} {
		if publicHistoryFailure(code) != "" {
			t.Fatal("raw failure exposed")
		}
	}
}
