package sandbox

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/moby/moby/client"
)

type dockerProbeAssertion struct {
	Asserted bool   `json:"asserted"`
	Passed   *bool  `json:"passed"`
	Kind     string `json:"kind"`
	Detail   string `json:"detail"`
}

type dockerProbeObservations struct {
	UID                     *int64  `json:"uid"`
	MemoryBytes             *int64  `json:"memory_bytes"`
	PidsMax                 *int64  `json:"pids_max"`
	CPUQuotaUS              *int64  `json:"cpu_quota_us"`
	CPUPeriodUS             *int64  `json:"cpu_period_us"`
	TmpCapacityBytes        *int64  `json:"tmp_capacity_bytes"`
	ShmCapacityBytes        *int64  `json:"shm_capacity_bytes"`
	TotalTmpfsCapacityBytes *int64  `json:"total_tmpfs_capacity_bytes"`
	TmpWrittenBytes         *int64  `json:"tmp_written_bytes"`
	ShmWrittenBytes         *int64  `json:"shm_written_bytes"`
	TmpWriteErrno           *int64  `json:"tmp_write_errno"`
	ShmWriteErrno           *int64  `json:"shm_write_errno"`
	CPUWorkloadWorkers      *int64  `json:"cpu_workload_workers"`
	CPUWorkloadWallUS       *int64  `json:"cpu_workload_wall_us"`
	CPUUsageDeltaUS         *int64  `json:"cpu_usage_delta_us"`
	CPUNrThrottledDelta     *int64  `json:"cpu_nr_throttled_delta"`
	CPUThrottledDeltaUS     *int64  `json:"cpu_throttled_delta_us"`
	CPUChildrenSpawned      *int64  `json:"cpu_children_spawned"`
	CPUChildrenReaped       *int64  `json:"cpu_children_reaped"`
	CPUChildrenRemaining    *int64  `json:"cpu_children_remaining"`
	PidsForkErrno           *int64  `json:"pids_fork_errno"`
	PidsMaxEventsDelta      *int64  `json:"pids_max_events_delta"`
	PidsChildrenSpawned     *int64  `json:"pids_children_spawned"`
	PidsChildrenReaped      *int64  `json:"pids_children_reaped"`
	PidsRemainingChildren   *int64  `json:"pids_remaining_children"`
	CapEff                  *string `json:"cap_eff"`
	CapPrm                  *string `json:"cap_prm"`
	CapBnd                  *string `json:"cap_bnd"`
	NoNewPrivs              *int64  `json:"no_new_privs"`
	Seccomp                 *int64  `json:"seccomp"`
}

type dockerProbePayload struct {
	Case                    string                          `json:"case"`
	Observed                dockerProbeObservations         `json:"observed"`
	Assertions              map[string]dockerProbeAssertion `json:"assertions"`
	AllAssertedPassed       bool                            `json:"all_asserted_passed"`
	LoadPreconditionsPassed bool                            `json:"load_preconditions_passed"`
}

type dockerCaseRecord struct {
	Case           string              `json:"case"`
	Result         string              `json:"result"`
	Expected       map[string]any      `json:"expected"`
	Actual         Result              `json:"actual"`
	Probe          *dockerProbePayload `json:"probe,omitempty"`
	DurationMS     int64               `json:"duration_ms"`
	Error          string              `json:"error,omitempty"`
	FailureReasons []string            `json:"failure_reasons,omitempty"`
}

// TestDockerResourceProbes is opt-in. It never pulls images or changes the
// production registry. Root's validation runner builds the controlled probe
// image first and supplies its immutable ID plus a checked local endpoint.
func TestDockerResourceProbes(t *testing.T) {
	image, host := os.Getenv("FINRUN_DOCKER_TEST_IMAGE"), os.Getenv("FINRUN_DOCKER_HOST")
	if image == "" || host == "" {
		t.Skip("set both FINRUN_DOCKER_TEST_IMAGE and FINRUN_DOCKER_HOST to enable actual Docker probes")
	}
	if !imagePattern.MatchString(image) {
		t.Fatal("FINRUN_DOCKER_TEST_IMAGE must be an immutable sha256 image ID or repository digest")
	}
	if host != "unix:///var/run/docker.sock" && !strings.HasPrefix(host, "npipe:////./pipe/") {
		t.Fatal("Docker probes only accept an explicitly selected local endpoint")
	}
	engine, err := client.New(client.WithHost(host))
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		if err := engine.Close(); err != nil {
			t.Errorf("close Docker client: %v", err)
		}
	})
	pingCtx, stopPing := context.WithTimeout(context.Background(), 5*time.Second)
	ping, err := engine.Ping(pingCtx, client.PingOptions{NegotiateAPIVersion: true})
	stopPing()
	if err != nil {
		t.Fatalf("Docker Engine preflight: %v", err)
	}
	if ping.OSType != "linux" {
		t.Fatal("Docker probes require a ready Linux Engine")
	}
	input, err := os.ReadFile("../../contracts/fixtures/tool_metrics_sample.json")
	if err != nil {
		t.Fatal(err)
	}
	manager, err := New(engine, image)
	if err != nil {
		t.Fatal(err)
	}
	runCase := func(t *testing.T, mode string, deadline time.Duration, expected map[string]any, evaluate func(*dockerCaseRecord, error)) bool {
		t.Helper()
		// Test-local replacement: mode and entrypoint are repository-controlled,
		// with no API accepting arbitrary commands from users or models.
		manager.tools["financial_metrics"] = toolSpec{image: image, entrypoint: []string{"python", "-m", "finrun_probe", mode}}
		start := time.Now()
		actual, runErr := manager.Run(context.Background(), "financial_metrics", input, deadline)
		record := dockerCaseRecord{Case: mode, Result: "pass", Expected: expected, Actual: actual, DurationMS: time.Since(start).Milliseconds()}
		if runErr != nil {
			record.Error = runErr.Error()
		}
		if !actual.ExitConfirmed {
			record.FailureReasons = append(record.FailureReasons, "actual container exit was not confirmed")
		}
		if !actual.CleanupComplete {
			record.FailureReasons = append(record.FailureReasons, "container removal was not confirmed")
		}
		if len(actual.CleanupErrors) != 0 {
			record.FailureReasons = append(record.FailureReasons, "cleanup reported errors: "+strings.Join(actual.CleanupErrors, "; "))
		}
		if actual.CgroupNamespace != "private" {
			record.FailureReasons = append(record.FailureReasons, "private per-container cgroup namespace was not confirmed by Docker inspect")
		}
		evaluate(&record, runErr)
		if len(record.FailureReasons) != 0 {
			record.Result = "fail"
		}
		encoded, err := json.Marshal(record)
		if err != nil {
			t.Fatalf("encode Docker case evidence: %v", err)
		}
		t.Log("FINRUN_DOCKER_CASE " + string(encoded))
		if record.Result != "pass" {
			t.Errorf("%s: %s", mode, strings.Join(record.FailureReasons, "; "))
		}
		return actual.ExitConfirmed && actual.CleanupComplete && len(actual.CleanupErrors) == 0
	}
	// Policy is a safety gate: if the actual process fails any prerequisite,
	// no output flooding, memory allocation, or file-fill case is attempted.
	policyPassed := t.Run("policy", func(t *testing.T) {
		runCase(t, "policy", 8*time.Second, map[string]any{"uid": "non-root", "rootfs": "write denied", "network": "blocked", "credentials_and_socket": "absent", "cpu": "cgroup quota <= 1 core (configuration observation)", "memory": "cgroup limit <= 512 MiB", "pids": "cgroup limit <= 64 (configuration observation)", "tmp_and_shm": "combined capacity <= 64 MiB"}, func(record *dockerCaseRecord, err error) {
			if err != nil {
				record.FailureReasons = append(record.FailureReasons, "policy probe execution must succeed")
				return
			}
			payload, parseErr := decodeProbe(record.Actual.Stdout, "policy")
			if parseErr != nil {
				record.FailureReasons = append(record.FailureReasons, parseErr.Error())
				return
			}
			record.Probe = &payload
			record.FailureReasons = append(record.FailureReasons, policyProbeFailures(payload)...)
		})
	})
	if !policyPassed {
		t.Fatal("policy safety gate failed; resource load probes were not executed")
	}
	testCases := []struct {
		mode     string
		deadline time.Duration
		expected map[string]any
		evaluate func(*dockerCaseRecord, error)
	}{
		{"timeout", 2 * time.Second, map[string]any{"error": "context deadline exceeded", "exit_confirmed": true, "cleanup_complete": true}, func(record *dockerCaseRecord, err error) {
			if !errors.Is(err, context.DeadlineExceeded) {
				record.FailureReasons = append(record.FailureReasons, "expected context deadline exceeded")
			}
			var stage *StageError
			if !errors.As(err, &stage) || stage.Stage != "execution_deadline" {
				record.FailureReasons = append(record.FailureReasons, "timeout must occur during execution, not container setup or cleanup")
			}
			startedAt, parseErr := time.Parse(time.RFC3339Nano, record.Actual.StartedAt)
			if parseErr != nil || startedAt.IsZero() {
				record.FailureReasons = append(record.FailureReasons, "timeout requires a valid Docker StartedAt timestamp")
			}
			if !hasProbeLoadMarker(record.Actual.Stderr, "timeout") {
				record.FailureReasons = append(record.FailureReasons, "timeout workload did not confirm load_started in stderr")
			}
			if record.Actual.OOMKilled {
				record.FailureReasons = append(record.FailureReasons, "timeout case unexpectedly OOM killed")
			}
		}},
		{"output_limit", 8 * time.Second, map[string]any{"workload_stdout_ceiling_bytes": 2 * MaxJSONBytes, "error": "combined output limit exceeded", "cleanup_complete": true}, func(record *dockerCaseRecord, err error) {
			if !errors.Is(err, ErrOutputLimit) {
				record.FailureReasons = append(record.FailureReasons, "expected ErrOutputLimit before accepting output")
			}
		}},
		{"memory_limit", 8 * time.Second, map[string]any{"workload_touch_target_bytes": 640 * 1024 * 1024, "oom_killed": true, "cleanup_complete": true}, func(record *dockerCaseRecord, err error) {
			if err == nil || !record.Actual.OOMKilled {
				record.FailureReasons = append(record.FailureReasons, "memory probe must fail with Docker OOMKilled evidence")
			}
			if record.Actual.ExitCode == nil || *record.Actual.ExitCode == 0 {
				record.FailureReasons = append(record.FailureReasons, "OOM probe must have a confirmed nonzero exit code")
			}
		}},
		{"tmp_limit", 8 * time.Second, map[string]any{"tmp_and_shm_capacity_max_bytes": 64 * 1024 * 1024, "tmp_write_errno": 28, "shm_write_errno": 28, "error": "ENOSPC observed inside each controlled tmpfs", "cleanup_complete": true}, func(record *dockerCaseRecord, err error) {
			if err != nil {
				record.FailureReasons = append(record.FailureReasons, "tmp limit probe must return a valid observed result")
				return
			}
			payload, parseErr := decodeProbe(record.Actual.Stdout, "tmp_limit")
			if parseErr != nil {
				record.FailureReasons = append(record.FailureReasons, parseErr.Error())
				return
			}
			record.Probe = &payload
			record.FailureReasons = append(record.FailureReasons, policyProbeFailures(payload)...)
			for _, name := range []string{"tmp_enospc", "shm_enospc"} {
				if reason := requiredAssertion(payload, name, "runtime_test"); reason != "" {
					record.FailureReasons = append(record.FailureReasons, reason)
				}
			}
			if !equalsInt(payload.Observed.TmpWriteErrno, 28) || !equalsInt(payload.Observed.ShmWriteErrno, 28) {
				record.FailureReasons = append(record.FailureReasons, "both tmpfs writes must actually terminate with ENOSPC (errno 28)")
			}
			if !positive(payload.Observed.TmpWrittenBytes) || !positive(payload.Observed.ShmWrittenBytes) {
				record.FailureReasons = append(record.FailureReasons, "tmpfs probe did not report positive actual written bytes")
			}
		}},
		{"cpu_limit", 10 * time.Second, map[string]any{"workload_worker_target": 4, "workload_duration_target_seconds": 4, "nr_throttled_delta": "positive", "observed_wall_range_seconds": []int{3, 6}, "usage_per_wall_to_quota_range": []float64{0.5, 1.2}, "children": "all spawned children reaped; none remaining", "cleanup_complete": true}, func(record *dockerCaseRecord, err error) {
			if err != nil {
				record.FailureReasons = append(record.FailureReasons, "CPU workload must return a valid observed result")
				return
			}
			payload, parseErr := decodeProbe(record.Actual.Stdout, "cpu_limit")
			if parseErr != nil {
				record.FailureReasons = append(record.FailureReasons, parseErr.Error())
				return
			}
			record.Probe = &payload
			record.FailureReasons = append(record.FailureReasons, policyProbeFailures(payload)...)
			for _, name := range []string{"cpu_workers_reaped", "cpu_throttling_observed", "cpu_budget_observed", "cpu_limit_enforcement"} {
				if reason := requiredAssertion(payload, name, "runtime_test"); reason != "" {
					record.FailureReasons = append(record.FailureReasons, reason)
				}
			}
			if !hasProbeLoadMarker(record.Actual.Stderr, "cpu_limit") {
				record.FailureReasons = append(record.FailureReasons, "CPU workload did not confirm load_started in stderr")
			}
			record.FailureReasons = append(record.FailureReasons, cpuLoadFailures(payload.Observed)...)
		}},
		{"pids_limit", 8 * time.Second, map[string]any{"workload_child_ceiling": 80, "fork_errno": 11, "pids_events_max_delta": "positive", "children": "all spawned children reaped; none remaining", "cleanup_complete": true}, func(record *dockerCaseRecord, err error) {
			if err != nil {
				record.FailureReasons = append(record.FailureReasons, "PID workload must return a valid observed result")
				return
			}
			payload, parseErr := decodeProbe(record.Actual.Stdout, "pids_limit")
			if parseErr != nil {
				record.FailureReasons = append(record.FailureReasons, parseErr.Error())
				return
			}
			record.Probe = &payload
			record.FailureReasons = append(record.FailureReasons, policyProbeFailures(payload)...)
			for _, name := range []string{"pids_limit_observed", "pids_children_reaped", "pids_limit_enforcement"} {
				if reason := requiredAssertion(payload, name, "runtime_test"); reason != "" {
					record.FailureReasons = append(record.FailureReasons, reason)
				}
			}
			if !hasProbeLoadMarker(record.Actual.Stderr, "pids_limit") {
				record.FailureReasons = append(record.FailureReasons, "PID workload did not confirm load_started in stderr")
			}
			record.FailureReasons = append(record.FailureReasons, pidsLoadFailures(payload.Observed)...)
		}},
	}
	for _, tc := range testCases {
		safeToContinue := false
		t.Run(tc.mode, func(t *testing.T) { safeToContinue = runCase(t, tc.mode, tc.deadline, tc.expected, tc.evaluate) })
		if !safeToContinue {
			t.Fatal("resource cleanup was not confirmed; remaining load probes were not executed")
		}
	}
}

func cpuLoadFailures(observed dockerProbeObservations) []string {
	var failures []string
	if !equalsInt(observed.CPUWorkloadWorkers, 4) || !equalsInt(observed.CPUChildrenSpawned, 4) || !equalsInt(observed.CPUChildrenReaped, 4) || !equalsInt(observed.CPUChildrenRemaining, 0) {
		failures = append(failures, "CPU probe must start and reap exactly four workers with no remaining children")
	}
	if !positive(observed.CPUNrThrottledDelta) {
		failures = append(failures, "CPU workload must increase the actual cgroup nr_throttled counter")
	}
	if !positive(observed.CPUWorkloadWallUS) || *observed.CPUWorkloadWallUS < 3_000_000 || *observed.CPUWorkloadWallUS > 6_000_000 {
		failures = append(failures, "CPU workload wall time must be observed within the 3–6 second range")
	}
	if !positive(observed.CPUUsageDeltaUS) || !positive(observed.CPUWorkloadWallUS) || !positive(observed.CPUQuotaUS) || !positive(observed.CPUPeriodUS) {
		failures = append(failures, "CPU usage, wall time, and configured quota observations are required")
	} else {
		usagePerWall := float64(*observed.CPUUsageDeltaUS) / float64(*observed.CPUWorkloadWallUS)
		quota := float64(*observed.CPUQuotaUS) / float64(*observed.CPUPeriodUS)
		if usagePerWall < quota*0.5 || usagePerWall > quota*1.2 {
			failures = append(failures, fmt.Sprintf("actual CPU usage/wall %.3f outside the declared 0.5–1.2 quota range (quota %.3f)", usagePerWall, quota))
		}
	}
	return failures
}

func pidsLoadFailures(observed dockerProbeObservations) []string {
	var failures []string
	if !equalsInt(observed.PidsForkErrno, 11) || !positive(observed.PidsMaxEventsDelta) {
		failures = append(failures, "PID workload must observe actual fork EAGAIN (errno 11) and a positive pids.events:max delta")
	}
	if !positive(observed.PidsChildrenSpawned) || *observed.PidsChildrenSpawned > 80 {
		failures = append(failures, "PID workload must report actual children within the fixed 80-child ceiling")
	}
	if observed.PidsChildrenSpawned == nil || observed.PidsChildrenReaped == nil || *observed.PidsChildrenReaped != *observed.PidsChildrenSpawned || !equalsInt(observed.PidsRemainingChildren, 0) {
		failures = append(failures, "PID workload did not confirm that every spawned child was reaped")
	}
	return failures
}

func hasProbeLoadMarker(stderr, mode string) bool {
	for _, line := range strings.Split(stderr, "\n") {
		var event struct {
			Event string `json:"probe_event"`
			Mode  string `json:"mode"`
		}
		if json.Unmarshal([]byte(line), &event) == nil && event.Event == "load_started" && event.Mode == mode {
			return true
		}
	}
	return false
}

func decodeProbe(raw json.RawMessage, mode string) (dockerProbePayload, error) {
	var envelope struct {
		Result dockerProbePayload `json:"result"`
	}
	if err := json.Unmarshal(raw, &envelope); err != nil {
		return dockerProbePayload{}, fmt.Errorf("decode probe result: %w", err)
	}
	if envelope.Result.Case != mode {
		return dockerProbePayload{}, errors.New("probe result case does not match requested mode")
	}
	return envelope.Result, nil
}

func requiredAssertion(payload dockerProbePayload, name, kind string) string {
	assertion, present := payload.Assertions[name]
	if !present || !assertion.Asserted || assertion.Passed == nil || !*assertion.Passed {
		return "required probe assertion failed or was not made: " + name
	}
	if kind != "" && assertion.Kind != kind {
		return "probe assertion has an unexpected evidence kind: " + name
	}
	return ""
}

func positive(value *int64) bool                  { return value != nil && *value > 0 }
func equalsInt(value *int64, expected int64) bool { return value != nil && *value == expected }

func policyProbeFailures(payload dockerProbePayload) []string {
	var failures []string
	for _, name := range []string{"uid_non_root", "root_read_only", "network_blocked", "tmpfs_budget_64m", "no_sensitive_environment", "no_docker_socket", "cpu_configuration", "memory_configuration", "pids_configuration", "cap_drop_all", "no_new_privileges", "seccomp_filter"} {
		if reason := requiredAssertion(payload, name, ""); reason != "" {
			failures = append(failures, reason)
		}
	}
	for name, assertion := range payload.Assertions {
		if assertion.Asserted && (assertion.Passed == nil || !*assertion.Passed) {
			failures = append(failures, "asserted probe check did not pass: "+name)
		}
	}
	if !payload.AllAssertedPassed || !payload.LoadPreconditionsPassed {
		failures = append(failures, "probe did not attest all required load preconditions")
	}
	observed := payload.Observed
	if !positive(observed.UID) {
		failures = append(failures, "observed UID is root or missing")
	}
	if !zeroHex(observed.CapEff) || !zeroHex(observed.CapPrm) || !zeroHex(observed.CapBnd) {
		failures = append(failures, "actual process CapEff, CapPrm, and CapBnd must all be zero")
	}
	if !equalsInt(observed.NoNewPrivs, 1) || !equalsInt(observed.Seccomp, 2) {
		failures = append(failures, "actual process must report NoNewPrivs=1 and Seccomp=2")
	}
	if !positive(observed.MemoryBytes) || *observed.MemoryBytes > 512*1024*1024 {
		failures = append(failures, "observed memory cgroup limit is missing, unlimited, or exceeds 512 MiB")
	}
	if !positive(observed.PidsMax) || *observed.PidsMax > 64 {
		failures = append(failures, "observed pids cgroup limit is missing, unlimited, or exceeds 64")
	}
	if !positive(observed.CPUQuotaUS) || !positive(observed.CPUPeriodUS) || *observed.CPUQuotaUS > *observed.CPUPeriodUS {
		failures = append(failures, "observed CPU cgroup quota is missing, unlimited, or exceeds one core")
	}
	if !positive(observed.TmpCapacityBytes) || !positive(observed.ShmCapacityBytes) || !positive(observed.TotalTmpfsCapacityBytes) {
		failures = append(failures, "actual tmpfs capacities are missing")
	} else if *observed.TotalTmpfsCapacityBytes != *observed.TmpCapacityBytes+*observed.ShmCapacityBytes || *observed.TotalTmpfsCapacityBytes > 64*1024*1024 {
		failures = append(failures, "actual tmp and shm capacities do not agree with the combined 64 MiB budget")
	}
	return failures
}

func zeroHex(value *string) bool {
	if value == nil {
		return false
	}
	number, err := strconv.ParseUint(*value, 16, 64)
	return err == nil && number == 0
}

func TestDockerLoadEvidenceRejectsMissingThrottlingAndUnreapedChildren(t *testing.T) {
	number := func(value int64) *int64 { return &value }
	cpu := dockerProbeObservations{CPUWorkloadWorkers: number(4), CPUChildrenSpawned: number(4), CPUChildrenReaped: number(4), CPUChildrenRemaining: number(0), CPUNrThrottledDelta: number(32), CPUWorkloadWallUS: number(4_000_000), CPUUsageDeltaUS: number(3_900_000), CPUQuotaUS: number(100_000), CPUPeriodUS: number(100_000)}
	if failures := cpuLoadFailures(cpu); len(failures) != 0 {
		t.Fatalf("valid CPU evidence rejected: %v", failures)
	}
	cpu.CPUNrThrottledDelta = number(0)
	if len(cpuLoadFailures(cpu)) == 0 {
		t.Fatal("CPU usage alone was accepted without actual throttling evidence")
	}
	cpu.CPUNrThrottledDelta = number(32)
	cpu.CPUChildrenReaped = number(3)
	if len(cpuLoadFailures(cpu)) == 0 {
		t.Fatal("CPU evidence accepted with an unreaped worker")
	}
	pids := dockerProbeObservations{PidsForkErrno: number(11), PidsMaxEventsDelta: number(1), PidsChildrenSpawned: number(63), PidsChildrenReaped: number(63), PidsRemainingChildren: number(0)}
	if failures := pidsLoadFailures(pids); len(failures) != 0 {
		t.Fatalf("valid PID evidence rejected: %v", failures)
	}
	pids.PidsMaxEventsDelta = number(0)
	if len(pidsLoadFailures(pids)) == 0 {
		t.Fatal("fork EAGAIN alone was accepted without cgroup max event evidence")
	}
	pids.PidsMaxEventsDelta = number(1)
	pids.PidsRemainingChildren = number(1)
	if len(pidsLoadFailures(pids)) == 0 {
		t.Fatal("PID evidence accepted with a remaining child")
	}
}
