package worker

import (
	"encoding/json"
	"fmt"
	"strings"
	"testing"
)

func TestResearch22CheckpointAcceptsAll32BatchesOnlyForNewVersion(t *testing.T) {
	value := checkpointFixture("run-one")
	value["workflow_version"], value["prompt_version"], value["phase"] = "finrun-research-agent.2.2", "research-nodes.2.2", "tool"
	value["interrupts"] = []any{map[string]any{"step_id": "r_tool_32", "input_hash": strings.Repeat("a", 64)}}
	supp := map[string]any{}
	for i := 1; i <= 32; i++ {
		supp[fmt.Sprintf("r_tool_%d", i)] = strings.Repeat("b", 64)
	}
	value["supplemental_refs"] = supp
	raw, _ := json.Marshal(value)
	if _, err := validateCheckpointReplyCapacity(raw, "run-one", false, true, false, true); err != nil {
		t.Fatal(err)
	}
	if _, err := validateCheckpointReplyVersion(raw, "run-one", false, true, true); err == nil {
		t.Fatal("new checkpoint accepted as old")
	}
	supp["r_tool_33"] = strings.Repeat("b", 64)
	raw, _ = json.Marshal(value)
	if _, err := validateCheckpointReplyCapacity(raw, "run-one", false, true, false, true); err == nil {
		t.Fatal("batch overflow accepted")
	}
}
