package sandbox

import (
	"context"
	"testing"
	"time"
)

func TestScopedRunUsesPersistedIdentityAndOwnerLabels(t *testing.T) {
	fake := &fakeEngine{output: responseJSON()}
	manager, _ := New(fake, testImage)
	scope := Scope{DeploymentID: "deployment", RunID: "run-one", AttemptID: "attempt-one", ExecutionID: "t_attemptone"}
	result, err := manager.RunScoped(context.Background(), "financial_metrics", requestJSON(), time.Second, scope)
	if err != nil || !result.CleanupComplete || result.ExecutionID != scope.ExecutionID || result.ContainerName != "finrun-tool-"+scope.ExecutionID {
		t.Fatalf("result=%+v err=%v", result, err)
	}
	labels := fake.create.Config.Labels
	if labels["io.finrun.deployment"] != scope.DeploymentID || labels["io.finrun.run_id"] != scope.RunID || labels["io.finrun.attempt_id"] != scope.AttemptID || labels["io.finrun.image"] != testImage {
		t.Fatal("scope labels missing")
	}
}
func TestScopedReconciliationRejectsForeignOwner(t *testing.T) {
	fake := &fakeEngine{}
	manager, _ := New(fake, testImage)
	scope := Scope{DeploymentID: "deployment", RunID: "run-one", AttemptID: "attempt-one", ExecutionID: "t_attemptone"}
	labels := map[string]string{"io.finrun.project": "finrun", "io.finrun.component": "tool", "io.finrun.execution_id": scope.ExecutionID, "io.finrun.tool": "financial_metrics"}
	addScopeLabels(labels, scope, testImage)
	labels["io.finrun.deployment"] = "another"
	fake.create = policy(manager.tools["financial_metrics"], "finrun-tool-"+scope.ExecutionID, labels)
	result, err := manager.ReconcileScoped("financial_metrics", scope)
	if err == nil || result.CleanupComplete || fake.removed {
		t.Fatal("foreign tool was removed")
	}
}
func TestScopedUnknownCreationNotFoundRemainsUnsettled(t *testing.T) {
	fake := &fakeEngine{removed: true}
	manager, _ := New(fake, testImage)
	scope := Scope{DeploymentID: "deployment", RunID: "run-one", AttemptID: "attempt-one", ExecutionID: "t_attemptone"}
	result, err := manager.ReconcileScoped("financial_metrics", scope)
	if err == nil || result.CleanupComplete || result.ExitConfirmed || !result.CreationOutcomeUnknown {
		t.Fatal("one 404 settled an unknown create")
	}
	scope.ExecutionID = "../other"
	if _, err = manager.ReconcileScoped("financial_metrics", scope); err == nil {
		t.Fatal("invalid physical ID accepted")
	}
}
