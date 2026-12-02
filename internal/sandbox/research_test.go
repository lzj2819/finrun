package sandbox

import (
	"context"
	"strings"
	"testing"
	"time"
)

func TestResearchEffectsUseRegisteredPinnedNoNetworkSandbox(t *testing.T) {
	for _, name := range []string{"research_financial_context", "research_compare_period_metrics", "research_analyze_cashflow_quality", "research_analyze_debt_liquidity", "research_validate_node", "research_validate_candidate"} {
		input := []byte(`{"schema_version":"research-effect.2.0","tool_name":"` + name + `","call_id":"research-controlled","input_hash":"` + testHash + `","analysis_input":{},"report_input":{}}`)
		output := `{"schema_version":"research-effect.2.0","tool_name":"` + name + `","call_id":"research-controlled","input_hash":"` + testHash + `","status":"ok","result":{}}`
		f := &fakeEngine{output: output}
		base, err := New(f, testImage)
		if err != nil {
			t.Fatal(err)
		}
		m, err := base.WithHistory(testImage)
		if err != nil {
			t.Fatal(err)
		}
		result, err := m.Run(context.Background(), name, input, 30*time.Second)
		if err != nil || !result.ExitConfirmed || !result.CleanupComplete {
			t.Fatal(err)
		}
		if strings.Join(f.create.Config.Entrypoint, " ") != "python -m finrun_agent.research_effects "+name || f.create.HostConfig.NetworkMode != "none" || !f.create.HostConfig.ReadonlyRootfs || f.create.Config.Image != testImage {
			t.Fatal("unsafe fixed effect policy")
		}
		if _, ok := base.tools[name]; ok {
			t.Fatal("history registration mutated legacy manager")
		}
	}
	if researchTool("research_shell") || historyTool("research_shell") {
		t.Fatal("arbitrary command registered")
	}
}

func TestResearch21EffectsHaveIndependentEnvelopeAndFixedEntrypoint(t *testing.T) {
	for _, name := range []string{"research21_financial_context", "research21_compare_period_metrics", "research21_analyze_cashflow_quality", "research21_analyze_debt_liquidity", "research21_validate_node", "research21_validate_candidate"} {
		input := []byte(`{"schema_version":"research-effect.2.1","tool_name":"` + name + `","call_id":"controlled","input_hash":"` + testHash + `","analysis_input":{},"report_input":{}}`)
		output := `{"schema_version":"research-effect.2.1","tool_name":"` + name + `","call_id":"controlled","input_hash":"` + testHash + `","status":"ok","result":{}}`
		f := &fakeEngine{output: output}
		base, _ := New(f, testImage)
		m, _ := base.WithHistory(testImage)
		result, err := m.Run(context.Background(), name, input, 30*time.Second)
		if err != nil || !result.ExitConfirmed || !result.CleanupComplete {
			t.Fatal(err)
		}
		if strings.Join(f.create.Config.Entrypoint, " ") != "python -m finrun_agent.research_v21.effects "+name || f.create.HostConfig.NetworkMode != "none" || !f.create.HostConfig.ReadonlyRootfs {
			t.Fatal("unsafe new effect")
		}
		old := []byte(strings.Replace(string(input), "research-effect.2.1", "research-effect.2.0", 1))
		if _, _, err := prepareInput(old, name); err == nil {
			t.Fatal("old protocol crossed new effect")
		}
	}
}
