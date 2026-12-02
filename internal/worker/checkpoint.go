package worker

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
	"time"

	"github.com/containerd/errdefs"
	"github.com/moby/moby/api/types/container"
	"github.com/moby/moby/client"
)

var (
	ErrCheckpointInspect       = errors.New("CHECKPOINT_INSPECT_FAILED")
	ErrCheckpointCreateUnknown = errors.New("CHECKPOINT_CREATE_OUTCOME_UNKNOWN")
	ErrCheckpointCleanup       = errors.New("CHECKPOINT_CLEANUP_UNCONFIRMED")
	ErrCheckpointReply         = errors.New("CHECKPOINT_REPLY_INVALID")
	ErrRunNotQuiescent         = errors.New("RUN_RESOURCES_REMAIN")
	ErrRunResourceUnknown      = errors.New("RUN_RESOURCE_STATE_UNKNOWN")
)

// CheckRunQuiescent reads actual Engine resources, including stopped containers.
// No corresponding ledger entry or matching image is required to block resume.
func (m *Manager) CheckRunQuiescent(ctx context.Context, runID string) error {
	if !identifier.MatchString(runID) {
		return ErrRunResourceUnknown
	}
	lister, ok := m.engine.(interface {
		ContainerList(context.Context, client.ContainerListOptions) (client.ContainerListResult, error)
	})
	if !ok {
		return ErrRunResourceUnknown
	}
	ctx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	filters := make(client.Filters).Add("label", "io.finrun.project=finrun", "io.finrun.deployment="+m.config.DeploymentID, "io.finrun.run_id="+runID)
	result, err := lister.ContainerList(ctx, client.ContainerListOptions{All: true, Filters: filters})
	if err != nil {
		return ErrRunResourceUnknown
	}
	for _, item := range result.Items {
		labels := item.Labels
		if labels["io.finrun.project"] == "finrun" && labels["io.finrun.deployment"] == m.config.DeploymentID && labels["io.finrun.run_id"] == runID && (labels["io.finrun.component"] == "worker" || labels["io.finrun.component"] == "tool") {
			return ErrRunNotQuiescent
		}
	}
	return nil
}

// InspectCheckpoint runs only the pinned image's read-only framework accessor.
// It never receives a model key, mounts, Docker socket, or application database
// authority. Overall wall time, including independent cleanup, is at most 30s.
func (m *Manager) InspectCheckpoint(ctx context.Context, dsn, runID string) (reply map[string]any, resultErr error) {
	return m.inspectCheckpoint(ctx, dsn, runID, "finrun_agent")
}
func (m *Manager) InspectHistoryCheckpoint(ctx context.Context, dsn, runID string) (map[string]any, error) {
	return m.inspectCheckpoint(ctx, dsn, runID, "finrun_agent.history")
}
func (m *Manager) InspectResearchCheckpoint(ctx context.Context, dsn, runID string) (map[string]any, error) {
	return m.inspectCheckpoint(ctx, dsn, runID, "finrun_agent.research")
}
func (m *Manager) InspectResearch23Checkpoint(ctx context.Context, dsn, runID string) (map[string]any, error) {
	return m.inspectCheckpoint(ctx, dsn, runID, "finrun_agent.research_v23")
}

func (m *Manager) InspectResearch24Checkpoint(ctx context.Context, dsn, runID string) (map[string]any, error) {
	return m.inspectCheckpoint(ctx, dsn, runID, "finrun_agent.research_v24")
}

func (m *Manager) InspectResearch25Checkpoint(ctx context.Context, dsn, runID string) (map[string]any, error) {
	return m.inspectCheckpoint(ctx, dsn, runID, "finrun_agent.research_v25")
}

func (m *Manager) InspectResearch28Checkpoint(ctx context.Context, dsn, runID string) (map[string]any, error) {
	return m.inspectCheckpoint(ctx, dsn, runID, "finrun_agent.research_v28")
}

func (m *Manager) InspectInvestigationCheckpoint(ctx context.Context, dsn, runID string) (map[string]any, error) {
	return m.inspectCheckpoint(ctx, dsn, runID, "finrun_agent.investigation_v1")
}

func (m *Manager) InspectResearch27Checkpoint(ctx context.Context, dsn, runID string) (map[string]any, error) {
	return m.inspectCheckpoint(ctx, dsn, runID, "finrun_agent.research_v27")
}

func (m *Manager) InspectResearch26Checkpoint(ctx context.Context, dsn, runID string) (map[string]any, error) {
	return m.inspectCheckpoint(ctx, dsn, runID, "finrun_agent.research_v26")
}

func (m *Manager) InspectResearch22Checkpoint(ctx context.Context, dsn, runID string) (map[string]any, error) {
	return m.inspectCheckpoint(ctx, dsn, runID, "finrun_agent.research_v22")
}

func (m *Manager) InspectResearch21Checkpoint(ctx context.Context, dsn, runID string) (map[string]any, error) {
	return m.inspectCheckpoint(ctx, dsn, runID, "finrun_agent.research_v21")
}
func (m *Manager) inspectCheckpoint(ctx context.Context, dsn, runID, module string) (reply map[string]any, resultErr error) {
	if !identifier.MatchString(runID) || dsn == "" || len(dsn) > 4096 {
		return nil, ErrCheckpointInspect
	}
	random := make([]byte, 12)
	if _, err := rand.Read(random); err != nil {
		return nil, ErrCheckpointInspect
	}
	inspection := hex.EncodeToString(random)
	name := "finrun-checkpoint-inspect-" + inspection
	labels := map[string]string{"io.finrun.project": "finrun", "io.finrun.deployment": m.config.DeploymentID, "io.finrun.component": "checkpoint-inspect", "io.finrun.inspection_id": inspection}
	options := m.policy(Intent{RunID: runID, AttemptID: inspection, Epoch: 1})
	options.Name = name
	options.Config.Entrypoint = []string{"python", "-m", module, "checkpoint.inspect"}
	options.Config.Labels = labels
	start := time.Now()
	work, cancel := context.WithTimeout(ctx, 24*time.Second)
	defer cancel()
	attempted, createUnknown := false, false
	defer func() {
		if !attempted {
			return
		}
		cleanup, stop := context.WithDeadline(context.Background(), start.Add(30*time.Second))
		defer stop()
		found, err := m.cleanupInspection(cleanup, name, labels)
		if err != nil {
			reply, resultErr = nil, ErrCheckpointCleanup
			return
		}
		if createUnknown && !found {
			reply, resultErr = nil, ErrCheckpointCreateUnknown
		}
	}()
	attempted = true
	created, err := m.engine.ContainerCreate(work, options)
	if err != nil || created.ID == "" {
		createUnknown = created.ID == ""
		if createUnknown {
			return nil, ErrCheckpointCreateUnknown
		}
		return nil, ErrCheckpointInspect
	}
	if len(created.Warnings) != 0 {
		return nil, ErrCheckpointInspect
	}
	attached, err := m.engine.ContainerAttach(work, created.ID, client.ContainerAttachOptions{Stream: true, Stdin: true, Stdout: true, Stderr: true})
	if err != nil {
		return nil, ErrCheckpointInspect
	}
	defer attached.Close()
	outputs := make(chan streamOutput, 1)
	go func() { outputs <- collect(attached.Reader) }()
	waitCtx, cancelWait := context.WithCancel(work)
	wait := m.engine.ContainerWait(waitCtx, created.ID, client.ContainerWaitOptions{Condition: container.WaitConditionNextExit})
	waitHandled := false
	defer func() {
		cancelWait()
		if !waitHandled {
			// The SDK's result channel is unbuffered. Drain its one terminal
			// outcome after an early attach/write/output failure as well.
			go func() {
				select {
				case <-wait.Result:
				case <-wait.Error:
				}
			}()
		}
	}()
	if _, err = m.engine.ContainerStart(work, created.ID, client.ContainerStartOptions{}); err != nil {
		return nil, ErrCheckpointInspect
	}
	bootstrap, err := json.Marshal(map[string]string{"checkpoint_dsn": dsn, "run_id": runID})
	if err != nil {
		return nil, ErrCheckpointInspect
	}
	bootstrap = append(bootstrap, '\n')
	written := make(chan error, 1)
	go func() { _, err := io.Copy(attached.Conn, bytes.NewReader(bootstrap)); written <- err }()
	select {
	case <-work.Done():
		return nil, ErrCheckpointInspect
	case err = <-written:
		if err != nil {
			return nil, ErrCheckpointInspect
		}
	}
	var output streamOutput
	var exit container.WaitResponse
	gotOutput, gotExit := false, false
	for !gotOutput || !gotExit {
		select {
		case <-work.Done():
			return nil, ErrCheckpointInspect
		case err = <-wait.Error:
			waitHandled = true
			return nil, ErrCheckpointInspect
		case exit = <-wait.Result:
			waitHandled = true
			gotExit = true
			wait.Result = nil
			if exit.Error != nil && exit.Error.Message != "" {
				return nil, ErrCheckpointInspect
			}
		case output = <-outputs:
			gotOutput = true
			outputs = nil
			if output.err != nil {
				return nil, ErrCheckpointInspect
			}
		}
	}
	info, err := m.inspectionInfo(work, name, labels)
	if err != nil || info.Container.State == nil || active(info.Container.State) || info.Container.State.Status != container.StateExited || info.Container.State.ExitCode != 0 || info.Container.State.OOMKilled || exit.StatusCode != 0 {
		return nil, ErrCheckpointInspect
	}
	if bytes.Contains(output.stdout, []byte(dsn)) || bytes.Contains(output.stderr, []byte(dsn)) {
		return nil, ErrCheckpointReply
	}
	reply, err = validateCheckpointReplyStructured(output.stdout, runID, module == "finrun_agent.history", module == "finrun_agent.research" || module == "finrun_agent.research_v21" || module == "finrun_agent.research_v22" || module == "finrun_agent.research_v23" || module == "finrun_agent.research_v24" || module == "finrun_agent.research_v25" || module == "finrun_agent.research_v26" || module == "finrun_agent.research_v27" || module == "finrun_agent.research_v28" || module == "finrun_agent.investigation_v1", module == "finrun_agent.research_v21", module == "finrun_agent.research_v22", module == "finrun_agent.research_v23", module == "finrun_agent.research_v24", module == "finrun_agent.research_v25", module == "finrun_agent.research_v26", module == "finrun_agent.research_v27", module == "finrun_agent.research_v28", module == "finrun_agent.investigation_v1")
	if err != nil {
		return nil, ErrCheckpointReply
	}
	return reply, nil
}

func (m *Manager) inspectionInfo(ctx context.Context, name string, labels map[string]string) (client.ContainerInspectResult, error) {
	info, err := m.engine.ContainerInspect(ctx, name, client.ContainerInspectOptions{})
	if err != nil {
		return info, err
	}
	if info.Container.Config == nil || info.Container.Config.Image != m.config.Image || info.Container.State == nil {
		return info, ErrCheckpointInspect
	}
	for key, value := range labels {
		if info.Container.Config.Labels[key] != value {
			return info, ErrCheckpointInspect
		}
	}
	return info, nil
}

func (m *Manager) cleanupInspection(ctx context.Context, name string, labels map[string]string) (bool, error) {
	info, err := m.inspectionInfo(ctx, name, labels)
	if errors.Is(err, errdefs.ErrNotFound) {
		return false, nil
	}
	if err != nil {
		return false, err
	}
	if active(info.Container.State) {
		seconds := 1
		stopCtx, stop := context.WithTimeout(ctx, 2*time.Second)
		_, _ = m.engine.ContainerStop(stopCtx, info.Container.ID, client.ContainerStopOptions{Timeout: &seconds})
		stop()
		info, err = m.inspectionInfo(ctx, name, labels)
		if err != nil {
			return true, err
		}
		if active(info.Container.State) {
			killCtx, stopKill := context.WithTimeout(ctx, 2*time.Second)
			_, _ = m.engine.ContainerKill(killCtx, info.Container.ID, client.ContainerKillOptions{Signal: "SIGKILL"})
			stopKill()
		}
	}
	for {
		info, err = m.inspectionInfo(ctx, name, labels)
		if err != nil {
			return true, err
		}
		if !active(info.Container.State) {
			break
		}
		select {
		case <-ctx.Done():
			return true, ctx.Err()
		case <-time.After(40 * time.Millisecond):
		}
	}
	_, err = m.engine.ContainerRemove(ctx, info.Container.ID, client.ContainerRemoveOptions{RemoveVolumes: true, Force: false})
	if err != nil && !errors.Is(err, errdefs.ErrNotFound) {
		return true, err
	}
	_, err = m.engine.ContainerInspect(ctx, name, client.ContainerInspectOptions{})
	if !errors.Is(err, errdefs.ErrNotFound) {
		return true, ErrCheckpointCleanup
	}
	return true, nil
}

func validateCheckpointReply(raw []byte, runID string) (map[string]any, error) {
	return validateCheckpointReplyKind(raw, runID, false)
}
func validateCheckpointReplyKind(raw []byte, runID string, history bool) (map[string]any, error) {
	return validateCheckpointReplyMode(raw, runID, history, false)
}
func validateCheckpointReplyMode(raw []byte, runID string, history, research bool) (map[string]any, error) {
	return validateCheckpointReplyVersion(raw, runID, history, research, false)
}
func validateCheckpointReplyVersion(raw []byte, runID string, history, research, research21 bool) (map[string]any, error) {
	return validateCheckpointReplyCapacity(raw, runID, history, research, research21, false)
}

func validateCheckpointReplyCapacity(raw []byte, runID string, history, research, research21, research22 bool) (map[string]any, error) {
	return validateCheckpointReplyStructured(raw, runID, history, research, research21, research22, false)
}

func validateCheckpointReplyStructured(raw []byte, runID string, history, research, research21, research22, research23 bool, v24 ...bool) (map[string]any, error) {
	research24 := len(v24) >= 1 && v24[0]
	research25 := len(v24) >= 2 && v24[1]
	research26 := len(v24) >= 3 && v24[2]
	research27 := len(v24) >= 4 && v24[3]
	research28 := len(v24) >= 5 && v24[4]
	investigation := len(v24) >= 6 && v24[5]
	workflowPattern, promptPattern := `^finrun-agent-[0-9]+\.[0-9]+\.[0-9]+$`, `^financial-claims-[0-9]+\.[0-9]+\.[0-9]+$`
	names := []string{"cashflow_analysis", "debt_analysis"}
	stepPattern := `^(fetch|metrics|decide_[12](_retry)?|tool_(cashflow_analysis|debt_analysis)|explain(_retry)?|propose)$`
	if history {
		workflowPattern = `^finrun-history-agent\.1\.0$`
		promptPattern = `^history-claims\.1\.0$`
		names = []string{"history_cashflow_analysis", "history_debt_analysis"}
		stepPattern = `^(fetch|metrics|decide_[12](_retry)?|tool_(history_cashflow_analysis|history_debt_analysis)|explain(_retry)?|propose)$`
	}
	phasePattern := `^(fetch|metrics|decision|tool|explain|propose|done)$`
	maxSupp := 2
	if research {
		workflowPattern, promptPattern = `^finrun-research-agent\.2\.0$`, `^research-nodes\.2\.0$`
		phasePattern = `^(fetch|metrics|planner|analyst|reviewer|writer|tool|propose|done)$`
		stepPattern = `^(fetch|metrics|r_(planner|analyst|reviewer|writer)_[1-3]|r_accept_(planner|analyst|reviewer|writer)_[1-3]|r_tool_[1-4]|propose)$`
		names, maxSupp = []string{"r_tool_1", "r_tool_2", "r_tool_3", "r_tool_4"}, 4
	}
	if research21 {
		workflowPattern, promptPattern = `^finrun-research-agent\.2\.1$`, `^research-nodes\.2\.1$`
		phasePattern = `^(fetch|metrics|planner|analyst|reviewer|tool|propose|done)$`
		stepPattern = `^(fetch|metrics|r_(planner|analyst|reviewer)_[1-3]|r_accept_(planner|analyst|reviewer)_[1-3]|r_tool_[1-4]|propose)$`
	}

	if research22 || research23 || research24 || research25 || research26 || research27 || research28 {
		workflowPattern, promptPattern = `^finrun-research-agent\.2\.2$`, `^research-nodes\.2\.2$`
		phasePattern = `^(fetch|metrics|planner|analyst|reviewer|interpreter|tool|propose|done)$`
		stepPattern = `^(fetch|metrics|r_(planner_[12]|(analyst|reviewer)_[1-3]|interpreter_[12])|r_accept_(planner_[12]|(analyst|reviewer)_[1-3]|interpreter_[12])|r_tool_([1-9]|[12][0-9]|3[0-2])|propose)$`
		names, maxSupp = []string{}, 32
		for i := 1; i <= 32; i++ {
			names = append(names, fmt.Sprintf("r_tool_%d", i))
		}
	}
	if research23 {
		workflowPattern, promptPattern = `^finrun-research-agent\.2\.3$`, `^research-nodes\.2\.3$`
	}
	if research24 {
		workflowPattern, promptPattern = `^finrun-research-agent\.2\.4$`, `^research-nodes\.2\.4$`
	}
	if research26 {
		workflowPattern, promptPattern = `^finrun-research-agent\.2\.6$`, `^research-nodes\.2\.6$`
	}
	if research25 {
		workflowPattern, promptPattern = `^finrun-research-agent\.2\.5$`, `^research-nodes\.2\.5$`
	}
	if research27 {
		workflowPattern, promptPattern = `^finrun-research-agent\.2\.7$`, `^research-nodes\.2\.7$`
	}
	if research28 {
		workflowPattern, promptPattern = `^finrun-research-agent\.2\.8$`, `^research-nodes\.(2\.[89]|3\.[012])$`
	}
	maxModelRefs := 7
	if investigation {
		workflowPattern, promptPattern = `^finrun-investigation-agent\.1\.0$`, `^investigation-nodes\.1\.0$`
		phasePattern = `^(fetch|planner|retrieval|analyst|reviewer|publisher|done)$`
		stepPattern = `^(i_fetch|i_retrieval_[12]|i_(planner_1|analyst_[12]|reviewer_[12])|i_accept_(planner_1|analyst_[12]|reviewer_[12])|publisher)$`
		names, maxSupp, maxModelRefs = []string{"i_retrieval_1", "i_retrieval_2"}, 2, 5
	}
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.UseNumber()
	start, err := decoder.Token()
	if err != nil || start != json.Delim('{') {
		return nil, ErrCheckpointReply
	}
	value := map[string]any{}
	for decoder.More() {
		key, err := decoder.Token()
		if err != nil {
			return nil, ErrCheckpointReply
		}
		name, ok := key.(string)
		if !ok {
			return nil, ErrCheckpointReply
		}
		if _, exists := value[name]; exists {
			return nil, ErrCheckpointReply
		}
		var item any
		if decoder.Decode(&item) != nil {
			return nil, ErrCheckpointReply
		}
		value[name] = item
	}
	if _, err = decoder.Token(); err != nil {
		return nil, ErrCheckpointReply
	}
	if _, err = decoder.Token(); err != io.EOF {
		return nil, ErrCheckpointReply
	}
	allowed := []string{"run_id", "thread_id", "exists", "compatible", "identity_matches", "workflow_version", "prompt_version", "phase", "resume_kind", "checkpoint_id", "snapshot_id", "snapshot_hash", "metrics_ref", "model_refs", "supplemental_refs", "report_ref", "markdown_ref", "next", "interrupts"}
	if len(value) != len(allowed) {
		return nil, ErrCheckpointReply
	}
	for _, key := range allowed {
		if _, present := value[key]; !present {
			return nil, ErrCheckpointReply
		}
	}
	if value["run_id"] != runID || value["thread_id"] != runID {
		return nil, ErrCheckpointReply
	}
	for _, key := range []string{"exists", "compatible", "identity_matches"} {
		if _, ok := value[key].(bool); !ok {
			return nil, ErrCheckpointReply
		}
	}
	if value["identity_matches"] != true {
		return nil, ErrCheckpointReply
	}
	nullable := func(key, pattern string) bool {
		v := value[key]
		if v == nil {
			return true
		}
		s, ok := v.(string)
		return ok && regexp.MustCompile(pattern).MatchString(s)
	}
	for _, key := range []string{"snapshot_hash", "metrics_ref", "report_ref", "markdown_ref"} {
		if !nullable(key, `^[a-f0-9]{64}$`) {
			return nil, ErrCheckpointReply
		}
	}
	if !nullable("snapshot_id", `^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$`) || !nullable("checkpoint_id", `^[a-f0-9-]{16,64}$`) || !nullable("workflow_version", workflowPattern) || !nullable("prompt_version", promptPattern) || !nullable("phase", phasePattern) {
		return nil, ErrCheckpointReply
	}
	if value["snapshot_id"] != nil && value["snapshot_id"] != runID {
		return nil, ErrCheckpointReply
	}
	kind, ok := value["resume_kind"].(string)
	if !ok || !regexp.MustCompile(`^(missing|incompatible|invalid|interrupt|pending_effect|pending_gate|done)$`).MatchString(kind) {
		return nil, ErrCheckpointReply
	}
	refs, ok := value["model_refs"].([]any)
	if !ok || len(refs) > maxModelRefs {
		return nil, ErrCheckpointReply
	}
	for _, v := range refs {
		s, ok := v.(string)
		if !ok || !regexp.MustCompile(`^[a-f0-9]{64}$`).MatchString(s) {
			return nil, ErrCheckpointReply
		}
	}
	supp, ok := value["supplemental_refs"].(map[string]any)
	if !ok || len(supp) > maxSupp {
		return nil, ErrCheckpointReply
	}
	for k, v := range supp {
		found := false
		for _, name := range names {
			if name == k {
				found = true
			}
		}
		if !found {
			return nil, ErrCheckpointReply
		}
		s, ok := v.(string)
		if !ok || !regexp.MustCompile(`^[a-f0-9]{64}$`).MatchString(s) {
			return nil, ErrCheckpointReply
		}
	}
	next, ok := value["next"].([]any)
	if !ok || len(next) > 1 {
		return nil, ErrCheckpointReply
	}
	for _, v := range next {
		valid := v == "gate" || v == "effect"
		if research {
			text, ok := v.(string)
			valid = ok && regexp.MustCompile(`^(gate|fetch|metrics|tool|planner|analyst|reviewer|writer|accept_(planner|analyst|reviewer|writer)|propose)$`).MatchString(text)
		}
		if research22 || research23 || research24 || research25 || research26 || research27 || research28 {
			text, ok := v.(string)
			valid = ok && regexp.MustCompile(`^(gate|fetch|metrics|tool|planner|analyst|reviewer|interpreter|accept_(planner|analyst|reviewer|interpreter)|propose)$`).MatchString(text)
		}
		if investigation {
			text, ok := v.(string)
			valid = ok && regexp.MustCompile(`^(gate|fetch|retrieval|planner|analyst|reviewer|accept_(planner|analyst|reviewer)|publisher)$`).MatchString(text)
		}
		if !valid {
			return nil, ErrCheckpointReply
		}
	}
	interrupts, ok := value["interrupts"].([]any)
	if !ok || len(interrupts) > 1 {
		return nil, ErrCheckpointReply
	}
	for _, v := range interrupts {
		item, ok := v.(map[string]any)
		if !ok || len(item) != 2 {
			return nil, ErrCheckpointReply
		}
		step, ok := item["step_id"].(string)
		hash, hashOK := item["input_hash"].(string)
		if !ok || !hashOK || !regexp.MustCompile(stepPattern).MatchString(step) || !regexp.MustCompile(`^[a-f0-9]{64}$`).MatchString(hash) {
			return nil, ErrCheckpointReply
		}
	}
	return value, nil
}
