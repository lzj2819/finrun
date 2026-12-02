package history

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

// The same golden file the Python suite reads pins Go's contract: envelope
// signal hashes must recompute identically, and the rule projection Python
// produces must pass Go's parser byte-for-byte on hashes and structure.
type goldenFile struct {
	AnalysisFixture string `json:"analysis_fixture"`
	Projection      struct {
		SchemaVersion string          `json:"schema_version"`
		Rules         json.RawMessage `json:"rules"`
		EffectiveHash string          `json:"effective_hash"`
		SignalHash    string          `json:"signal_hash"`
		Quality       string          `json:"analysis_quality"`
	} `json:"projection"`
	DatasetSignals map[string]string `json:"dataset_signals"`
}

func loadGolden(t *testing.T) goldenFile {
	t.Helper()
	raw, err := os.ReadFile(filepath.Join("..", "..", "contracts", "fixtures", "history-rule-golden.json"))
	if err != nil {
		t.Fatal(err)
	}
	var golden goldenFile
	if json.Unmarshal(raw, &golden) != nil {
		t.Fatal(err)
	}
	return golden
}

func TestGoldenDatasetSignalsRecomputeIdentically(t *testing.T) {
	golden := loadGolden(t)
	if len(golden.DatasetSignals) == 0 {
		t.Fatal("golden file has no dataset signals")
	}
	for name, expected := range golden.DatasetSignals {
		raw, err := os.ReadFile(filepath.Join("..", "..", "contracts", "fixtures", name))
		if err != nil {
			t.Fatal(err)
		}
		env, err := Validate(raw)
		if err != nil {
			t.Fatal(name, err)
		}
		if env.SignalHash != expected {
			t.Fatalf("%s: Go signal %s != golden %s", name, env.SignalHash, expected)
		}
	}
}
