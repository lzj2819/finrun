package worker

import (
	"context"
	"encoding/json"
	"strings"
	"testing"
)

func TestInvestigationBootstrapUsesProtocol15Only(t *testing.T) {
	i, boot := testIntent(), testBoot()
	i.PipelineKind = "history_research"
	boot.ProtocolVersion, boot.ModelMode, boot.ModelName, boot.ModelKey, boot.CheckpointDSN = 15, "mock", "deepseek-flash", "controlled", "postgresql://controlled@postgres/finrun"
	f := &fakeEngine{output: summary()}
	s, err := manager(f).Start(context.Background(), i, boot)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Join(f.create.Config.Entrypoint, " ") != "python -m finrun_agent.investigation_v1" {
		t.Fatal("protocol15 crossed the old research entrypoint")
	}
	_, _ = s.Wait(context.Background())
	boot.ModelMode = "live"
	for _, marker := range []string{"", "research28-production", "agent-a28-reading3-live-20261026"} {
		boot.LiveApproval = marker
		if _, err := bootstrapBytes(i, boot); err == nil {
			t.Fatal("old or empty approval authorized protocol15")
		}
	}
	boot.LiveApproval = "investigation-canary-production"
	if _, err := bootstrapBytes(i, boot); err != nil {
		t.Fatal(err)
	}
	// 扩展 protocol15 不得改变 protocol14 的既有 live 白名单。
	boot.ProtocolVersion = 14
	boot.LiveApproval = "research28-production"
	if _, err := bootstrapBytes(i, boot); err != nil {
		t.Fatal("protocol14 approval drift", err)
	}
}

func TestInvestigationSummaryAllowsOnlyProtocol15EmptyMetrics(t *testing.T) {
	intent := testIntent()
	intent.PipelineKind = "history_research"
	raw := []byte(`{"protocol_version":1,"run_id":"run-one","attempt_id":"attempt-one","status":"candidate_submitted","snapshot_id":"run-one","snapshot_hash":"` + strings.Repeat("b", 64) + `","metrics_ref":""}`)
	if err := validateSummary(raw, intent, 15); err != nil {
		t.Fatal("protocol15 has no metrics phase", err)
	}
	for _, protocol := range []int{0, 14} {
		if err := validateSummary(raw, intent, protocol); err == nil {
			t.Fatal("old protocol accepted missing metrics ref")
		}
	}
}

func TestInvestigationCheckpointWhitelistAndFiveSendLimit(t *testing.T) {
	v := checkpointFixture("run-one")
	v["workflow_version"], v["prompt_version"], v["phase"] = "finrun-investigation-agent.1.0", "investigation-nodes.1.0", "reviewer"
	v["model_refs"] = []any{strings.Repeat("a", 64), strings.Repeat("b", 64), strings.Repeat("c", 64), strings.Repeat("d", 64), strings.Repeat("e", 64)}
	v["supplemental_refs"] = map[string]any{"i_retrieval_1": strings.Repeat("0", 64), "i_retrieval_2": strings.Repeat("1", 64)}
	v["next"], v["interrupts"] = []any{"accept_reviewer"}, []any{}
	raw, _ := json.Marshal(v)
	validate := func(raw []byte) error {
		_, err := validateCheckpointReplyStructured(raw, "run-one", false, true, false, false, false, false, false, false, false, false, true)
		return err
	}
	if err := validate(raw); err != nil {
		t.Fatal(err)
	}
	v["model_refs"] = append(v["model_refs"].([]any), strings.Repeat("2", 64))
	raw, _ = json.Marshal(v)
	if err := validate(raw); err == nil {
		t.Fatal("six model refs exceeded canary budget")
	}
	v["model_refs"] = v["model_refs"].([]any)[:5]
	v["next"] = []any{"interpreter"}
	raw, _ = json.Marshal(v)
	if err := validate(raw); err == nil {
		t.Fatal("old interpreter node crossed investigation checkpoint")
	}
}
