package sandbox

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"net"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/containerd/errdefs"
	"github.com/moby/moby/api/types/container"
	"github.com/moby/moby/client"
)

const testImage = "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
const testHash = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"

func requestJSON() []byte {
	return []byte(`{"schema_version":"0.1.0","tool_name":"financial_metrics","call_id":"test-call","input_hash":"` + testHash + `","snapshot":{}}`)
}
func responseJSON() string {
	return `{"schema_version":"0.1.0","tool_name":"financial_metrics","call_id":"test-call","input_hash":"` + testHash + `","status":"ok","result":{}}`
}

type fakeEngine struct {
	mu                 sync.Mutex
	order              []string
	create             client.ContainerCreateOptions
	peer               net.Conn
	stopSignal         chan struct{}
	running, removed   bool
	wait               chan container.WaitResponse
	input              string
	output             string
	stderr             string
	block              bool
	stopErr, removeErr error
	startErr           error
}

func (f *fakeEngine) ContainerCreate(_ context.Context, options client.ContainerCreateOptions) (client.ContainerCreateResult, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.create = options
	f.order = append(f.order, "create")
	return client.ContainerCreateResult{ID: "test-container"}, nil
}
func (f *fakeEngine) ContainerAttach(_ context.Context, _ string, _ client.ContainerAttachOptions) (client.ContainerAttachResult, error) {
	conn, peer := net.Pipe()
	f.mu.Lock()
	defer f.mu.Unlock()
	f.peer = peer
	f.stopSignal = make(chan struct{})
	f.order = append(f.order, "attach")
	return client.ContainerAttachResult{HijackedResponse: client.NewHijackedResponse(conn, "")}, nil
}
func (f *fakeEngine) ContainerWait(ctx context.Context, _ string, options client.ContainerWaitOptions) client.ContainerWaitResult {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.order = append(f.order, "wait:"+string(options.Condition))
	f.wait = make(chan container.WaitResponse, 1)
	errorCh := make(chan error, 1)
	go func() { <-ctx.Done(); errorCh <- ctx.Err() }()
	return client.ContainerWaitResult{Result: f.wait, Error: errorCh}
}
func (f *fakeEngine) ContainerStart(_ context.Context, _ string, _ client.ContainerStartOptions) (client.ContainerStartResult, error) {
	f.mu.Lock()
	f.order = append(f.order, "start")
	if f.startErr != nil {
		f.mu.Unlock()
		return client.ContainerStartResult{}, f.startErr
	}
	f.running = true
	peer, output, stderr, blocked, wait, stopSignal := f.peer, f.output, f.stderr, f.block, f.wait, f.stopSignal
	f.mu.Unlock()
	go func() {
		input, _ := bufio.NewReader(peer).ReadString('\n')
		f.mu.Lock()
		f.input = input
		f.mu.Unlock()
		if stderr != "" {
			_, _ = peer.Write(frame(2, stderr))
		}
		if blocked {
			<-stopSignal
		} else {
			_, _ = peer.Write(frame(1, output))
		}
		peer.Close()
		f.mu.Lock()
		f.running = false
		f.mu.Unlock()
		wait <- container.WaitResponse{StatusCode: 0}
	}()
	return client.ContainerStartResult{}, nil
}
func (f *fakeEngine) ContainerInspect(_ context.Context, _ string, _ client.ContainerInspectOptions) (client.ContainerInspectResult, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.order = append(f.order, "inspect")
	if f.removed {
		return client.ContainerInspectResult{}, errdefs.ErrNotFound
	}
	pid := 0
	if f.running {
		pid = 42
	}
	return client.ContainerInspectResult{Container: container.InspectResponse{ID: "test-container", Config: f.create.Config, HostConfig: f.create.HostConfig, State: &container.State{Running: f.running, Pid: pid, ExitCode: 0}}}, nil
}
func (f *fakeEngine) ContainerStop(_ context.Context, _ string, _ client.ContainerStopOptions) (client.ContainerStopResult, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.order = append(f.order, "stop")
	if f.stopErr != nil {
		return client.ContainerStopResult{}, f.stopErr
	}
	f.running = false
	close(f.stopSignal)
	f.peer.Close()
	return client.ContainerStopResult{}, nil
}
func (f *fakeEngine) ContainerKill(_ context.Context, _ string, _ client.ContainerKillOptions) (client.ContainerKillResult, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.order = append(f.order, "kill")
	f.running = false
	close(f.stopSignal)
	f.peer.Close()
	return client.ContainerKillResult{}, nil
}
func (f *fakeEngine) ContainerRemove(_ context.Context, _ string, options client.ContainerRemoveOptions) (client.ContainerRemoveResult, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.order = append(f.order, "remove")
	if options.Force || f.running {
		return client.ContainerRemoveResult{}, errors.New("unsafe remove")
	}
	if f.removeErr != nil {
		return client.ContainerRemoveResult{}, f.removeErr
	}
	f.removed = true
	if f.peer != nil {
		f.peer.Close()
	}
	return client.ContainerRemoveResult{}, nil
}

func TestRunRegistersWaitBeforeStartAndCleans(t *testing.T) {
	fake := &fakeEngine{output: responseJSON()}
	manager, err := New(fake, testImage)
	if err != nil {
		t.Fatal(err)
	}
	result, err := manager.Run(context.Background(), "financial_metrics", requestJSON(), time.Second)
	if err != nil || !result.ExitConfirmed || !result.CleanupComplete || len(result.Stdout) == 0 {
		t.Fatalf("result=%+v err=%v", result, err)
	}
	fake.mu.Lock()
	defer fake.mu.Unlock()
	if strings.Join(fake.order[:4], ",") != "create,attach,wait:next-exit,start" {
		t.Fatalf("order: %v", fake.order)
	}
	if !strings.HasSuffix(fake.input, "\n") || !json.Valid([]byte(strings.TrimSpace(fake.input))) {
		t.Fatal("input is not JSON newline framed")
	}
	cfg, host := fake.create.Config, fake.create.HostConfig
	if cfg.User != "10001:10001" || cfg.Tty || !host.ReadonlyRootfs || host.NetworkMode != "none" || host.Resources.Memory != 512*1024*1024 || *host.Resources.PidsLimit != 64 || host.ShmSize != 8*1024*1024 {
		t.Fatalf("incorrect container policy")
	}
	if len(host.Binds) != 0 || len(host.Mounts) != 0 || host.Privileged || host.LogConfig.Type != "none" {
		t.Fatal("unexpected privilege, mounts, or log policy")
	}
}

func TestDeadlineStopsToolAndPreservesCleanupFailure(t *testing.T) {
	stopFailure := errors.New("simulated stop failure")
	marker := "{\"probe_event\":\"load_started\",\"mode\":\"timeout\"}\n"
	fake := &fakeEngine{block: true, stopErr: stopFailure, stderr: marker}
	manager, _ := New(fake, testImage)
	result, err := manager.Run(context.Background(), "financial_metrics", requestJSON(), 30*time.Millisecond)
	if !errors.Is(err, context.DeadlineExceeded) || !errors.Is(err, stopFailure) || !result.CleanupComplete || !result.ExitConfirmed {
		t.Fatalf("result=%+v err=%v", result, err)
	}
	var stage *StageError
	if !errors.As(err, &stage) || stage.Stage != "execution_deadline" || result.Stderr != marker {
		t.Fatalf("lost execution stage or stderr: result=%+v err=%v", result, err)
	}
	fake.mu.Lock()
	defer fake.mu.Unlock()
	if !strings.Contains(strings.Join(fake.order, ","), "stop,inspect,kill") {
		t.Fatalf("no explicit stop/kill: %v", fake.order)
	}
}

func TestStartDeadlineIsNotExecutionDeadline(t *testing.T) {
	fake := &fakeEngine{startErr: context.DeadlineExceeded}
	manager, _ := New(fake, testImage)
	result, err := manager.Run(context.Background(), "financial_metrics", requestJSON(), time.Second)
	var stage *StageError
	if !errors.Is(err, context.DeadlineExceeded) || !errors.As(err, &stage) || stage.Stage != "start" || !result.CleanupComplete {
		t.Fatalf("setup timeout misclassified: result=%+v err=%v", result, err)
	}
}

func TestRemoveFailureCannotBeReportedAsSuccess(t *testing.T) {
	removeFailure := errors.New("simulated remove failure")
	fake := &fakeEngine{output: responseJSON(), removeErr: removeFailure}
	manager, _ := New(fake, testImage)
	result, err := manager.Run(context.Background(), "financial_metrics", requestJSON(), time.Second)
	if !errors.Is(err, removeFailure) || result.CleanupComplete || !result.ExitConfirmed {
		t.Fatalf("result=%+v err=%v", result, err)
	}
}

func TestInputAndOutputIdentityBoundaries(t *testing.T) {
	if _, err := New(&fakeEngine{}, "finrun:latest"); err == nil {
		t.Fatal("mutable image was accepted")
	}
	manager, _ := New(&fakeEngine{}, testImage)
	if _, err := manager.Run(context.Background(), "shell", requestJSON(), time.Second); err == nil {
		t.Fatal("unregistered tool accepted")
	}
	if _, _, err := prepareInput(bytes.Repeat([]byte("x"), MaxJSONBytes+1), "financial_metrics"); err == nil {
		t.Fatal("oversize input accepted")
	}
	if _, _, err := prepareInput(append(requestJSON(), requestJSON()...), "financial_metrics"); err == nil {
		t.Fatal("multiple JSON objects accepted")
	}
	_, id, err := prepareInput(requestJSON(), "financial_metrics")
	if err != nil {
		t.Fatal(err)
	}
	if err := validateOutput([]byte(strings.Replace(responseJSON(), "test-call", "stale-call", 1)), id); err == nil {
		t.Fatal("stale response accepted")
	}
	if err := validateOutput([]byte(responseJSON()+`{}`), id); err == nil {
		t.Fatal("multiple outputs accepted")
	}
	if err := validateOutput([]byte(strings.Replace(responseJSON(), `"status":"ok"`, `"status":"error","status":"ok"`, 1)), id); err == nil {
		t.Fatal("duplicate output status accepted")
	}
	if err := singleObject([]byte(`{"outer":{"value":"1","value":"2"}}`)); err == nil {
		t.Fatal("nested duplicate keys accepted")
	}
}
