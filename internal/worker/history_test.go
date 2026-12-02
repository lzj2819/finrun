package worker

import (
	"strings"
	"testing"
)

func TestHistorySummaryCannotCrossPipeline(t *testing.T) {
	i := testIntent()
	i.PipelineKind = "history_view"
	raw := []byte(`{"protocol_version":3,"run_id":"run-one","attempt_id":"attempt-one","status":"history_ready","snapshot_id":"run-one","snapshot_hash":"` + strings.Repeat("b", 64) + `","metrics_ref":""}`)
	if err := validateSummary(raw, i); err != nil {
		t.Fatal(err)
	}
	if err := validateSummary(raw, testIntent()); err == nil {
		t.Fatal("history summary accepted by legacy")
	}
	if err := validateSummary([]byte(summary()), i); err == nil {
		t.Fatal("legacy candidate accepted by data-only worker")
	}
}
