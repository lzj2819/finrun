// Package worker owns one trusted Python driver container per persisted attempt.
// It has no task state authority. Callers persist Intent before Start and retain
// the execution slot until all related operations and resources are confirmed gone.
package worker

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/url"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/containerd/errdefs"
	"github.com/moby/moby/api/types/container"
	"github.com/moby/moby/client"
)

var identifier = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$`)
var imagePattern = regexp.MustCompile(`^(sha256:[a-f0-9]{64}|[a-z0-9][a-z0-9._:/-]*@sha256:[a-f0-9]{64})$`)
var tokenPattern = regexp.MustCompile(`^[A-Za-z0-9_-]{32,256}$`)
var hostname = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9.-]{0,252}$`)

type Engine interface {
	ContainerCreate(context.Context, client.ContainerCreateOptions) (client.ContainerCreateResult, error)
	ContainerAttach(context.Context, string, client.ContainerAttachOptions) (client.ContainerAttachResult, error)
	ContainerStart(context.Context, string, client.ContainerStartOptions) (client.ContainerStartResult, error)
	ContainerWait(context.Context, string, client.ContainerWaitOptions) client.ContainerWaitResult
	ContainerInspect(context.Context, string, client.ContainerInspectOptions) (client.ContainerInspectResult, error)
	ContainerStop(context.Context, string, client.ContainerStopOptions) (client.ContainerStopResult, error)
	ContainerKill(context.Context, string, client.ContainerKillOptions) (client.ContainerKillResult, error)
	ContainerRemove(context.Context, string, client.ContainerRemoveOptions) (client.ContainerRemoveResult, error)
	Ping(context.Context, client.PingOptions) (client.PingResult, error)
}

// Ping reports whether the container engine answers. The degraded runtime uses
// it to reconnect before reclaiming work; it never mutates state.
func (m *Manager) Ping(ctx context.Context) error {
	_, err := m.engine.Ping(ctx, client.PingOptions{})
	return err
}

type Config struct {
	Image, DeploymentID, NetworkMode string
	AgentEnabled                     bool
}
type Intent struct {
	RunID, AttemptID string
	Epoch            int64
	PipelineKind     string
}
type Bootstrap struct {
	ProtocolVersion int    `json:"protocol_version"`
	RunID           string `json:"run_id"`
	AttemptID       string `json:"attempt_id"`
	Epoch           int64  `json:"epoch"`
	AttemptToken    string `json:"attempt_token"`
	GoURL           string `json:"go_url"`
	ModelKey        string `json:"model_key,omitempty"`
	// ModelGatewayURL routes model traffic through the local gateway instead
	// of the provider directly; ModelKey then carries a per-run token.
	ModelGatewayURL string `json:"model_gateway_url,omitempty"`
	ModelName       string `json:"model_name,omitempty"`
	// ReviewerModel optionally runs the reviewer role on a different tier of
	// the same provider family (附H #6: reviewer != generator tier). Empty
	// means every role shares ModelName.
	ReviewerModel string `json:"reviewer_model,omitempty"`
	CheckpointDSN string `json:"checkpoint_dsn,omitempty"`
	ModelProxy    string `json:"model_proxy,omitempty"`
	ModelMode     string `json:"model_mode,omitempty"`
	LiveApproval  string `json:"live_approval,omitempty"`
}
type Evidence struct {
	ContainerID            string   `json:"container_id,omitempty"`
	ContainerName          string   `json:"container_name"`
	Image                  string   `json:"image"`
	State                  string   `json:"state,omitempty"`
	StartedAt              string   `json:"started_at,omitempty"`
	FinishedAt             string   `json:"finished_at,omitempty"`
	Stdout                 string   `json:"stdout,omitempty"`
	Stderr                 string   `json:"stderr,omitempty"`
	ExitCode               *int     `json:"exit_code,omitempty"`
	Running                bool     `json:"running"`
	OOMKilled              bool     `json:"oom_killed"`
	ExitConfirmed          bool     `json:"exit_confirmed"`
	CleanupComplete        bool     `json:"cleanup_complete"`
	CreationOutcomeUnknown bool     `json:"creation_outcome_unknown"`
	CleanupErrors          []string `json:"cleanup_errors,omitempty"`
}
type Manager struct {
	engine Engine
	config Config
}

func New(engine Engine, config Config) (*Manager, error) {
	if engine == nil || !imagePattern.MatchString(config.Image) || !identifier.MatchString(config.DeploymentID) {
		return nil, errors.New("worker requires Engine, content-addressed image and deployment identity")
	}
	if config.NetworkMode == "" {
		config.NetworkMode = "bridge"
	}
	if !identifier.MatchString(config.NetworkMode) || config.NetworkMode == "host" || config.NetworkMode == "none" {
		return nil, errors.New("worker network must be bridge or an explicit project network")
	}
	return &Manager{engine, config}, nil
}

// Name is deterministic so a lost create response can be reconciled by DB intent.
// Start/Inspect/StopAndRemove validate the intent before using this name.
func Name(intent Intent) string { return "finrun-worker-" + intent.AttemptID }
func validateIntent(intent Intent) error {
	if !identifier.MatchString(intent.RunID) || !identifier.MatchString(intent.AttemptID) || intent.Epoch < 1 {
		return errors.New("invalid worker intent")
	}
	if intent.PipelineKind != "" && intent.PipelineKind != "history_view" && intent.PipelineKind != "history_research" && intent.PipelineKind != "history_check" {
		return errors.New("unregistered worker pipeline")
	}
	return nil
}
func (m *Manager) labels(intent Intent) map[string]string {
	labels := map[string]string{"io.finrun.project": "finrun", "io.finrun.component": "worker",
		"io.finrun.deployment": m.config.DeploymentID, "io.finrun.run_id": intent.RunID,
		"io.finrun.attempt_id": intent.AttemptID, "io.finrun.epoch": strconv.FormatInt(intent.Epoch, 10),
		"io.finrun.image": m.config.Image}
	if intent.PipelineKind != "" {
		labels["io.finrun.pipeline"] = intent.PipelineKind
	}
	return labels
}
func (m *Manager) base(intent Intent) Evidence {
	return Evidence{ContainerName: Name(intent), Image: m.config.Image}
}
func bootstrapBytes(intent Intent, boot Bootstrap) ([]byte, error) {
	if err := validateIntent(intent); err != nil {
		return nil, err
	}
	if (boot.ProtocolVersion < 1 || boot.ProtocolVersion > 15) || boot.RunID != intent.RunID || boot.AttemptID != intent.AttemptID || boot.Epoch != intent.Epoch || !tokenPattern.MatchString(boot.AttemptToken) {
		return nil, errors.New("bootstrap identity/token is invalid")
	}
	if (intent.PipelineKind == "history_view") != (boot.ProtocolVersion == 3) {
		return nil, errors.New("data-only bootstrap pipeline mismatch")
	}
	if (intent.PipelineKind == "history_research") != (boot.ProtocolVersion == 4 || boot.ProtocolVersion == 6 || boot.ProtocolVersion == 7 || boot.ProtocolVersion == 8 || boot.ProtocolVersion == 9 || boot.ProtocolVersion == 10 || boot.ProtocolVersion == 11 || boot.ProtocolVersion == 12 || boot.ProtocolVersion == 13 || boot.ProtocolVersion == 14 || boot.ProtocolVersion == 15) {
		return nil, errors.New("research bootstrap pipeline mismatch")
	}
	if (intent.PipelineKind == "history_check") != (boot.ProtocolVersion == 5) {
		return nil, errors.New("check bootstrap pipeline mismatch")
	}
	if boot.ProtocolVersion != 4 && boot.ProtocolVersion != 6 && boot.ProtocolVersion != 7 && boot.ProtocolVersion != 8 && boot.ProtocolVersion != 9 && boot.ProtocolVersion != 10 && boot.ProtocolVersion != 11 && boot.ProtocolVersion != 12 && boot.ProtocolVersion != 13 && boot.ProtocolVersion != 14 && boot.ProtocolVersion != 15 && boot.ModelMode != "" {
		return nil, errors.New("model mode requires history research bootstrap")
	}
	if (boot.ProtocolVersion == 4 || boot.ProtocolVersion == 6 || boot.ProtocolVersion == 7 || boot.ProtocolVersion == 8 || boot.ProtocolVersion == 9 || boot.ProtocolVersion == 10 || boot.ProtocolVersion == 11 || boot.ProtocolVersion == 12 || boot.ProtocolVersion == 13 || boot.ProtocolVersion == 14 || boot.ProtocolVersion == 15) && (boot.ModelMode != "mock" && boot.ModelMode != "live") {
		return nil, errors.New("explicit model mode required")
	}
	if boot.LiveApproval != "" && (boot.ProtocolVersion != 14 && boot.ProtocolVersion != 15 || boot.ModelMode != "live") {
		return nil, errors.New("live approval requires protocol14/15 live")
	}
	if boot.ProtocolVersion == 14 && boot.ModelMode == "live" && boot.LiveApproval != "agent-a28-reader-live-20261026" && boot.LiveApproval != "research28-production" && boot.LiveApproval != "agent-a28-reader-recovery-live-20261026" && boot.LiveApproval != "agent-a28-reading3-live-20261026" {
		return nil, errors.New("protocol14 live approval required")
	}
	if boot.ProtocolVersion == 15 && boot.ModelMode == "live" && boot.LiveApproval != "investigation-canary-production" {
		return nil, errors.New("protocol15 live approval required")
	}
	if (boot.ProtocolVersion == 3 || boot.ProtocolVersion == 5) && (boot.ModelKey != "" || boot.ModelName != "" || boot.ReviewerModel != "" || boot.CheckpointDSN != "" || boot.ModelProxy != "" || boot.ModelGatewayURL != "") {
		return nil, errors.New("data-only worker cannot receive model/checkpoint configuration")
	}
	if (boot.ProtocolVersion == 2 || boot.ProtocolVersion == 4 || boot.ProtocolVersion == 6 || boot.ProtocolVersion == 7 || boot.ProtocolVersion == 8 || boot.ProtocolVersion == 9 || boot.ProtocolVersion == 10 || boot.ProtocolVersion == 11 || boot.ProtocolVersion == 12 || boot.ProtocolVersion == 13 || boot.ProtocolVersion == 14 || boot.ProtocolVersion == 15) && (boot.ModelKey == "" || boot.CheckpointDSN == "" || (boot.ModelName != "deepseek-flash" && boot.ModelName != "deepseek-v4-pro")) {
		return nil, errors.New("agent configuration is missing")
	}
	if boot.ReviewerModel != "" && boot.ReviewerModel != "deepseek-flash" && boot.ReviewerModel != "deepseek-v4-pro" {
		return nil, errors.New("reviewer model must be a supported tier")
	}
	if boot.ModelGatewayURL != "" {
		g, gatewayErr := url.Parse(boot.ModelGatewayURL)
		if gatewayErr != nil || (g.Scheme != "http" && g.Scheme != "https") || g.User != nil || g.Host == "" || g.RawQuery != "" || g.Fragment != "" || len(boot.ModelGatewayURL) > 320 {
			return nil, errors.New("model gateway requires a valid HTTP(S) URL")
		}
	}
	u, err := url.Parse(boot.GoURL)
	if err != nil || (u.Scheme != "http" && u.Scheme != "https") || u.User != nil || !hostname.MatchString(u.Hostname()) || (u.Path != "" && u.Path != "/") || u.RawQuery != "" || u.Fragment != "" || len(boot.GoURL) > 320 {
		return nil, errors.New("bootstrap requires a fixed HTTP origin")
	}
	port, err := strconv.Atoi(u.Port())
	if err != nil || port < 1 || port > 65535 {
		return nil, errors.New("bootstrap requires explicit valid origin port")
	}
	raw, err := json.Marshal(boot)
	if err != nil {
		return nil, err
	}
	if len(raw)+1 > 16*1024 {
		return nil, errors.New("bootstrap exceeds 16 KiB")
	}
	return append(raw, '\n'), nil
}

type Session struct {
	manager         *Manager
	intent          Intent
	attached        client.ContainerAttachResult
	output          chan streamOutput
	evidence        Evidence
	token           string
	secrets         []string
	waitMu          sync.Mutex
	waited          bool
	protocolVersion int
}

func (s *Session) Evidence() Evidence { return s.evidence }

// Start never silently adopts an existing container and never auto-restarts.
// On any error the caller must reconcile the persisted intent. A nonnil Session
// preserves deterministic name and unknown-create evidence even if Create failed.
func (m *Manager) Start(ctx context.Context, intent Intent, boot Bootstrap) (*Session, error) {
	raw, err := bootstrapBytes(intent, boot)
	if err != nil {
		return nil, err
	}
	s := &Session{manager: m, intent: intent, evidence: m.base(intent), token: boot.AttemptToken, protocolVersion: boot.ProtocolVersion}
	s.secrets = []string{boot.AttemptToken, boot.ModelKey, boot.CheckpointDSN, boot.ModelProxy}
	options := m.policy(intent)
	if boot.ProtocolVersion == 6 {
		options.Config.Entrypoint = []string{"python", "-m", "finrun_agent.research"}
	}
	if boot.ProtocolVersion == 7 {
		options.Config.Entrypoint = []string{"python", "-m", "finrun_agent.research_v21"}
	}
	if boot.ProtocolVersion == 8 {
		options.Config.Entrypoint = []string{"python", "-m", "finrun_agent.research_v22"}
	}
	if boot.ProtocolVersion == 9 {
		options.Config.Entrypoint = []string{"python", "-m", "finrun_agent.research_v23"}
	}
	if boot.ProtocolVersion == 12 {
		options.Config.Entrypoint = []string{"python", "-m", "finrun_agent.research_v26"}
	}
	if boot.ProtocolVersion == 14 {
		options.Config.Entrypoint = []string{"python", "-m", "finrun_agent.research_v28"}
	}
	if boot.ProtocolVersion == 15 {
		options.Config.Entrypoint = []string{"python", "-m", "finrun_agent.investigation_v1"}
	}
	if boot.ProtocolVersion == 13 {
		options.Config.Entrypoint = []string{"python", "-m", "finrun_agent.research_v27"}
	}
	if boot.ProtocolVersion == 11 {
		options.Config.Entrypoint = []string{"python", "-m", "finrun_agent.research_v25"}
	}
	if boot.ProtocolVersion == 10 {
		options.Config.Entrypoint = []string{"python", "-m", "finrun_agent.research_v24"}
	}
	created, err := m.engine.ContainerCreate(ctx, options)
	s.evidence.ContainerID = created.ID
	if err != nil {
		s.evidence.CreationOutcomeUnknown = created.ID == ""
		return s, fmt.Errorf("worker create: %w", err)
	}
	if created.ID == "" {
		s.evidence.CreationOutcomeUnknown = true
		return s, errors.New("worker create returned no ID")
	}
	if len(created.Warnings) > 0 {
		return s, errors.New("worker policy warnings; refused to start")
	}
	attached, err := m.engine.ContainerAttach(ctx, created.ID, client.ContainerAttachOptions{Stream: true, Stdin: true, Stdout: true, Stderr: true})
	if err != nil {
		return s, fmt.Errorf("worker attach: %w", err)
	}
	s.attached = attached
	s.output = make(chan streamOutput, 1)
	output := s.output
	go func() { output <- collect(attached.Reader) }()
	if _, err = m.engine.ContainerStart(ctx, created.ID, client.ContainerStartOptions{}); err != nil {
		s.Close()
		return s, fmt.Errorf("worker start: %w", err)
	}
	s.evidence.Running = true
	writeDone := make(chan error, 1)
	go func() { _, err := io.Copy(attached.Conn, bytes.NewReader(raw)); writeDone <- err }()
	select {
	case err = <-writeDone:
		if err != nil {
			s.Close()
			return s, errors.New("worker bootstrap write failed")
		}
	case <-ctx.Done():
		s.Close()
		return s, ctx.Err()
	}
	inspectCtx, stopInspect := context.WithTimeout(ctx, 3*time.Second)
	evidence, inspectErr := m.Inspect(inspectCtx, intent)
	stopInspect()
	if inspectErr != nil || evidence.CleanupComplete {
		s.Close()
		if inspectErr == nil {
			inspectErr = errors.New("worker disappeared after Start")
		}
		return s, fmt.Errorf("worker inspect_start: %w", inspectErr)
	}
	s.evidence = evidence
	return s, nil
}

// Close only closes the attach transport. It does not assert container exit.
func (s *Session) Close() {
	if s.attached.Conn != nil {
		s.attached.Close()
	}
}

// Wait is single-use. It verifies actual Docker exit and safe stdout identity,
// but cleanup remains an explicit operation whose evidence the caller persists.
func (s *Session) Wait(ctx context.Context) (Evidence, error) {
	s.waitMu.Lock()
	defer s.waitMu.Unlock()
	if s.waited {
		return s.evidence, errors.New("worker Wait is single-use")
	}
	s.waited = true
	defer s.Close()
	waitCtx, cancel := context.WithCancel(ctx)
	defer cancel()
	wait := s.manager.engine.ContainerWait(waitCtx, s.evidence.ContainerID, client.ContainerWaitOptions{Condition: container.WaitConditionNotRunning})
	handled := false
	defer func() {
		if !handled {
			cancel()
			go func() {
				select {
				case <-wait.Result:
				case <-wait.Error:
				}
			}()
		}
	}()
	var response container.WaitResponse
	var output streamOutput
	gotOutput, gotWait := false, false
	for !gotOutput || !gotWait {
		select {
		case <-ctx.Done():
			return s.evidence, ctx.Err()
		case result := <-s.output:
			gotOutput = true
			s.output = nil
			output = result
			s.evidence.Stdout = strings.ReplaceAll(string(result.stdout), s.token, "[REDACTED]")
			s.evidence.Stderr = strings.ReplaceAll(string(result.stderr), s.token, "[REDACTED]")
			for _, secret := range s.secrets {
				if secret != "" {
					s.evidence.Stdout = strings.ReplaceAll(s.evidence.Stdout, secret, "[REDACTED]")
					s.evidence.Stderr = strings.ReplaceAll(s.evidence.Stderr, secret, "[REDACTED]")
				}
			}
			if result.err != nil {
				return s.evidence, result.err
			}
		case err := <-wait.Error:
			handled = true
			return s.evidence, fmt.Errorf("worker wait: %w", err)
		case response = <-wait.Result:
			handled = true
			gotWait = true
			wait.Result = nil
			if response.Error != nil && response.Error.Message != "" {
				return s.evidence, errors.New("Docker reported worker wait error")
			}
		}
	}
	evidence, err := s.manager.Inspect(ctx, s.intent)
	evidence.Stdout, evidence.Stderr = s.evidence.Stdout, s.evidence.Stderr
	s.evidence = evidence
	if err != nil {
		return evidence, err
	}
	if !evidence.ExitConfirmed || evidence.CleanupComplete || evidence.ExitCode == nil {
		return evidence, errors.New("worker exit state is not confirmed")
	}
	if response.StatusCode != int64(*evidence.ExitCode) || *evidence.ExitCode != 0 || evidence.OOMKilled {
		return evidence, errors.New("worker failed or Docker exit evidence differs")
	}
	if err := validateSummary(output.stdout, s.intent, s.protocolVersion); err != nil {
		return evidence, err
	}
	return evidence, nil
}

func (m *Manager) policy(intent Intent) client.ContainerCreateOptions {
	pids := int64(64)
	module := "finrun_worker"
	if m.config.AgentEnabled {
		module = "finrun_agent"
	}
	if intent.PipelineKind == "history_view" || intent.PipelineKind == "history_check" {
		module = "finrun_worker.history"
	}
	if intent.PipelineKind == "history_research" {
		module = "finrun_agent.history"
	}
	return client.ContainerCreateOptions{Name: Name(intent), Config: &container.Config{
		Image: m.config.Image, Entrypoint: []string{"python", "-m", module}, Cmd: []string{}, User: "10001:10001",
		AttachStdin: true, AttachStdout: true, AttachStderr: true, OpenStdin: true, StdinOnce: true, Tty: false, Labels: m.labels(intent),
		Env:         []string{"PYTHONUNBUFFERED=1", "PYTHONDONTWRITEBYTECODE=1", "PYTHONPATH=/opt/finrun/python", "HOME=/tmp", "TMPDIR=/tmp"},
		Healthcheck: &container.HealthConfig{Test: []string{"NONE"}},
	}, HostConfig: &container.HostConfig{NetworkMode: container.NetworkMode(m.config.NetworkMode), ReadonlyRootfs: true,
		CapDrop: []string{"ALL"}, SecurityOpt: []string{"no-new-privileges=true"}, RestartPolicy: container.RestartPolicy{Name: container.RestartPolicyDisabled},
		LogConfig: container.LogConfig{Type: "none"}, Tmpfs: map[string]string{"/tmp": "rw,noexec,nosuid,nodev,size=33554432,mode=1777"},
		ShmSize: 8 * 1024 * 1024, IpcMode: container.IPCModePrivate,
		Resources: container.Resources{NanoCPUs: 1_000_000_000, Memory: 512 * 1024 * 1024, MemorySwap: 512 * 1024 * 1024, PidsLimit: &pids},
	}}
}

// WithImage shares the same local Engine/network/deployment ownership while
// keeping legacy image pins and the new history image selection independent.
func (m *Manager) WithImage(image string) (*Manager, error) {
	config := m.config
	config.Image = image
	return New(m.engine, config)
}

func (m *Manager) inspect(ctx context.Context, intent Intent) (client.ContainerInspectResult, Evidence, error) {
	evidence := m.base(intent)
	if err := validateIntent(intent); err != nil {
		return client.ContainerInspectResult{}, evidence, err
	}
	info, err := m.engine.ContainerInspect(ctx, Name(intent), client.ContainerInspectOptions{})
	if errors.Is(err, errdefs.ErrNotFound) {
		evidence.State = "absent"
		evidence.ExitConfirmed = true
		evidence.CleanupComplete = true
		return info, evidence, nil
	}
	if err != nil {
		return info, evidence, err
	}
	if info.Container.Config == nil || info.Container.Config.Image != m.config.Image {
		return info, evidence, errors.New("worker ownership/image mismatch")
	}
	for key, value := range m.labels(intent) {
		if info.Container.Config.Labels[key] != value {
			return info, evidence, errors.New("worker ownership label mismatch")
		}
	}
	evidence.ContainerID = info.Container.ID
	state := info.Container.State
	if state == nil {
		return info, evidence, errors.New("worker inspect has no state")
	}
	evidence.State = string(state.Status)
	evidence.Running = active(state)
	evidence.ExitConfirmed = !evidence.Running
	evidence.OOMKilled = state.OOMKilled
	evidence.StartedAt = state.StartedAt
	evidence.FinishedAt = state.FinishedAt
	if evidence.ExitConfirmed {
		code := state.ExitCode
		evidence.ExitCode = &code
	}
	return info, evidence, nil
}
func active(state *container.State) bool {
	return state == nil || state.Running || state.Restarting || state.Paused || state.Pid != 0
}
func (m *Manager) Inspect(ctx context.Context, intent Intent) (Evidence, error) {
	_, evidence, err := m.inspect(ctx, intent)
	return evidence, err
}

// StopAndRemove operates only on the deterministic name matched to DB intent,
// deployment, run, attempt, epoch and content-addressed image. A 404 records only
// a point-in-time observation, never proof that an in-flight unknown Create died.
func (m *Manager) StopAndRemove(ctx context.Context, intent Intent) (Evidence, error) {
	ctx, cancel := context.WithTimeout(ctx, 15*time.Second)
	defer cancel()
	_, evidence, err := m.inspect(ctx, intent)
	if err != nil || evidence.CleanupComplete {
		return evidence, err
	}
	var failures []error
	record := func(stage string, err error) {
		if err != nil {
			evidence.CleanupErrors = append(evidence.CleanupErrors, stage)
			failures = append(failures, fmt.Errorf("worker %s: %w", stage, err))
		}
	}
	if evidence.Running {
		seconds := 1
		stopCtx, stop := context.WithTimeout(ctx, 3*time.Second)
		_, err := m.engine.ContainerStop(stopCtx, evidence.ContainerID, client.ContainerStopOptions{Timeout: &seconds})
		stop()
		record("stop", err)
		_, current, inspectErr := m.inspect(ctx, intent)
		if inspectErr != nil || current.Running {
			killCtx, stopKill := context.WithTimeout(ctx, 3*time.Second)
			_, err = m.engine.ContainerKill(killCtx, evidence.ContainerID, client.ContainerKillOptions{Signal: "SIGKILL"})
			stopKill()
			record("kill", err)
		}
	}
	for {
		_, current, inspectErr := m.inspect(ctx, intent)
		if inspectErr != nil {
			record("confirm_exit", inspectErr)
			return evidence, errors.Join(failures...)
		}
		current.CleanupErrors = evidence.CleanupErrors
		evidence = current
		if evidence.CleanupComplete {
			return evidence, errors.Join(failures...)
		}
		if evidence.ExitConfirmed {
			break
		}
		select {
		case <-ctx.Done():
			record("confirm_exit", ctx.Err())
			return evidence, errors.Join(failures...)
		case <-time.After(50 * time.Millisecond):
		}
	}
	_, err = m.engine.ContainerRemove(ctx, evidence.ContainerID, client.ContainerRemoveOptions{RemoveVolumes: true, Force: false})
	if err != nil && !errors.Is(err, errdefs.ErrNotFound) {
		record("remove", err)
		return evidence, errors.Join(failures...)
	}
	_, after, err := m.inspect(ctx, intent)
	if err != nil || !after.CleanupComplete {
		if err == nil {
			err = errors.New("container still exists after removal")
		}
		record("confirm_removed", err)
		return evidence, errors.Join(failures...)
	}
	evidence.CleanupComplete = true
	return evidence, errors.Join(failures...)
}
