package runtimeapp

import (
	"testing"

	"finrun/internal/taskapi"
)

func TestPublishedSummary(t *testing.T) {
	for _, tc := range []struct {
		raw  string
		want taskapi.ResearchSummary
	}{
		{`{"company":{"name":"腾讯控股"},"metadata":{"model_mode":"live"},"reading":{"latest_period_end":"2026-06-30"},"observed_at":"2026-11-14"}`,
			taskapi.ResearchSummary{CompanyName: "腾讯控股", PeriodEnd: "2026-06-30", ModelMode: "live"}},
		{`{"identity":{"company":"测试公司"},"report_anchor":{"report_period":"2026-09-30"},"model_mode":"mock"}`,
			taskapi.ResearchSummary{CompanyName: "测试公司", PeriodEnd: "2026-09-30", ModelMode: "mock", Investigation: true}},
		{`{"periods":[{"period_end":"2025-12-31"},{"period_end":"2025-06-30"},{"period_end":"2026-02-30"}]}`,
			taskapi.ResearchSummary{PeriodEnd: "2025-12-31"}},
		{`{"metadata":{"model_mode":"unknown"},"observed_at":"2026-12-01"}`, taskapi.ResearchSummary{}},
	} {
		if got := publishedSummary([]byte(tc.raw)); got == nil || *got != tc.want {
			t.Errorf("got %+v, want %+v", got, tc.want)
		}
	}
	if publishedSummary([]byte("{")) != nil {
		t.Fatal("malformed report")
	}
}

func TestResearchSummaryCacheCopiesValues(t *testing.T) {
	var cache researchSummaryCache
	cache.put("original", taskapi.ResearchSummary{CompanyName: "example"})
	cache.get("original").CompanyName = "changed"
	if cache.get("original").CompanyName != "example" || cache.get("other") != nil {
		t.Fatal("shared or stale summary")
	}
}
