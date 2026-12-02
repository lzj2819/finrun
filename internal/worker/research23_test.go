package worker

import (
	"encoding/json"
	"strings"
	"testing"
)

func TestResearch23CheckpointVersionCannotResumeAsResearch22(t *testing.T) {
	v := checkpointFixture("run-one")
	v["workflow_version"], v["prompt_version"], v["phase"] = "finrun-research-agent.2.3", "research-nodes.2.3", "tool"
	v["interrupts"] = []any{map[string]any{"step_id": "r_tool_32", "input_hash": strings.Repeat("a", 64)}}
	raw, _ := json.Marshal(v)
	if _, e := validateCheckpointReplyStructured(raw, "run-one", false, true, false, false, true); e != nil {
		t.Fatal(e)
	}
	if _, e := validateCheckpointReplyCapacity(raw, "run-one", false, true, false, true); e == nil {
		t.Fatal("old version accepted new checkpoint")
	}
}
