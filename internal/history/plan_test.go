package history

import (
	"encoding/json"
	"testing"
)

func sourceObject(raw string) map[string]any { return decodeSource([]byte(raw)) }
func TestUSActualFiscalAnchorsIgnoreLaterComparativeFYLabels(t *testing.T) {
	profile := sourceObject(`{"fiscalYearEnd":"1231","filings":{"recent":{"form":["10-Q","10-K","10-K","10-K"],"reportDate":["2026-06-27","2025-09-27","2024-09-28","2023-09-30"],"accessionNumber":["q326","fy25","fy24","fy23"]}}}`)
	facts := sourceObject(`{"Revenue":{"units":{"USD":[{"start":"2025-09-28","end":"2026-06-27","fy":2026,"fp":"Q3","form":"10-Q","accn":"q326"},{"start":"2025-09-28","end":"2026-06-27","fy":2027,"fp":"Q3","form":"10-Q","accn":"later-comparative"}]}}}`)
	ref, start, value := "raw", "2025-09-28", "100"
	f := Fact{SourceRef: &ref, Start: &start, Value: &value, Basis: "duration"}
	p := Period{End: "2026-06-27", ReportType: "XBRL context: 10-Q"}
	base := FactPlan{State: "unknown", Standard: "us-gaap", Proof: []string{}}
	plan := usPlan(base, p, f, &Envelope{}, profile, &AnalysisEnvelope{}, facts)
	if plan.State != "verified" || plan.FiscalYear != 2026 || plan.Stage != "Q3" || plan.FiscalStart != "2025-09-28" || plan.FiscalEnd != "pending" || plan.Calendar != "weeks:6" {
		t.Fatal(plan)
	}
	start = "2026-03-29"
	if plan := usPlan(base, p, f, &Envelope{}, profile, &AnalysisEnvelope{}, facts); plan.State != "unknown" {
		t.Fatal("single quarter treated as cumulative", plan)
	}
	currentOnly := sourceObject(`{"fiscalYearEnd":"0927","filings":{"recent":{"form":["10-Q"],"reportDate":["2026-06-27"],"accessionNumber":["q326"]}}}`)
	start = "2025-09-28"
	if plan := usPlan(base, p, f, &Envelope{}, currentOnly, &AnalysisEnvelope{}, facts); plan.State != "unknown" {
		t.Fatal("current profile fabricated historical year start")
	}
}
func TestUSFull53WeeksAcceptedButChangedFiscalYearNotGuessed(t *testing.T) {
	ref, start, value := "raw", "2022-09-25", "100"
	f := Fact{SourceRef: &ref, Start: &start, Value: &value, Basis: "duration"}
	base := FactPlan{State: "unknown", Standard: "us-gaap", Proof: []string{}}
	profile := sourceObject(`{"filings":{"recent":{"form":["10-K","10-K","10-K"],"reportDate":["2023-09-30","2022-09-24","2021-09-25"],"accessionNumber":["fy23","fy22","fy21"]}}}`)
	facts := sourceObject(`{"Revenue":{"units":{"USD":[{"start":"2022-09-25","end":"2023-09-30","fy":2023,"fp":"FY","form":"10-K","accn":"fy23"}]}}}`)
	p := Period{End: "2023-09-30", ReportType: "XBRL context: 10-Q"}
	plan := usPlan(base, p, f, &Envelope{}, profile, &AnalysisEnvelope{}, facts)
	if plan.State != "verified" || plan.Stage != "FY" {
		t.Fatal(plan)
	}
	recent := dict(dict(profile["filings"])["recent"])
	recent["reportDate"].([]any)[0] = "2023-12-31"
	dict(dict(dict(facts["Revenue"])["units"])["USD"].([]any)[0])["end"] = "2023-12-31"
	p.End = "2023-12-31"
	if plan := usPlan(base, p, f, &Envelope{}, profile, &AnalysisEnvelope{}, facts); plan.State != "unknown" {
		t.Fatal("fiscal year change ignored", plan)
	}
}
func TestHKActualReportStageMustAgreeAndQuarterIsNeverInvented(t *testing.T) {
	row := map[string]any{"REPORT_DATE": "2025-06-30", "START_DATE": "2025-01-01", "ORIG_FISCAL_YEAR": "2025-12-31", "FISCAL_YEAR": "12-31", "DATE_TYPE_CODE": "002", "REPORT_TYPE": "中报", "ACCOUNT_STANDARD": "IFRS", "STD_ITEM_CODE": "controlled", "ITEM_NAME": "营业额"}
	makeEnvelope := func() *Envelope {
		raw, _ := json.Marshal(map[string]any{"result": map[string]any{"data": []any{row}}})
		return &Envelope{RawBodies: map[string][]byte{"raw": raw}}
	}
	ref, field, label, start, value := "raw", "controlled", "营业额", "2025-01-01", "100"
	f := Fact{SourceRef: &ref, SourceField: &field, SourceLabel: &label, Start: &start, Value: &value, Basis: "duration"}
	p := Period{End: "2025-06-30", ReportType: "中报"}
	base := FactPlan{State: "unknown", Standard: "IFRS", Proof: []string{}}
	if plan := hkPlan(base, p, f, makeEnvelope()); plan.State != "verified" || plan.Stage != "H1" {
		t.Fatal(plan)
	}
	row["DATE_TYPE_CODE"] = "003"
	if plan := hkPlan(base, p, f, makeEnvelope()); plan.State != "unknown" {
		t.Fatal("contradictory quarter promoted")
	}
	row["DATE_TYPE_CODE"] = "002"
	start = "2025-04-01"
	if plan := hkPlan(base, p, f, makeEnvelope()); plan.State != "unknown" {
		t.Fatal("single-quarter flow treated as YTD")
	}
}
