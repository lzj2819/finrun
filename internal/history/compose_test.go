package history

import (
	"encoding/json"
	"testing"
)

func TestComposePreservesOriginalFinancialView(t *testing.T) {
	for _, market := range []string{"cn", "hk", "us"} {
		t.Run(market, func(t *testing.T) {
			a, err := ValidateAnalysis(fixture(t, "history-analysis-"+market+"-controlled.json"))
			if err != nil {
				t.Fatal(err)
			}
			c := a.History.Dataset.Company
			obj := map[string]any{"schema_version": "history-identity-response.1.0", "market": c.Market, "code": c.Code, "source_company_id": c.SourceID, "history_input_hash": a.History.InputHash, "observed_at": a.Metadata.ObservedAt, "raw_responses": a.Object["raw_responses"], "request_count": a.RequestCount - a.History.RequestCount}
			raw, _ := json.Marshal(obj)
			out, err := ComposeAnalysis(a.History, raw)
			if err != nil {
				t.Fatal(err)
			}
			composed, err := ValidateAnalysis(out)
			if err != nil || composed.History.InputHash != a.History.InputHash || composed.Metadata.Eligibility.State != a.Metadata.Eligibility.State {
				t.Fatal(err)
			}
			obj["history_input_hash"] = "bad"
			raw, _ = json.Marshal(obj)
			if _, err = ComposeAnalysis(a.History, raw); err == nil {
				t.Fatal("wrong financial input accepted")
			}
		})
	}
}
