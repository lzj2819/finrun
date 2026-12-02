package worker

import (
	"context"
	"encoding/json"
	"errors"
	"strings"
	"testing"

	"github.com/containerd/errdefs"
	"github.com/moby/moby/api/types/container"
	"github.com/moby/moby/client"
)

func checkpointFixture(runID string) map[string]any {
	return map[string]any{"run_id": runID, "thread_id": runID, "exists": true, "compatible": true, "identity_matches": true,
		"workflow_version": "finrun-agent-0.1.0", "prompt_version": "financial-claims-0.5.0", "phase": "decision", "resume_kind": "interrupt",
		"checkpoint_id": "aaaaaaaa-aaaa-aaaa-aaaa", "snapshot_id": runID, "snapshot_hash": strings.Repeat("b", 64), "metrics_ref": strings.Repeat("c", 64),
		"model_refs": []any{}, "supplemental_refs": map[string]any{}, "report_ref": nil, "markdown_ref": nil, "next": []any{"gate"},
		"interrupts": []any{map[string]any{"step_id": "decide_1", "input_hash": strings.Repeat("a", 64)}}}
}
func checkpointOutput(runID string) string {
	raw, _ := json.Marshal(checkpointFixture(runID))
	return string(raw)
}

func TestPausedSummaryKeepsSevenStrictFieldsAndAllowsEarlyBoundary(t *testing.T) {
	for _, raw := range []string{
		`{"protocol_version":1,"run_id":"run-one","attempt_id":"attempt-one","status":"paused","snapshot_id":"","snapshot_hash":"","metrics_ref":""}`,
		strings.Replace(summary(), `"candidate_submitted"`, `"paused"`, 1),
	} {
		if validateSummary([]byte(raw), testIntent()) != nil {
			t.Fatal("valid paused summary rejected")
		}
	}
	bad := strings.Replace(summary(), `"candidate_submitted"`, `"paused"`, 1)
	for _, raw := range []string{strings.Replace(bad, `"snapshot_id":"s"`, `"snapshot_id":""`, 1), strings.Replace(bad, `"metrics_ref":`, `"unexpected":`, 1), strings.Replace(bad, `"snapshot_id":"s"`, `"snapshot_id":null`, 1), strings.Replace(bad, `"paused"`, `"checkpoint_status"`, 1)} {
		if validateSummary([]byte(raw), testIntent()) == nil {
			t.Fatal("invalid paused summary accepted")
		}
	}
}

func TestCheckpointHelperUsesOnlyReadOnlyPinnedCommandAndVerifiesCleanup(t *testing.T) {
	f := &fakeEngine{output: checkpointOutput("run-one")}
	m := manager(f)
	dsn := "postgresql://cp_worker:controlled-not-user-secret@postgres/finrun"
	reply, err := m.InspectCheckpoint(context.Background(), dsn, "run-one")
	if err != nil || reply["resume_kind"] != "interrupt" || !f.removed {
		t.Fatalf("helper failed: %v", err)
	}
	f.mu.Lock()
	options, input := f.create, f.input
	f.mu.Unlock()
	if strings.Join(options.Config.Entrypoint, " ") != "python -m finrun_agent checkpoint.inspect" || options.Config.Image != testImage || options.Config.User != "10001:10001" || !options.HostConfig.ReadonlyRootfs || len(options.HostConfig.Binds) != 0 || len(options.HostConfig.Mounts) != 0 || options.HostConfig.RestartPolicy.Name != container.RestartPolicyDisabled {
		t.Fatal("unsafe helper policy")
	}
	if options.Config.Labels["io.finrun.component"] != "checkpoint-inspect" || options.Config.Labels["io.finrun.run_id"] != "" || strings.Contains(strings.Join(options.Config.Env, " "), dsn) {
		t.Fatal("helper labels or secret environment differs")
	}
	var bootstrap map[string]string
	if json.Unmarshal([]byte(input), &bootstrap) != nil || len(bootstrap) != 2 || bootstrap["checkpoint_dsn"] != dsn || bootstrap["run_id"] != "run-one" {
		t.Fatal("bounded helper stdin differs")
	}
	if f.removes != 1 || f.stops != 0 || f.kills != 0 {
		t.Fatal("normal helper did not prove exit then remove exactly once")
	}
}

type absentInspectionEngine struct{ *fakeEngine }

func (f absentInspectionEngine) ContainerInspect(context.Context, string, client.ContainerInspectOptions) (client.ContainerInspectResult, error) {
	return client.ContainerInspectResult{}, errdefs.ErrNotFound
}
func TestCheckpointUnknownCreateDoesNotTreat404AsExit(t *testing.T) {
	f := &fakeEngine{createErr: context.DeadlineExceeded}
	m, _ := New(absentInspectionEngine{f}, Config{Image: testImage, DeploymentID: "local-dev", NetworkMode: "bridge"})
	_, err := m.InspectCheckpoint(context.Background(), "postgresql://generated@postgres/finrun", "run-one")
	if !errors.Is(err, ErrCheckpointCreateUnknown) || f.removes != 0 {
		t.Fatal("unknown helper creation became confirmed cleanup")
	}
}

func TestCheckpointReplyWhitelistRejectsForeignIdentityAndStateDumps(t *testing.T) {
	for _, mutation := range []func(map[string]any){
		func(v map[string]any) { v["run_id"] = "other" }, func(v map[string]any) { v["thread_id"] = "other" },
		func(v map[string]any) { v["api_key"] = "must-not-escape" }, func(v map[string]any) { v["model_refs"] = []any{"not-a-digest"} },
		func(v map[string]any) {
			v["interrupts"] = []any{map[string]any{"step_id": "decide_1", "input_hash": strings.Repeat("a", 64), "state": "secret"}}
		},
		func(v map[string]any) { v["snapshot_id"] = "other" }, func(v map[string]any) { v["workflow_version"] = "must-not-escape" },
	} {
		v := checkpointFixture("run-one")
		mutation(v)
		raw, _ := json.Marshal(v)
		if _, err := validateCheckpointReply(raw, "run-one"); err == nil {
			t.Fatal("unsafe checkpoint reply accepted")
		}
	}
	for _, raw := range []string{checkpointOutput("run-one") + "{}", strings.Replace(checkpointOutput("run-one"), `"exists":true`, `"exists":true,"exists":true`, 1)} {
		if _, err := validateCheckpointReply([]byte(raw), "run-one"); err == nil {
			t.Fatal("ambiguous reply accepted")
		}
	}
}

func TestCheckpointFailedReplyOrRemovalNeverReturnsSuccessOrSecret(t *testing.T) {
	for _, f := range []*fakeEngine{{output: `{"state":"not-allowed"}`}, {output: checkpointOutput("run-one"), removeErr: errors.New("controlled-secret-removal-error")}, {output: checkpointOutput("run-one"), inspectErr: errors.New("controlled-secret-inspect-error")}} {
		_, err := manager(f).InspectCheckpoint(context.Background(), "postgresql://cp:controlled-secret@postgres/finrun", "run-one")
		if err == nil || strings.Contains(err.Error(), "controlled-secret") {
			t.Fatal("unsafe helper outcome or diagnostic")
		}
	}
}

type listedEngine struct {
	*fakeEngine
	items   []container.Summary
	listErr error
	options client.ContainerListOptions
}

func (f *listedEngine) ContainerList(_ context.Context, options client.ContainerListOptions) (client.ContainerListResult, error) {
	f.options = options
	return client.ContainerListResult{Items: f.items}, f.listErr
}

func TestRunQuiescenceChecksEngineLabelsIncludingExitedResources(t *testing.T) {
	for _, component := range []string{"worker", "tool"} {
		for _, state := range []container.ContainerState{container.StateCreated, container.StateRunning, container.StateExited, container.StateDead} {
			f := &listedEngine{fakeEngine: &fakeEngine{}, items: []container.Summary{{ID: "old", State: state, Labels: map[string]string{"io.finrun.project": "finrun", "io.finrun.deployment": "local-dev", "io.finrun.run_id": "run-one", "io.finrun.component": component}}}}
			m, _ := New(f, Config{Image: testImage, DeploymentID: "local-dev", NetworkMode: "bridge"})
			if !errors.Is(m.CheckRunQuiescent(context.Background(), "run-one"), ErrRunNotQuiescent) {
				t.Fatal("existing old resource did not block resume")
			}
			if !f.options.All || !f.options.Filters["label"]["io.finrun.run_id=run-one"] || !f.options.Filters["label"]["io.finrun.deployment=local-dev"] {
				t.Fatal("Engine query omitted required scope or stopped containers")
			}
		}
	}
	f := &listedEngine{fakeEngine: &fakeEngine{}, items: []container.Summary{{Labels: map[string]string{"io.finrun.project": "finrun", "io.finrun.deployment": "another", "io.finrun.run_id": "run-one", "io.finrun.component": "worker"}}, {Labels: map[string]string{"io.finrun.project": "finrun", "io.finrun.deployment": "local-dev", "io.finrun.component": "checkpoint-inspect"}}}}
	m, _ := New(f, Config{Image: testImage, DeploymentID: "local-dev", NetworkMode: "bridge"})
	if m.CheckRunQuiescent(context.Background(), "run-one") != nil {
		t.Fatal("unrelated/helper resource blocked run")
	}
	f.listErr = errors.New("engine unavailable")
	if !errors.Is(m.CheckRunQuiescent(context.Background(), "run-one"), ErrRunResourceUnknown) {
		t.Fatal("unavailable Engine became quiescent")
	}
	if !errors.Is(manager(&fakeEngine{}).CheckRunQuiescent(context.Background(), "run-one"), ErrRunResourceUnknown) {
		t.Fatal("missing optional list became quiescent")
	}
}
