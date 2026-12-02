package sandbox

import (
	"context"
	"strings"
	"testing"
	"time"
)

func TestInvestigationEffectsHaveIndependentNetworklessContract(t *testing.T) {
	for _, name := range []string{"investigation_validate_input", "investigation_retrieve", "investigation_validate_node", "investigation_validate_candidate"} {
		input := []byte(`{"schema_version":"investigation-effect.1","tool_name":"` + name + `","call_id":"controlled","input_hash":"` + testHash + `","analysis_input":{},"report_input":{}}`)
		output := `{"schema_version":"investigation-effect.1","tool_name":"` + name + `","call_id":"controlled","input_hash":"` + testHash + `","status":"ok","result":{}}`
		f := &fakeEngine{output: output}
		base, err := New(f, testImage)
		if err != nil {
			t.Fatal(err)
		}
		history, err := base.WithHistory(testImage)
		if err != nil {
			t.Fatal(err)
		}
		result, err := history.RunScoped(context.Background(), name, input, time.Second, Scope{DeploymentID: "controlled", RunID: "run-one", AttemptID: "attempt-one", ExecutionID: "execution-one"})
		if err != nil || !result.ExitConfirmed || !result.CleanupComplete {
			t.Fatal(name, err)
		}
		if strings.Join(f.create.Config.Entrypoint, " ") != "python -m finrun_agent.investigation_v1.effects "+name || f.create.HostConfig.NetworkMode != "none" || !f.create.HostConfig.ReadonlyRootfs {
			t.Fatal("unsafe investigation effect policy", name)
		}
	}
}

func TestInvestigationEffectRejectsOldEnvelope(t *testing.T) {
	raw := []byte(`{"schema_version":"research-effect.2.8","tool_name":"investigation_validate_input","call_id":"controlled","input_hash":"` + testHash + `"}`)
	if _, _, err := prepareInput(raw, "investigation_validate_input"); err == nil {
		t.Fatal("old research envelope crossed investigation effect")
	}
}
