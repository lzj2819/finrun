package taskstore

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

// The shared golden projection Python produces must satisfy Go's parser, so a
// rule-semantics change on either side without regenerating the golden file
// fails on both sides.
func TestGoldenRuleProjectionSatisfiesGoParser(t *testing.T) {
	raw, err := os.ReadFile(filepath.Join("..", "..", "contracts", "fixtures", "history-rule-golden.json"))
	if err != nil {
		t.Fatal(err)
	}
	var golden struct {
		Projection json.RawMessage `json:"projection"`
	}
	if json.Unmarshal(raw, &golden) != nil {
		t.Fatal(err)
	}
	projection, err := ParseHistoryRules(golden.Projection)
	if err != nil {
		t.Fatal(err)
	}
	var replay struct {
		Rules         []struct {
			ID    string `json:"rule_id"`
			State string `json:"state"`
		} `json:"rules"`
		EffectiveHash string `json:"effective_hash"`
		SignalHash    string `json:"signal_hash"`
	}
	if json.Unmarshal(golden.Projection, &replay) != nil {
		t.Fatal(err)
	}
	if len(replay.Rules) != 4 || replay.EffectiveHash != projection.EffectiveHash || replay.SignalHash != projection.SignalHash {
		t.Fatal("parsed projection diverges from the golden bytes")
	}
	seen := map[string]bool{}
	for _, rule := range replay.Rules {
		if seen[rule.ID] {
			t.Fatalf("duplicate rule %s", rule.ID)
		}
		seen[rule.ID] = true
	}
	if len(seen) != 4 {
		t.Fatal("golden rules incomplete")
	}
}
