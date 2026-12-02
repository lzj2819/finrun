package runtimeapp

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"finrun/internal/history"
	"finrun/internal/taskstore"
)

func TestHistoryProjectionExposesBoundChecksForDisplayedPeriods(t *testing.T) {
	raw, err := os.ReadFile(filepath.Join("..", "..", "contracts", "fixtures", "history-quality-controlled.json"))
	if err != nil {
		t.Fatal(err)
	}
	var fixtures []struct {
		Envelope json.RawMessage `json:"envelope"`
	}
	if err = json.Unmarshal(raw, &fixtures); err != nil {
		t.Fatal(err)
	}
	env, err := history.Validate(fixtures[0].Envelope)
	if err != nil {
		t.Fatal(err)
	}
	data := projectHistory(env, taskstore.HistoryInput{CacheState: "hit"})
	if data.QualityChecks.HistoryInputHash != env.InputHash || len(data.QualityChecks.Checks) != 1 || data.QualityChecks.Checks[0].State != "pass" {
		t.Fatal("missing source-bound balance check")
	}
	encoded, err := json.Marshal(data)
	if err != nil || strings.Contains(string(encoded), "body_base64") {
		t.Fatal("raw source leaked", err)
	}
	// The API must not expose check inputs for dependency-only periods.
	env.Dataset.DisplayPeriods = nil
	data = projectHistory(env, taskstore.HistoryInput{})
	if len(data.QualityChecks.Checks) != 0 {
		t.Fatal("dependency period leaked")
	}
}
