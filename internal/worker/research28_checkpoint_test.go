package worker

import (
	"encoding/json"
	"strings"
	"testing"
)

func TestResearch28CheckpointAllowsSevenModelsAndInterpreter(t *testing.T) {
	v := checkpointFixture("run-one")
	v["workflow_version"], v["prompt_version"], v["phase"] = "finrun-research-agent.2.8", "research-nodes.3.2", "reviewer"
	v["model_refs"] = []any{strings.Repeat("a", 64), strings.Repeat("b", 64), strings.Repeat("c", 64), strings.Repeat("d", 64), strings.Repeat("e", 64), strings.Repeat("f", 64), strings.Repeat("0", 64)}
	v["interrupts"] = []any{}
	for _, next := range []string{"interpreter", "accept_interpreter"} {
		v["next"] = []any{next}
		raw, _ := json.Marshal(v)
		if _, err := validateCheckpointReplyStructured(raw, "run-one", false, true, false, false, true, true, true, true, true, true); err != nil {
			t.Fatalf("research28 checkpoint rejected %s: %v", next, err)
		}
	}
	v["model_refs"] = append(v["model_refs"].([]any), strings.Repeat("1", 64))
	raw, _ := json.Marshal(v)
	if _, err := validateCheckpointReplyStructured(raw, "run-one", false, true, false, false, true, true, true, true, true, true); err == nil {
		t.Fatal("eight model refs accepted beyond the seven-send budget")
	}
}
