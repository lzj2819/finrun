package runtimeapp

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

func TestResearch24ErrorRegistryAndProjection(t *testing.T) {
	raw, e := os.ReadFile(filepath.Join("..", "..", "contracts", "research-errors-2.4.json"))
	if e != nil {
		t.Fatal(e)
	}
	var registry struct {
		Codes []string `json:"codes"`
	}
	if json.Unmarshal(raw, &registry) != nil {
		t.Fatal("registry invalid")
	}
	if len(registry.Codes) != len(research24ErrorCodes) {
		t.Fatal("registry count mismatch")
	}
	for _, code := range registry.Codes {
		if !research24ErrorCodes[code] {
			t.Fatal("missing code", code)
		}
		projected := map[string]any{}
		traceDetails(projected, "tool", map[string]any{"accepted": false, "error_code": code})
		if projected["validation_code"] != code {
			t.Fatal("projection lost known code", code)
		}
	}
	item := map[string]any{}
	traceDetails(item, "tool", map[string]any{"accepted": false, "error_code": "RESEARCH_PREDICATE_INVALID", "validation_report": map[string]any{"schema_version": "research-validation.2.4", "total_count": json.Number("3"), "issues": []any{map[string]any{"private": "must not be projected"}}}})
	if item["validation_code"] != "RESEARCH_PREDICATE_INVALID" || item["validation_issue_count"] != int64(3) {
		t.Fatal("diagnostic dropped")
	}
	if _, exists := item["issues"]; exists {
		t.Fatal("raw diagnostics leaked")
	}
	traceDetails(item, "tool", map[string]any{"accepted": false, "error_code": "arbitrary-private-text"})
	if item["validation_code"] != "RESEARCH_NODE_REJECTED" {
		t.Fatal("unregistered code escaped")
	}
}
