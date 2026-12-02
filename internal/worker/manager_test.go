package worker

import (
	"bufio"
	"bytes"
	"context"
	"encoding/binary"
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

func testIntent() Intent { return Intent{RunID: "run-one", AttemptID: "attempt-one", Epoch: 1} }
func testBoot() Bootstrap {
	return Bootstrap{ProtocolVersion: 1, RunID: "run-one", AttemptID: "attempt-one", Epoch: 1, AttemptToken: strings.Repeat("a", 40), GoURL: "http://host.docker.internal:8081"}
}
func summary() string {
	return `{"protocol_version":1,"run_id":"run-one","attempt_id":"attempt-one","status":"candidate_submitted","snapshot_id":"s","snapshot_hash":"` + strings.Repeat("b", 64) + `","metrics_ref":"sha256:` + strings.Repeat("c", 64) + `"}`
}
func frame(stream byte, raw string) []byte {
	var b bytes.Buffer
	header := [8]byte{stream}
	binary.BigEndian.PutUint32(header[4:], uint32(len(raw)))
	b.Write(header[:])
	b.WriteString(raw)
	return b.Bytes()
}

type fakeEngine struct {
	mu                                                 sync.Mutex
	create                                             client.ContainerCreateOptions
	peer                                               net.Conn
	done                                               chan struct{}
	once                                               sync.Once
	running, removed, block                            bool
	output, input                                      string
	stopErr, removeErr, createErr, inspectErr, pingErr error
	stops, kills, removes                              int
}

func (f *fakeEngine) Ping(_ context.Context, _ client.PingOptions) (client.PingResult, error) {
	if f.pingErr != nil {
		return client.PingResult{}, f.pingErr
	}
	return client.PingResult{}, nil
}
func (f *fakeEngine) ContainerCreate(_ context.Context, options client.ContainerCreateOptions) (client.ContainerCreateResult, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.create = options
	f.done = make(chan struct{})
	if f.createErr != nil {
		return client.ContainerCreateResult{}, f.createErr
	}
	return client.ContainerCreateResult{ID: "fake-worker"}, nil
}
func (f *fakeEngine) ContainerAttach(_ context.Context, _ string, _ client.ContainerAttachOptions) (client.ContainerAttachResult, error) {
	conn, peer := net.Pipe()
	f.mu.Lock()
	f.peer = peer
	f.mu.Unlock()
	return client.ContainerAttachResult{HijackedResponse: client.NewHijackedResponse(conn, "")}, nil
}
func (f *fakeEngine) finish() {
	f.mu.Lock()
	f.running = false
	f.mu.Unlock()
	f.once.Do(func() { close(f.done) })
}
func (f *fakeEngine) ContainerStart(_ context.Context, _ string, _ client.ContainerStartOptions) (client.ContainerStartResult, error) {
	f.mu.Lock()
	f.running = true
	peer, blocked, output := f.peer, f.block, f.output
	f.mu.Unlock()
	go func() {
		raw, _ := bufio.NewReader(peer).ReadString('\n')
		f.mu.Lock()
		f.input = raw
		f.mu.Unlock()
		if blocked {
			<-f.done
		} else {
			_, _ = peer.Write(frame(1, output))
			f.finish()
		}
		_ = peer.Close()
	}()
	return client.ContainerStartResult{}, nil
}
func (f *fakeEngine) ContainerWait(ctx context.Context, _ string, options client.ContainerWaitOptions) client.ContainerWaitResult {
	response := make(chan container.WaitResponse, 1)
	failures := make(chan error, 1)
	go func() {
		select {
		case <-ctx.Done():
			failures <- ctx.Err()
		case <-f.done:
			response <- container.WaitResponse{StatusCode: 0}
		}
	}()
	return client.ContainerWaitResult{Result: response, Error: failures}
}
func (f *fakeEngine) ContainerInspect(_ context.Context, _ string, _ client.ContainerInspectOptions) (client.ContainerInspectResult, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	if f.inspectErr != nil {
		return client.ContainerInspectResult{}, f.inspectErr
	}
	if f.removed {
		return client.ContainerInspectResult{}, errdefs.ErrNotFound
	}
	pid := 0
	status := container.StateExited
	if f.running {
		pid = 12
		status = container.StateRunning
	}
	return client.ContainerInspectResult{Container: container.InspectResponse{ID: "fake-worker", Config: f.create.Config, HostConfig: f.create.HostConfig, State: &container.State{Status: status, Running: f.running, Pid: pid, ExitCode: 0}}}, nil
}
func (f *fakeEngine) ContainerStop(_ context.Context, _ string, _ client.ContainerStopOptions) (client.ContainerStopResult, error) {
	f.mu.Lock()
	f.stops++
	err := f.stopErr
	f.mu.Unlock()
	if err != nil {
		return client.ContainerStopResult{}, err
	}
	f.finish()
	return client.ContainerStopResult{}, nil
}
func (f *fakeEngine) ContainerKill(_ context.Context, _ string, _ client.ContainerKillOptions) (client.ContainerKillResult, error) {
	f.mu.Lock()
	f.kills++
	f.mu.Unlock()
	f.finish()
	return client.ContainerKillResult{}, nil
}
func (f *fakeEngine) ContainerRemove(_ context.Context, _ string, options client.ContainerRemoveOptions) (client.ContainerRemoveResult, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.removes++
	if f.running || options.Force {
		return client.ContainerRemoveResult{}, errors.New("unsafe remove")
	}
	if f.removeErr != nil {
		return client.ContainerRemoveResult{}, f.removeErr
	}
	f.removed = true
	return client.ContainerRemoveResult{}, nil
}
func manager(f *fakeEngine) *Manager {
	m, _ := New(f, Config{Image: testImage, DeploymentID: "local-dev", NetworkMode: "bridge"})
	return m
}

func TestAttemptBootstrapAndFixedContainerPolicy(t *testing.T) {
	f := &fakeEngine{output: summary()}
	m := manager(f)
	ctx, cancel := context.WithTimeout(context.Background(), time.Second)
	defer cancel()
	s, err := m.Start(ctx, testIntent(), testBoot())
	if err != nil {
		t.Fatal(err)
	}
	evidence, err := s.Wait(ctx)
	if err != nil || !evidence.ExitConfirmed || evidence.CleanupComplete {
		t.Fatalf("evidence=%+v err=%v", evidence, err)
	}
	f.mu.Lock()
	policy, input := f.create, f.input
	f.mu.Unlock()
	var boot Bootstrap
	if json.Unmarshal([]byte(input), &boot) != nil || boot.AttemptToken != testBoot().AttemptToken {
		t.Fatal("one-frame bootstrap missing")
	}
	if policy.Name != Name(testIntent()) || policy.Config.User != "10001:10001" || policy.Config.Tty || len(policy.Config.Env) != 5 || strings.Contains(strings.Join(policy.Config.Env, " "), testBoot().AttemptToken) {
		t.Fatal("identity/secret/container policy differs")
	}
	h := policy.HostConfig
	if h.NetworkMode != "bridge" || !h.ReadonlyRootfs || h.Resources.Memory != 512*1024*1024 || *h.Resources.PidsLimit != 64 || h.Resources.NanoCPUs != 1_000_000_000 || len(h.Binds) != 0 || len(h.Mounts) != 0 || h.RestartPolicy.Name != container.RestartPolicyDisabled || h.LogConfig.Type != "none" {
		t.Fatal("resource/mount/restart policy differs")
	}
	proof, err := m.StopAndRemove(ctx, testIntent())
	if err != nil || !proof.ExitConfirmed || !proof.CleanupComplete {
		t.Fatalf("cleanup=%+v err=%v", proof, err)
	}
}
func TestCancelledWaitNeedsExplicitVerifiedStop(t *testing.T) {
	f := &fakeEngine{block: true, stopErr: errors.New("stop unavailable")}
	m := manager(f)
	s, err := m.Start(context.Background(), testIntent(), testBoot())
	if err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Millisecond)
	defer cancel()
	e, err := s.Wait(ctx)
	if !errors.Is(err, context.DeadlineExceeded) || e.ExitConfirmed {
		t.Fatalf("wait=%+v err=%v", e, err)
	}
	e, err = m.StopAndRemove(context.Background(), testIntent())
	if err == nil || !e.CleanupComplete || !e.ExitConfirmed || f.kills != 1 {
		t.Fatalf("cleanup=%+v err=%v kills=%d", e, err, f.kills)
	}
}

func TestRestartReconciliationRejectsForeignIntentAndImage(t *testing.T) {
	for _, field := range []string{"deployment", "image", "epoch"} {
		f := &fakeEngine{output: summary()}
		m := manager(f)
		s, err := m.Start(context.Background(), testIntent(), testBoot())
		if err != nil {
			t.Fatal(err)
		}
		if _, err = s.Wait(context.Background()); err != nil {
			t.Fatal(err)
		}
		f.mu.Lock()
		if field == "image" {
			f.create.Config.Image = "other"
		} else {
			f.create.Config.Labels["io.finrun."+field] = "other"
		}
		f.mu.Unlock()
		if _, err = m.StopAndRemove(context.Background(), testIntent()); err == nil || f.removes != 0 {
			t.Fatalf("foreign %s was managed", field)
		}
	}
}
func TestUnknownCreateAndUnavailableDockerDoNotAssertExit(t *testing.T) {
	f := &fakeEngine{createErr: context.DeadlineExceeded}
	m := manager(f)
	s, err := m.Start(context.Background(), testIntent(), testBoot())
	if !errors.Is(err, context.DeadlineExceeded) || s == nil || !s.Evidence().CreationOutcomeUnknown || s.Evidence().ExitConfirmed {
		t.Fatal("unknown create was lost")
	}
	s.Close()
	f.inspectErr = errors.New("engine unavailable")
	e, err := m.Inspect(context.Background(), testIntent())
	if err == nil || e.ExitConfirmed || e.CleanupComplete {
		t.Fatal("unavailable Engine became confirmed absence")
	}
}
func TestRemovalFailureIsNotCleanupSuccess(t *testing.T) {
	f := &fakeEngine{output: summary(), removeErr: errors.New("remove unavailable")}
	m := manager(f)
	s, err := m.Start(context.Background(), testIntent(), testBoot())
	if err != nil {
		t.Fatal(err)
	}
	if _, err = s.Wait(context.Background()); err != nil {
		t.Fatal(err)
	}
	e, err := m.StopAndRemove(context.Background(), testIntent())
	if err == nil || e.CleanupComplete || !e.ExitConfirmed {
		t.Fatalf("evidence=%+v err=%v", e, err)
	}
}
func TestSummaryAndOversizedFrameBoundaries(t *testing.T) {
	if validateSummary([]byte(summary()), testIntent()) != nil {
		t.Fatal("valid summary rejected")
	}
	for _, raw := range []string{summary() + "{}", strings.Replace(summary(), `"run-one"`, `"another"`, 1), strings.Replace(summary(), `"protocol_version":1`, `"protocol_version":1,"protocol_version":1`, 1), strings.Replace(summary(), `"metrics_ref"`, `"unexpected"`, 1)} {
		if validateSummary([]byte(raw), testIntent()) == nil {
			t.Fatalf("invalid summary accepted %s", raw)
		}
	}
	var oversized [8]byte
	oversized[0] = 1
	binary.BigEndian.PutUint32(oversized[4:], MaxOutputBytes+1)
	if !errors.Is(collect(bytes.NewReader(oversized[:])).err, ErrOutputLimit) {
		t.Fatal("large frame not rejected before payload")
	}
	if collect(bytes.NewReader(frame(1, "hello")[:10])).err == nil {
		t.Fatal("truncated frame accepted")
	}
}
func TestInvalidConfigAndIdentityNeverCreatesContainer(t *testing.T) {
	for _, config := range []Config{{Image: "latest", DeploymentID: "dev"}, {Image: testImage, DeploymentID: "dev", NetworkMode: "host"}, {Image: testImage, DeploymentID: "../other"}} {
		if _, err := New(&fakeEngine{}, config); err == nil {
			t.Fatal("unsafe manager config accepted")
		}
	}
	f := &fakeEngine{}
	m := manager(f)
	boot := testBoot()
	boot.AttemptID = "different"
	if _, err := m.Start(context.Background(), testIntent(), boot); err == nil || f.create.Config != nil {
		t.Fatal("wrong bootstrap created a container")
	}
}

func TestManagerPingReportsEngineAvailability(t *testing.T) {
	f := &fakeEngine{}
	m, err := New(f, Config{Image: "sha256:" + strings.Repeat("a", 64), DeploymentID: "ping-test", NetworkMode: "bridge"})
	if err != nil {
		t.Fatal(err)
	}
	if err = m.Ping(context.Background()); err != nil {
		t.Fatal("healthy engine ping failed", err)
	}
	f.pingErr = errors.New("engine down")
	if err = m.Ping(context.Background()); err == nil {
		t.Fatal("engine failure not reported")
	}
}
