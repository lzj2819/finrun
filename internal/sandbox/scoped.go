package sandbox

import (
	"context"
	"errors"
	"regexp"
	"time"
)

// Scope is persisted by the runtime before Docker Create. Physical execution IDs
// are unique per operation; they are not supplied by a model or public request.
type Scope struct{ DeploymentID, RunID, AttemptID, ExecutionID string }

var scopeID = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$`)

func validateScope(scope Scope) error {
	for _, value := range []string{scope.DeploymentID, scope.RunID, scope.AttemptID, scope.ExecutionID} {
		if !scopeID.MatchString(value) {
			return errors.New("invalid persisted tool scope")
		}
	}
	return nil
}
func addScopeLabels(labels map[string]string, scope Scope, image string) {
	labels["io.finrun.deployment"] = scope.DeploymentID
	labels["io.finrun.run_id"] = scope.RunID
	labels["io.finrun.attempt_id"] = scope.AttemptID
	labels["io.finrun.image"] = image
}

// RunScoped preserves all fixed Run policy/protocol/deadline constraints while
// using the runtime's persisted physical identity for restart reconciliation.
func (m *Manager) RunScoped(ctx context.Context, toolName string, raw []byte, timeout time.Duration, scope Scope) (Result, error) {
	return m.run(ctx, toolName, raw, timeout, &scope)
}

// ReconcileScoped explicitly stops and removes only a matching persisted tool
// intent. A not-found observation cannot settle a lost in-flight create response:
// the caller must retain UNKNOWN and the execution slot for later reconciliation.
func (m *Manager) ReconcileScoped(toolName string, scope Scope) (Result, error) {
	var result Result
	if err := validateScope(scope); err != nil {
		return result, err
	}
	spec, ok := m.tools[toolName]
	if !ok {
		return result, errors.New("tool is not registered")
	}
	result.ExecutionID = scope.ExecutionID
	result.ContainerName = "finrun-tool-" + scope.ExecutionID
	result.Image = spec.image
	result.CreationOutcomeUnknown = true
	labels := map[string]string{"io.finrun.project": "finrun", "io.finrun.component": "tool", "io.finrun.execution_id": scope.ExecutionID, "io.finrun.tool": toolName}
	addScopeLabels(labels, scope, spec.image)
	err := m.cleanup(&result, labels)
	return result, err
}
