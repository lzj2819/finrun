package worker

import (
	"context"
	"encoding/json"
	"strings"
	"testing"
)

func researchCheckpointFixture() map[string]any {
	v := checkpointFixture("run-one")
	v["workflow_version"], v["prompt_version"], v["phase"] = "finrun-research-agent.2.0", "research-nodes.2.0", "analyst"
	v["interrupts"] = []any{map[string]any{"step_id": "r_accept_analyst_2", "input_hash": strings.Repeat("a", 64)}}
	v["supplemental_refs"] = map[string]any{"r_tool_1": strings.Repeat("b", 64)}
	return v
}

func TestResearchBootstrapSelectsFixedModuleAndIsPipelineBound(t *testing.T) {
	i, boot := testIntent(), testBoot()
	i.PipelineKind = "history_research"
	boot.ProtocolVersion, boot.ModelMode, boot.ModelName, boot.ModelKey, boot.CheckpointDSN = 6, "mock", "deepseek-flash", "controlled-not-real", "postgresql://controlled@postgres/finrun"
	if _, err := bootstrapBytes(i, boot); err != nil {
		t.Fatal(err)
	}
	f := &fakeEngine{output: summary()}
	s, err := manager(f).Start(context.Background(), i, boot)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Join(f.create.Config.Entrypoint, " ") != "python -m finrun_agent.research" {
		t.Fatal("wrong fixed entrypoint")
	}
	_, _ = s.Wait(context.Background())
	if _, err = bootstrapBytes(testIntent(), boot); err == nil {
		t.Fatal("protocol6 crossed pipeline")
	}
	boot.ModelMode = "arbitrary"
	if _, err = bootstrapBytes(i, boot); err == nil {
		t.Fatal("invalid mode accepted")
	}
}

func TestResearchCheckpointWhitelistAndReadOnlyAccessor(t *testing.T) {
	v := researchCheckpointFixture()
	raw, _ := json.Marshal(v)
	if _, err := validateCheckpointReplyMode(raw, "run-one", false, true); err != nil {
		t.Fatal(err)
	}
	if _, err := validateCheckpointReplyKind(raw, "run-one", true); err == nil {
		t.Fatal("v2 checkpoint crossed v1")
	}
	f := &fakeEngine{output: string(raw)}
	if _, err := manager(f).InspectResearchCheckpoint(context.Background(), "postgresql://controlled@postgres/finrun", "run-one"); err != nil {
		t.Fatal(err)
	}
	if strings.Join(f.create.Config.Entrypoint, " ") != "python -m finrun_agent.research checkpoint.inspect" || !f.removed {
		t.Fatal("unsafe accessor")
	}
	for _, mutate := range []func(map[string]any){
		func(v map[string]any) { v["api_key"] = "forbidden" },
		func(v map[string]any) { v["next"] = []any{"effect"} },
		func(v map[string]any) {
			v["supplemental_refs"] = map[string]any{"history_debt_analysis": strings.Repeat("a", 64)}
		},
		func(v map[string]any) {
			v["interrupts"] = []any{map[string]any{"step_id": "r_writer_4", "input_hash": strings.Repeat("a", 64)}}
		},
	} {
		v := researchCheckpointFixture()
		mutate(v)
		raw, _ := json.Marshal(v)
		if _, err := validateCheckpointReplyMode(raw, "run-one", false, true); err == nil {
			t.Fatal("unsafe v2 metadata accepted")
		}
	}
}

func TestResearch21CheckpointAndEntrypointStayIndependent(t *testing.T) {
	i, boot := testIntent(), testBoot()
	i.PipelineKind = "history_research"
	boot.ProtocolVersion, boot.ModelMode, boot.ModelName, boot.ModelKey, boot.CheckpointDSN = 7, "mock", "deepseek-flash", "controlled", "postgresql://controlled@postgres/finrun"
	f := &fakeEngine{output: summary()}
	s, err := manager(f).Start(context.Background(), i, boot)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Join(f.create.Config.Entrypoint, " ") != "python -m finrun_agent.research_v21" {
		t.Fatal("wrong module")
	}
	_, _ = s.Wait(context.Background())
	v := researchCheckpointFixture()
	v["workflow_version"], v["prompt_version"] = "finrun-research-agent.2.1", "research-nodes.2.1"
	raw, _ := json.Marshal(v)
	if _, err := validateCheckpointReplyVersion(raw, "run-one", false, true, true); err != nil {
		t.Fatal(err)
	}
	if _, err := validateCheckpointReplyMode(raw, "run-one", false, true); err == nil {
		t.Fatal("new checkpoint crossed old version")
	}
	f = &fakeEngine{output: string(raw)}
	if _, err := manager(f).InspectResearch21Checkpoint(context.Background(), "postgresql://controlled@postgres/finrun", "run-one"); err != nil {
		t.Fatal(err)
	}
	v["interrupts"] = []any{map[string]any{"step_id": "r_writer_1", "input_hash": strings.Repeat("a", 64)}}
	raw, _ = json.Marshal(v)
	if _, err := validateCheckpointReplyVersion(raw, "run-one", false, true, true); err == nil {
		t.Fatal("writer model boundary accepted")
	}
}

func TestResearch28BootstrapLiveApprovalWhitelist(t *testing.T) {
	i, boot := testIntent(), testBoot()
	i.PipelineKind = "history_research"
	boot.ProtocolVersion, boot.ModelMode, boot.ModelName, boot.ModelKey, boot.CheckpointDSN = 14, "live", "deepseek-flash", "controlled", "postgresql://controlled@postgres/finrun"
	for _, marker := range []string{"", "old-approval", "agent-a27-live-20261025"} {
		boot.LiveApproval = marker
		if _, err := bootstrapBytes(i, boot); err == nil {
			t.Fatal("unapproved live accepted")
		}
	}
	for _, marker := range []string{"agent-a28-reader-live-20261026", "agent-a28-reader-recovery-live-20261026", "agent-a28-reading3-live-20261026", "research28-production"} {
		boot.LiveApproval = marker
		if _, err := bootstrapBytes(i, boot); err != nil {
			t.Fatal(err)
		}
	}
	boot.ModelMode = "mock"
	if _, err := bootstrapBytes(i, boot); err == nil {
		t.Fatal("live marker in mock")
	}
	boot.LiveApproval = ""
	if _, err := bootstrapBytes(i, boot); err != nil {
		t.Fatal(err)
	}
	boot.ProtocolVersion = 13
	boot.ModelMode = "live"
	boot.LiveApproval = "research28-production"
	if _, err := bootstrapBytes(i, boot); err == nil {
		t.Fatal("marker crossed old protocol")
	}
}
