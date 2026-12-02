package history

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"

	"finrun/internal/snapshot"
)

func signalFixtureEnvelope(t *testing.T) map[string]any {
	t.Helper()
	raw, err := os.ReadFile(filepath.Join("..", "..", "contracts", "fixtures", "history-cn-controlled.json"))
	if err != nil {
		t.Fatal(err)
	}
	obj, err := snapshot.DecodeObject(raw)
	if err != nil {
		t.Fatal(err)
	}
	return obj
}

func TestValidateAcceptsVerifiedSignalHash(t *testing.T) {
	obj := signalFixtureEnvelope(t)
	dataset := obj["dataset"].(map[string]any)
	signal, err := SignalHash(dataset)
	if err != nil {
		t.Fatal(err)
	}
	obj["signal_hash"] = signal
	raw, err := json.Marshal(obj)
	if err != nil {
		t.Fatal(err)
	}
	if _, err = Validate(raw); err != nil {
		t.Fatal("verified signal hash rejected", err)
	}
	obj["signal_hash"] = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
	raw, _ = json.Marshal(obj)
	if _, err = Validate(raw); err == nil {
		t.Fatal("wrong signal hash accepted")
	}
	delete(obj, "signal_hash")
	raw, _ = json.Marshal(obj)
	if _, err = Validate(raw); err != nil {
		t.Fatal("legacy envelope without signal rejected", err)
	}
}

func TestSignalHashExcludesProvenanceSpellings(t *testing.T) {
	obj := signalFixtureEnvelope(t)
	dataset := obj["dataset"].(map[string]any)
	base, err := SignalHash(dataset)
	if err != nil {
		t.Fatal(err)
	}
	changed, _ := json.Marshal(dataset)
	var mutated map[string]any
	if json.Unmarshal(changed, &mutated) != nil {
		t.Fatal("remarshal failed")
	}
	mutated["acquisition"] = map[string]any{"akshare": "9.9.9"}
	if company, ok := mutated["company"].(map[string]any); ok {
		company["name"] = "改名后的银行"
	}
	for _, row := range mutated["periods"].([]any) {
		p := row.(map[string]any)
		for _, v := range p["fields"].(map[string]any) {
			f := v.(map[string]any)
			if label, ok := f["source_label"].(string); ok {
				f["source_label"] = label + "改名"
			}
			if field, ok := f["source_field"].(string); ok {
				f["source_field"] = field + "_V2"
			}
		}
	}
	mutatedSignal, err := SignalHash(mutated)
	if err != nil {
		t.Fatal(err)
	}
	if mutatedSignal != base {
		t.Fatal("provenance spelling changed the signal")
	}
	changed, _ = json.Marshal(mutated)
	var valueMutated map[string]any
	if json.Unmarshal(changed, &valueMutated) != nil {
		t.Fatal("remarshal failed")
	}
	first := valueMutated["periods"].([]any)[0].(map[string]any)
	fields := first["fields"].(map[string]any)
	revenue := fields["revenue"].(map[string]any)
	if current, ok := revenue["value_decimal"].(string); ok {
		revenue["value_decimal"] = current + "1"
	}
	valueSignal, err := SignalHash(valueMutated)
	if err != nil {
		t.Fatal(err)
	}
	if valueSignal == base {
		t.Fatal("value revision did not change the signal")
	}
}
