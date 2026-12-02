// Package sandbox runs registered, repository-maintained calculation tools.
// It supplies container execution primitives, not the application's task runtime.
package sandbox

import (
	"bytes"
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"regexp"
	"strings"
	"time"

	"github.com/containerd/errdefs"
	"github.com/moby/moby/api/types/container"
	"github.com/moby/moby/client"
)

var imagePattern = regexp.MustCompile(`^(sha256:[0-9a-f]{64}|[a-z0-9][a-z0-9._:/-]*@sha256:[0-9a-f]{64})$`)
var hashPattern = regexp.MustCompile(`^[0-9a-f]{64}$`)

type Engine interface {
	ContainerCreate(context.Context, client.ContainerCreateOptions) (client.ContainerCreateResult, error)
	ContainerAttach(context.Context, string, client.ContainerAttachOptions) (client.ContainerAttachResult, error)
	ContainerWait(context.Context, string, client.ContainerWaitOptions) client.ContainerWaitResult
	ContainerStart(context.Context, string, client.ContainerStartOptions) (client.ContainerStartResult, error)
	ContainerInspect(context.Context, string, client.ContainerInspectOptions) (client.ContainerInspectResult, error)
	ContainerStop(context.Context, string, client.ContainerStopOptions) (client.ContainerStopResult, error)
	ContainerKill(context.Context, string, client.ContainerKillOptions) (client.ContainerKillResult, error)
	ContainerRemove(context.Context, string, client.ContainerRemoveOptions) (client.ContainerRemoveResult, error)
}

type toolSpec struct {
	image      string
	entrypoint []string
}

type Manager struct {
	engine Engine
	tools  map[string]toolSpec
}

func historyTool(name string) bool {
	return name == "history_observation" || name == "history_metrics" || name == "history_cashflow_analysis" || name == "history_debt_analysis" || name == "history_validate_report" || investigationTool(name) || researchTool(name)
}

func researchTool(name string) bool {
	if research21Tool(name) || research22Tool(name) || research23Tool(name) || research24Tool(name) || research25Tool(name) || research26Tool(name) || research27Tool(name) || research28Tool(name) {
		return true
	}
	switch name {
	case "research_financial_context", "research_compare_period_metrics", "research_analyze_cashflow_quality", "research_analyze_debt_liquidity", "research_validate_node", "research_validate_candidate":
		return true
	}
	return false
}

func investigationTool(name string) bool {
	switch name {
	case "investigation_validate_input", "investigation_retrieve", "investigation_validate_node", "investigation_validate_candidate":
		return true
	}
	return false
}

func research21Tool(name string) bool {
	switch name {
	case "research21_financial_context", "research21_compare_period_metrics", "research21_analyze_cashflow_quality", "research21_analyze_debt_liquidity", "research21_validate_node", "research21_validate_candidate":
		return true
	}
	return false
}

func research22Tool(name string) bool {
	switch name {
	case "research22_financial_context", "research22_compare_period_metrics", "research22_analyze_cashflow_quality", "research22_analyze_debt_liquidity", "research22_validate_node", "research22_validate_candidate":
		return true
	}
	return false
}

func research23Tool(name string) bool {
	switch name {
	case "research23_financial_context", "research23_compare_period_metrics", "research23_analyze_cashflow_quality", "research23_analyze_debt_liquidity", "research23_validate_node", "research23_validate_candidate":
		return true
	}
	return false
}

func research24Tool(name string) bool {
	switch name {
	case "research24_financial_context", "research24_compare_period_metrics", "research24_analyze_cashflow_quality", "research24_analyze_debt_liquidity", "research24_validate_node", "research24_validate_candidate":
		return true
	}
	return false
}

func research25Tool(name string) bool {
	switch name {
	case "research25_financial_context", "research25_compare_period_metrics", "research25_analyze_cashflow_quality", "research25_analyze_debt_liquidity", "research25_validate_node", "research25_validate_candidate":
		return true
	}
	return false
}

func research26Tool(name string) bool {
	switch name {
	case "research26_financial_context", "research26_compare_period_metrics", "research26_analyze_cashflow_quality", "research26_analyze_debt_liquidity", "research26_validate_node", "research26_validate_candidate":
		return true
	}
	return false
}

func research28Tool(name string) bool {
	return research26Tool("research26_"+strings.TrimPrefix(name, "research28_")) && strings.HasPrefix(name, "research28_")
}

func research27Tool(name string) bool {
	return research26Tool("research26_"+strings.TrimPrefix(name, "research27_")) && strings.HasPrefix(name, "research27_")
}

// WithHistory registers independent trusted entrypoints without changing the
// legacy image or its one MiB protocol bounds.
func (m *Manager) WithHistory(image string) (*Manager, error) {
	if !imagePattern.MatchString(image) {
		return nil, errors.New("invalid history tool image")
	}
	cloned := &Manager{m.engine, map[string]toolSpec{}}
	for k, v := range m.tools {
		cloned.tools[k] = v
	}
	for _, name := range []string{"history_observation", "history_metrics", "history_cashflow_analysis", "history_debt_analysis", "history_validate_report"} {
		cloned.tools[name] = toolSpec{image, []string{"python", "-m", "finrun_tools.history", name}}
	}
	for _, name := range []string{"research_financial_context", "research_compare_period_metrics", "research_analyze_cashflow_quality", "research_analyze_debt_liquidity", "research_validate_node", "research_validate_candidate"} {
		cloned.tools[name] = toolSpec{image, []string{"python", "-m", "finrun_agent.research_effects", name}}
	}
	for _, name := range []string{"research21_financial_context", "research21_compare_period_metrics", "research21_analyze_cashflow_quality", "research21_analyze_debt_liquidity", "research21_validate_node", "research21_validate_candidate"} {
		cloned.tools[name] = toolSpec{image, []string{"python", "-m", "finrun_agent.research_v21.effects", name}}
	}
	for _, name := range []string{"research22_financial_context", "research22_compare_period_metrics", "research22_analyze_cashflow_quality", "research22_analyze_debt_liquidity", "research22_validate_node", "research22_validate_candidate"} {
		cloned.tools[name] = toolSpec{image, []string{"python", "-m", "finrun_agent.research_v22.effects", name}}
	}
	for _, name := range []string{"research23_financial_context", "research23_compare_period_metrics", "research23_analyze_cashflow_quality", "research23_analyze_debt_liquidity", "research23_validate_node", "research23_validate_candidate"} {
		cloned.tools[name] = toolSpec{image, []string{"python", "-m", "finrun_agent.research_v23.effects", name}}
	}
	for _, name := range []string{"research24_financial_context", "research24_compare_period_metrics", "research24_analyze_cashflow_quality", "research24_analyze_debt_liquidity", "research24_validate_node", "research24_validate_candidate"} {
		cloned.tools[name] = toolSpec{image, []string{"python", "-m", "finrun_agent.research_v24.effects", name}}
	}
	for _, name := range []string{"research25_financial_context", "research25_compare_period_metrics", "research25_analyze_cashflow_quality", "research25_analyze_debt_liquidity", "research25_validate_node", "research25_validate_candidate"} {
		cloned.tools[name] = toolSpec{image, []string{"python", "-m", "finrun_agent.research_v25.effects", name}}
	}
	for _, name := range []string{"research26_financial_context", "research26_compare_period_metrics", "research26_analyze_cashflow_quality", "research26_analyze_debt_liquidity", "research26_validate_node", "research26_validate_candidate"} {
		cloned.tools[name] = toolSpec{image, []string{"python", "-m", "finrun_agent.research_v26.effects", name}}
	}
	for _, name := range []string{"research27_financial_context", "research27_compare_period_metrics", "research27_analyze_cashflow_quality", "research27_analyze_debt_liquidity", "research27_validate_node", "research27_validate_candidate"} {
		cloned.tools[name] = toolSpec{image, []string{"python", "-m", "finrun_agent.research_v27.effects", name}}
	}
	for _, name := range []string{"research28_financial_context", "research28_compare_period_metrics", "research28_analyze_cashflow_quality", "research28_analyze_debt_liquidity", "research28_validate_node", "research28_validate_candidate"} {
		cloned.tools[name] = toolSpec{image, []string{"python", "-m", "finrun_agent.research_v28.effects", name}}
	}
	for _, name := range []string{"investigation_validate_input", "investigation_retrieve", "investigation_validate_node", "investigation_validate_candidate"} {
		cloned.tools[name] = toolSpec{image, []string{"python", "-m", "finrun_agent.investigation_v1.effects", name}}
	}
	return cloned, nil
}

// New registers the S1 financial_metrics tool. The image must be content-addressed.
// Image and entrypoint never come from model or request JSON.
func New(engine Engine, metricsImage string) (*Manager, error) {
	if engine == nil {
		return nil, errors.New("Docker engine is required")
	}
	if !imagePattern.MatchString(metricsImage) {
		return nil, errors.New("tool image must be a sha256 image ID or repository digest")
	}
	return &Manager{engine, map[string]toolSpec{
		"financial_metrics": {metricsImage, []string{"python", "-m", "finrun_tools", "financial_metrics"}},
		"cashflow_analysis": {metricsImage, []string{"python", "-m", "finrun_tools", "cashflow_analysis"}},
		"debt_analysis":     {metricsImage, []string{"python", "-m", "finrun_tools", "debt_analysis"}},
		"validate_report":   {metricsImage, []string{"python", "-m", "finrun_tools", "validate_report"}},
	}}, nil
}

type Result struct {
	ExecutionID            string          `json:"execution_id"`
	ContainerID            string          `json:"container_id,omitempty"`
	ContainerName          string          `json:"container_name,omitempty"`
	Image                  string          `json:"image"`
	CgroupNamespace        string          `json:"cgroup_namespace,omitempty"`
	Stdout                 json.RawMessage `json:"stdout,omitempty"`
	Stderr                 string          `json:"stderr,omitempty"`
	ExitCode               *int            `json:"exit_code,omitempty"`
	OOMKilled              bool            `json:"oom_killed"`
	StartedAt              string          `json:"started_at,omitempty"`
	FinishedAt             string          `json:"finished_at,omitempty"`
	ExitConfirmed          bool            `json:"exit_confirmed"`
	CleanupComplete        bool            `json:"cleanup_complete"`
	CreationOutcomeUnknown bool            `json:"creation_outcome_unknown"`
	CleanupErrors          []string        `json:"cleanup_errors,omitempty"`
	Warnings               []string        `json:"warnings,omitempty"`
}

type StageError struct {
	Stage    string
	Resource string
	Err      error
}

func (e *StageError) Error() string { return fmt.Sprintf("%s (%s): %v", e.Stage, e.Resource, e.Err) }
func (e *StageError) Unwrap() error { return e.Err }

// Run has a 30-second maximum execution deadline. Cleanup uses an independent,
// bounded context so cancellation cannot silently leave a running container.
func (m *Manager) Run(ctx context.Context, toolName string, raw []byte, timeout time.Duration) (result Result, retErr error) {
	return m.run(ctx, toolName, raw, timeout, nil)
}

func (m *Manager) run(ctx context.Context, toolName string, raw []byte, timeout time.Duration, scope *Scope) (result Result, retErr error) {
	spec, registered := m.tools[toolName]
	if !registered {
		return result, errors.New("tool is not registered")
	}
	if timeout <= 0 || timeout > 30*time.Second {
		return result, errors.New("tool deadline must be greater than zero and no more than 30 seconds")
	}
	input, expected, err := prepareInput(raw, toolName)
	if err != nil {
		return result, err
	}
	if scope != nil {
		if err := validateScope(*scope); err != nil {
			return result, err
		}
		result.ExecutionID = scope.ExecutionID
	} else {
		var nonce [16]byte
		if _, err := rand.Read(nonce[:]); err != nil {
			return result, err
		}
		result.ExecutionID = hex.EncodeToString(nonce[:])
	}
	result.ContainerName = "finrun-tool-" + result.ExecutionID
	result.Image = spec.image
	labels := map[string]string{
		"io.finrun.project": "finrun", "io.finrun.component": "tool",
		"io.finrun.execution_id": result.ExecutionID, "io.finrun.tool": toolName,
	}
	if scope != nil {
		addScopeLabels(labels, *scope, spec.image)
	}
	runCtx, cancel := context.WithTimeout(ctx, timeout)
	defer cancel()
	// Save the random name even when a create response is lost. The application
	// will later persist this intent; this S1 CLI cannot solve process crashes.
	defer func() {
		cleanupErr := m.cleanup(&result, labels)
		if cleanupErr != nil {
			retErr = errors.Join(retErr, cleanupErr)
		}
	}()
	created, err := m.engine.ContainerCreate(runCtx, policy(spec, result.ContainerName, labels))
	result.ContainerID, result.Warnings = created.ID, created.Warnings
	if err != nil {
		result.CreationOutcomeUnknown = created.ID == ""
		return result, &StageError{"create", result.ContainerName, err}
	}
	if created.ID == "" {
		result.CreationOutcomeUnknown = true
		return result, errors.New("Docker create returned no container ID")
	}
	if len(created.Warnings) != 0 {
		return result, errors.New("Docker reported container policy warnings; tool was not started")
	}
	attached, err := m.engine.ContainerAttach(runCtx, created.ID, client.ContainerAttachOptions{
		Stream: true, Stdin: true, Stdout: true, Stderr: true,
	})
	if err != nil {
		return result, &StageError{"attach", created.ID, err}
	}
	defer attached.Close()
	stopClose := context.AfterFunc(runCtx, attached.Close)
	defer stopClose()
	streamCh := make(chan streamOutput, 1)
	limit := uint64(MaxJSONBytes)
	if historyTool(toolName) {
		limit = 4 << 20
	}
	if investigationTool(toolName) || research22Tool(toolName) || research23Tool(toolName) || research24Tool(toolName) || research25Tool(toolName) || research26Tool(toolName) || research27Tool(toolName) || research28Tool(toolName) {
		limit = 32 << 20
	}
	go func() { streamCh <- collectOutputLimit(attached.Reader, limit) }()
	defer func() {
		if streamCh == nil {
			return
		}
		// Cancelling a request closes the hijacked stream, but its collector may
		// still have useful diagnostics. Bound the join and retain stderr before
		// cleanup removes the container and its disabled daemon logs.
		attached.Close()
		joinTimer := time.NewTimer(time.Second)
		defer joinTimer.Stop()
		select {
		case output := <-streamCh:
			result.Stderr = string(output.stderr)
			if errors.Is(output.err, ErrOutputLimit) && !errors.Is(retErr, ErrOutputLimit) {
				retErr = errors.Join(&StageError{"output", created.ID, output.err}, retErr)
			}
		case <-joinTimer.C:
			retErr = errors.Join(retErr, &StageError{"output_finalize", created.ID, errors.New("attach collector did not stop within one second after close")})
		}
	}()
	// ContainerWait registers next-exit synchronously. The default not-running
	// condition would consider a newly created, unstarted container finished.
	wait := m.engine.ContainerWait(runCtx, created.ID, client.ContainerWaitOptions{Condition: container.WaitConditionNextExit})
	waitHandled := false
	defer func() {
		if !waitHandled {
			// SDK v0.6.2 sends a successful WaitResponse on an unbuffered channel.
			// Drain its one outcome even on early return so that a concurrent exit
			// cannot leave the SDK goroutine blocked forever on its channel send.
			cancel()
			go func() {
				select {
				case <-wait.Result:
				case <-wait.Error:
				}
			}()
		}
	}()
	select {
	case err := <-wait.Error:
		waitHandled = true
		return result, &StageError{"register_wait", created.ID, err}
	default:
	}
	if _, err := m.engine.ContainerStart(runCtx, created.ID, client.ContainerStartOptions{}); err != nil {
		return result, &StageError{"start", created.ID, err}
	}
	executionFailure := func(stage string, err error) error {
		if errors.Is(err, ErrOutputLimit) {
			return &StageError{"output", created.ID, err}
		}
		if contextErr := runCtx.Err(); contextErr != nil {
			stage = "execution_cancelled"
			if errors.Is(contextErr, context.DeadlineExceeded) {
				stage = "execution_deadline"
			}
			if !errors.Is(err, contextErr) {
				err = errors.Join(contextErr, err)
			}
			return &StageError{stage, created.ID, err}
		}
		return &StageError{stage, created.ID, err}
	}
	inputCh := make(chan error, 1)
	go func() {
		_, err := io.Copy(attached.Conn, bytes.NewReader(input))
		// Tools read one newline-framed JSON; EOF is deliberately unnecessary.
		inputCh <- err
	}()
	var stream streamOutput
	var response container.WaitResponse
	for inputCh != nil || streamCh != nil || wait.Result != nil {
		select {
		case <-runCtx.Done():
			return result, executionFailure("execution_deadline", runCtx.Err())
		case err := <-inputCh:
			inputCh = nil
			if err != nil {
				return result, executionFailure("stdin", err)
			}
		case output := <-streamCh:
			streamCh, stream = nil, output
			result.Stderr = string(output.stderr)
			if output.err != nil {
				return result, executionFailure("output", output.err)
			}
		case err := <-wait.Error:
			waitHandled = true
			return result, executionFailure("wait", err)
		case response = <-wait.Result:
			waitHandled = true
			wait.Result = nil
			if response.Error != nil && response.Error.Message != "" {
				return result, &StageError{"wait", created.ID, errors.New(response.Error.Message)}
			}
		}
	}
	inspected, err := m.engine.ContainerInspect(runCtx, created.ID, client.ContainerInspectOptions{})
	if err != nil {
		return result, &StageError{"inspect_exit", created.ID, err}
	}
	state := inspected.Container.State
	if state == nil || state.Running || state.Restarting || state.Paused || state.Pid != 0 {
		return result, errors.New("tool exit is not confirmed by Docker inspect")
	}
	result.ExitConfirmed, result.OOMKilled = true, state.OOMKilled
	result.StartedAt, result.FinishedAt = state.StartedAt, state.FinishedAt
	result.ExitCode = &state.ExitCode
	if state.OOMKilled {
		return result, errors.New("tool was OOM killed")
	}
	if response.StatusCode != int64(state.ExitCode) {
		return result, errors.New("Docker wait and inspect exit codes differ")
	}
	if state.ExitCode != 0 {
		return result, fmt.Errorf("tool exited with code %d", state.ExitCode)
	}
	if err := validateOutput(stream.stdout, expected); err != nil {
		return result, &StageError{"protocol", created.ID, err}
	}
	result.Stdout = bytes.TrimSpace(stream.stdout)
	return result, nil
}

func policy(spec toolSpec, name string, labels map[string]string) client.ContainerCreateOptions {
	pids := int64(64)
	return client.ContainerCreateOptions{
		Name: name,
		Config: &container.Config{
			Image: spec.image, Entrypoint: append([]string(nil), spec.entrypoint...), Cmd: []string{},
			User: "10001:10001", AttachStdin: true, AttachStdout: true, AttachStderr: true,
			OpenStdin: true, StdinOnce: true, Tty: false, NetworkDisabled: true, Labels: labels,
			Env:         []string{"PYTHONDONTWRITEBYTECODE=1", "PYTHONUNBUFFERED=1", "TMPDIR=/tmp", "HOME=/tmp", "OMP_NUM_THREADS=1", "OPENBLAS_NUM_THREADS=1"},
			Healthcheck: &container.HealthConfig{Test: []string{"NONE"}},
		},
		HostConfig: &container.HostConfig{
			NetworkMode: "none", ReadonlyRootfs: true, CapDrop: []string{"ALL"},
			SecurityOpt:   []string{"no-new-privileges=true"},
			RestartPolicy: container.RestartPolicy{Name: container.RestartPolicyDisabled},
			LogConfig:     container.LogConfig{Type: "none"},
			Tmpfs:         map[string]string{"/tmp": "rw,noexec,nosuid,nodev,size=58720256,mode=1777"},
			ShmSize:       8 * 1024 * 1024, IpcMode: container.IPCModePrivate,
			Resources: container.Resources{NanoCPUs: 1_000_000_000, Memory: 512 * 1024 * 1024, MemorySwap: 512 * 1024 * 1024, PidsLimit: &pids},
		},
	}
}

func (m *Manager) cleanup(result *Result, labels map[string]string) error {
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	resource := result.ContainerID
	if resource == "" {
		resource = result.ContainerName
	}
	var failures []error
	record := func(stage string, err error) {
		if err != nil {
			failures = append(failures, &StageError{stage, resource, err})
			result.CleanupErrors = append(result.CleanupErrors, stage+": "+err.Error())
		}
	}
	inspect := func() (client.ContainerInspectResult, error) {
		stepCtx, stop := context.WithTimeout(ctx, 3*time.Second)
		defer stop()
		return m.engine.ContainerInspect(stepCtx, resource, client.ContainerInspectOptions{})
	}
	info, err := inspect()
	if errors.Is(err, errdefs.ErrNotFound) {
		if result.CreationOutcomeUnknown {
			record("cleanup_unknown_create", errors.New("no container currently found; lost creation outcome requires later reconciliation"))
		} else {
			result.ExitConfirmed, result.CleanupComplete = true, true
		}
		return errors.Join(failures...)
	}
	if err != nil {
		record("cleanup_inspect", err)
		return errors.Join(failures...)
	}
	if info.Container.HostConfig != nil {
		result.CgroupNamespace = string(info.Container.HostConfig.CgroupnsMode)
	}
	if info.Container.Config == nil {
		record("cleanup_ownership", errors.New("container has no inspect config"))
		return errors.Join(failures...)
	}
	for key, value := range labels {
		if info.Container.Config.Labels[key] != value {
			record("cleanup_ownership", fmt.Errorf("container ownership label %s differs", key))
			return errors.Join(failures...)
		}
	}
	if info.Container.Config.Image != result.Image {
		record("cleanup_ownership", errors.New("container image differs"))
		return errors.Join(failures...)
	}
	result.CreationOutcomeUnknown = false
	if result.ContainerID == "" {
		result.ContainerID = info.Container.ID
		resource = info.Container.ID
	}
	active := func(state *container.State) bool {
		return state == nil || state.Running || state.Restarting || state.Paused || state.Pid != 0
	}
	if active(info.Container.State) {
		stepCtx, stop := context.WithTimeout(ctx, 3*time.Second)
		graceSeconds := 1
		_, err := m.engine.ContainerStop(stepCtx, resource, client.ContainerStopOptions{Timeout: &graceSeconds})
		stop()
		record("cleanup_stop", err)
		info, err = inspect()
		if err != nil {
			record("cleanup_inspect_after_stop", err)
		}
		if err != nil || active(info.Container.State) {
			stepCtx, stop = context.WithTimeout(ctx, 3*time.Second)
			_, err = m.engine.ContainerKill(stepCtx, resource, client.ContainerKillOptions{Signal: "SIGKILL"})
			stop()
			record("cleanup_kill", err)
		}
		verifyCtx, stopVerify := context.WithTimeout(ctx, 3*time.Second)
		defer stopVerify()
		for {
			info, err = inspect()
			if err != nil {
				record("cleanup_confirm_exit", err)
				return errors.Join(failures...)
			}
			if !active(info.Container.State) {
				break
			}
			select {
			case <-verifyCtx.Done():
				record("cleanup_confirm_exit", verifyCtx.Err())
				return errors.Join(failures...)
			case <-time.After(50 * time.Millisecond):
			}
		}
	}
	if info.Container.State == nil {
		record("cleanup_confirm_exit", errors.New("container has no exit state"))
		return errors.Join(failures...)
	}
	result.ExitConfirmed, result.OOMKilled = true, info.Container.State.OOMKilled
	result.ExitCode = &info.Container.State.ExitCode
	result.StartedAt, result.FinishedAt = info.Container.State.StartedAt, info.Container.State.FinishedAt
	stepCtx, stop := context.WithTimeout(ctx, 3*time.Second)
	_, err = m.engine.ContainerRemove(stepCtx, resource, client.ContainerRemoveOptions{RemoveVolumes: true, Force: false})
	stop()
	if err != nil && !errors.Is(err, errdefs.ErrNotFound) {
		record("cleanup_remove", err)
		return errors.Join(failures...)
	}
	_, err = inspect()
	if !errors.Is(err, errdefs.ErrNotFound) {
		if err == nil {
			err = errors.New("container still exists after removal")
		}
		record("cleanup_confirm_removed", err)
		return errors.Join(failures...)
	}
	result.CleanupComplete = true
	return errors.Join(failures...)
}

// DescribePolicy returns the fixed limits for engineering experiment records.
func DescribePolicy() map[string]any {
	return map[string]any{"network": "none", "user": "10001:10001", "readonly_rootfs": true,
		"cpu_quota_cores": 1, "memory_bytes": 512 * 1024 * 1024, "pids": 64,
		"tmp_bytes": 56 * 1024 * 1024, "shm_bytes": 8 * 1024 * 1024, "output_bytes": MaxJSONBytes,
		"deadline_max_seconds": 30, "log_driver": "none", "seccomp": "Docker default"}
}
