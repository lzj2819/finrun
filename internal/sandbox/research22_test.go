package sandbox

import (
	"encoding/json"
	"strings"
	"testing"
)

func TestResearch22EnvelopeCapacityDoesNotChangeOldVersions(t *testing.T) {
	payload := map[string]any{"schema_version": "research-effect.2.2", "tool_name": "research22_validate_node", "call_id": "controlled", "input_hash": strings.Repeat("a", 64), "analysis_input": map[string]any{}, "report_input": map[string]any{"large": strings.Repeat("x", 3<<20)}}
	raw, _ := json.Marshal(payload)
	if _, _, err := prepareInput(raw, "research22_validate_node"); err != nil {
		t.Fatal(err)
	}
	payload["schema_version"], payload["tool_name"] = "research-effect.2.1", "research21_validate_node"
	raw, _ = json.Marshal(payload)
	if _, _, err := prepareInput(raw, "research21_validate_node"); err == nil {
		t.Fatal("old protocol enlarged")
	}
	payload["schema_version"], payload["tool_name"] = "research-effect.2.2", "research22_validate_node"
	payload["report_input"] = map[string]any{"large": strings.Repeat("x", 16<<20)}
	raw, _ = json.Marshal(payload)
	if _, _, err := prepareInput(raw, "research22_validate_node"); err == nil {
		t.Fatal("oversized envelope accepted")
	}
}
