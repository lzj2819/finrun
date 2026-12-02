package taskstore

import (
	"reflect"
	"testing"
)

func capRun(status, contract, pipeline, snapshot string) Run {
	return Run{Status: status, InputContract: contract, PipelineKind: pipeline, SnapshotRef: snapshot}
}

func TestCapabilitiesMatrix(t *testing.T) {
	cases := []struct {
		name     string
		run      Run
		actions  []string
		retry    bool
		display  string
	}{
		{"queued legacy", capRun("queued", "legacy", "legacy_research", ""), []string{"view", "pause", "cancel"}, false, "queued"},
		{"running legacy", capRun("running", "legacy", "legacy_research", ""), []string{"view", "pause", "cancel"}, false, "running"},
		{"running history research", capRun("running", HistoryContract, "history_research", ""), []string{"view", "pause", "cancel"}, false, "running"},
		{"queued history view has no pause", capRun("queued", HistoryContract, "history_view", ""), []string{"view", "cancel"}, false, "queued"},
		{"running history check has no pause", capRun("running", HistoryContract, "history_check", ""), []string{"view", "cancel"}, false, "running"},
		{"paused", capRun("paused", "legacy", "legacy_research", ""), []string{"view", "resume", "cancel"}, false, "paused"},
		{"interrupted", capRun("interrupted", "legacy", "legacy_research", ""), []string{"view", "resume", "cancel"}, false, "interrupted"},
		{"failed legacy with snapshot", capRun("failed", "legacy", "legacy_research", "abc"), []string{"view", "retry"}, true, "failed"},
		{"failed legacy without snapshot", capRun("failed", "legacy", "legacy_research", ""), []string{"view", "new_research"}, false, "failed"},
		{"failed history research with snapshot", capRun("failed", HistoryContract, "history_research", "abc"), []string{"view", "retry"}, true, "failed"},
		{"failed history view is not retryable", capRun("failed", HistoryContract, "history_view", "abc"), []string{"view", "new_research"}, false, "failed"},
		{"cancelled", capRun("cancelled", "legacy", "legacy_research", ""), []string{"view", "new_research"}, false, "cancelled"},
		{"succeeded", capRun("succeeded", HistoryContract, "history_view", ""), []string{"view", "download"}, false, "succeeded"},
		{"checkpoint_ready derives display", capRun("checkpoint_ready", "legacy", "legacy_research", ""), []string{"view", "inspect"}, false, "checkpoint_saved"},
	}
	for _, c := range cases {
		got := c.run.Capabilities()
		if !reflect.DeepEqual(got.AllowedActions, c.actions) {
			t.Errorf("%s: actions %v want %v", c.name, got.AllowedActions, c.actions)
		}
		if got.Retryable != c.retry || got.DisplayStatus != c.display {
			t.Errorf("%s: retry/display %v/%q want %v/%q", c.name, got.Retryable, got.DisplayStatus, c.retry, c.display)
		}
	}
}

func TestCapabilitiesAlwaysIncludeView(t *testing.T) {
	for _, status := range RunStatuses {
		run := capRun(status, "legacy", "legacy_research", "")
		found := false
		for _, action := range run.Capabilities().AllowedActions {
			if action == "view" {
				found = true
			}
		}
		if !found {
			t.Fatalf("%s exposes no view action", status)
		}
	}
}
