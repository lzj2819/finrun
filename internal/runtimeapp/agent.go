package runtimeapp

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"regexp"
	"strconv"
	"strings"
	"time"

	"finrun/internal/sandbox"
	"finrun/internal/snapshot"
	"finrun/internal/taskstore"
)

var agentID = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$`)
var stableFailure = regexp.MustCompile(`^[A-Z][A-Z0-9_]{1,63}$`)

type codedFailure string

func (e codedFailure) Error() string { return string(e) }

func str(m map[string]any, k string) string { s, _ := m[k].(string); return s }
func agentError() error                     { return errors.New("AGENT_CONTRACT_REJECTED") }
func cleanPayload(m map[string]any) map[string]any {
	out := map[string]any{}
	for k, v := range m {
		if k != "step_id" && k != "step_token" {
			out[k] = v
		}
	}
	return out
}
func only(m map[string]any, keys ...string) bool {
	if len(m) != len(keys) {
		return false
	}
	for _, k := range keys {
		if _, ok := m[k]; !ok {
			return false
		}
	}
	return true
}

func (r *Runtime) agentAction(w http.ResponseWriter, q *http.Request) {
	r.mu.Lock()
	x := r.active
	r.mu.Unlock()
	epoch, e := strconv.ParseInt(q.Header.Get("X-FinRun-Epoch"), 10, 64)
	if e != nil || x == nil || x.a.ID != q.PathValue("attempt") || x.a.Epoch != epoch {
		http.Error(w, "ATTEMPT_NOT_CURRENT", 401)
		return
	}
	x.mu.Lock()
	defer x.mu.Unlock()
	token := strings.TrimPrefix(q.Header.Get("Authorization"), "Bearer ")
	a, e := r.tasks.Authorize(x.ctx, x.a.ID, token)
	if e != nil || a.Epoch != epoch || x.ctx.Err() != nil {
		http.Error(w, "ATTEMPT_NOT_AUTHORIZED", 401)
		return
	}
	a.Token = token
	if a.Run.PipelineKind == "history_view" || a.Run.PipelineKind == "history_check" {
		http.Error(w, "DATA_ONLY_PIPELINE", http.StatusForbidden)
		return
	}
	bodyLimit := int64(1 << 20)
	if research22Run(a.Run) || research23Run(a.Run) || research24Run(a.Run) || research25Run(a.Run) || research26Run(a.Run) || research27Run(a.Run) || research28Run(a.Run) || investigationRun(a.Run) {
		bodyLimit = 8 << 20
	}
	raw, e := io.ReadAll(io.LimitReader(q.Body, bodyLimit+1))
	if e != nil || int64(len(raw)) > bodyLimit {
		http.Error(w, "INVALID_INPUT", 400)
		return
	}
	obj, e := snapshot.DecodeObject(raw)
	if e != nil {
		http.Error(w, "INVALID_INPUT", 400)
		return
	}
	action := q.PathValue("action")
	var result any
	if action == "permit" {
		if !only(obj, "step_id", "input_hash") {
			e = agentError()
		} else {
			var p taskstore.StepPermit
			p, e = r.tasks.Permit(x.ctx, a.ID, token, str(obj, "step_id"), str(obj, "input_hash"))
			result = map[string]string{"step_id": p.StepID, "step_token": p.Token}
		}
	} else {
		var permit taskstore.StepInfo
		permit, e = r.tasks.ValidateStep(x.ctx, a.ID, token, str(obj, "step_id"), str(obj, "step_token"))
		if e == nil {
			x.stepID, x.stepToken = permit.StepID, str(obj, "step_token")
			result, e = r.dispatchAgent(x, a, action, permit, cleanPayload(obj))
		}
	}
	if e != nil {
		if action == "permit" && errors.Is(e, taskstore.ErrControl) {
			current, readErr := r.tasks.Get(x.ctx, a.Run.OwnerID, a.RunID)
			if readErr == nil && current.ControlIntent == "pause" {
				http.Error(w, "STEP_PAUSE_REQUESTED", http.StatusConflict)
				return
			}
		}
		x.stepError = true
		var code codedFailure
		if errors.As(e, &code) {
			x.failureCode = string(code)
		}
		fmt.Fprintf(os.Stderr, "agent action failed: %s (%T)\n", action, e)
		http.Error(w, "AGENT_STEP_FAILED", 422)
		return
	}
	writeJSON(w, result)
}

func (r *Runtime) dispatchAgent(x *activeAttempt, a taskstore.Attempt, action string, p taskstore.StepInfo, obj map[string]any) (any, error) {
	if investigationRun(a.Run) {
		if action == "fetch" {
			return r.fetchInvestigation(x, a, p, obj)
		}
		if action == "tool" {
			return r.dispatchInvestigationTool(x, a, p, obj)
		}
		if action == "propose" {
			return r.proposeInvestigationReport(x, a, p, obj)
		}
	}
	if researchRun(a.Run) {
		if action == "tool" {
			return r.dispatchResearchTool(x, a, p, obj)
		}
		if action == "propose" {
			return r.proposeResearchReport(x, a, p, obj)
		}
	}
	if a.Run.InputContract == taskstore.HistoryContract && (action == "fetch" || action == "metrics" || action == "tool") {
		return r.dispatchHistoryAgent(x, a, action, p, obj)
	}
	switch action {
	case "fetch":
		if !only(obj) || p.StepID != "fetch" || p.InputHash != snapshot.Digest([]byte("{}")) {
			return nil, agentError()
		}
		if _, e := r.fetch(x, a); e != nil {
			return nil, e
		}
		current, e := r.tasks.Authorize(x.ctx, a.ID, a.Token)
		if e != nil {
			return nil, e
		}
		current.Token = a.Token
		raw, e := r.load(x.ctx, current, current.Run.SnapshotRef)
		if e != nil {
			return nil, e
		}
		s, e := snapshot.DecodeObject(raw)
		if e != nil {
			return nil, e
		}
		result := map[string]any{"snapshot_id": a.RunID, "snapshot_hash": current.Run.SnapshotRef, "snapshot": s, "source_metadata": r.sourceMetadata(x.ctx, current)}
		if current.Run.MonitorID != "" {
			monitorContext, err := r.monitorContext(x.ctx, current)
			if err != nil {
				return nil, err
			}
			result["monitor_context"] = monitorContext
		}
		return result, nil
	case "metrics":
		if !only(obj) || p.StepID != "metrics" {
			return nil, agentError()
		}
		bound, _ := snapshot.Canonical(map[string]any{"snapshot_hash": a.Run.SnapshotRef})
		if p.InputHash != snapshot.Digest(bound) {
			return nil, agentError()
		}
		value, e := r.metrics(x, a)
		if e != nil {
			return nil, e
		}
		m := value.(map[string]string)
		data, e := r.toolData(x.ctx, a, m["metrics_ref"])
		return map[string]any{"metrics_ref": m["metrics_ref"], "result": data}, e
	case "tool":
		return r.agentTool(x, a, p, obj)
	case "model_begin":
		if research28Run(a.Run) && r.modelMode() == "live" && !r.research28LiveAllowed() {
			return nil, codedFailure("RESEARCH_LIVE_APPROVAL_REQUIRED")
		}
		if research28Run(a.Run) && (strings.HasPrefix(p.StepID, "r_reviewer_") || strings.HasPrefix(p.StepID, "r_interpreter_")) {
			if err := r.prepareResearch28Review(x, a, p, obj); err != nil {
				return nil, err
			}
			obj = map[string]any{"logical_key": obj["logical_key"], "input_hash": obj["input_hash"]}
		}
		if research27Run(a.Run) && strings.HasPrefix(p.StepID, "r_reviewer_") {
			if err := r.prepareResearch27Review(x, a, p, obj); err != nil {
				return nil, err
			}
			obj = map[string]any{"logical_key": obj["logical_key"], "input_hash": obj["input_hash"]}
		}
		if !only(obj, "logical_key", "input_hash") || p.StepID != str(obj, "logical_key") || p.InputHash != str(obj, "input_hash") {
			return nil, agentError()
		}
		key := str(obj, "logical_key")
		validKey := regexp.MustCompile(`^(decide_[12](_retry)?|explain(_retry)?)$`).MatchString(key)
		if researchRun(a.Run) {
			validKey = researchModelStepForRun(a.Run, key)
		}
		if investigationRun(a.Run) {
			validKey = investigationModelStep.MatchString(key)
		}
		if !validKey {
			return nil, agentError()
		}
		physical := "m_" + a.ID + "_" + key
		op, created, e := r.beginOperation(x, a, key, physical, "model", p.InputHash)
		if e != nil {
			return nil, e
		}
		reply := map[string]any{"operation_id": op.ID, "dispatch": created, "response": nil, "model_ref": nil}
		if !created {
			if op.Status != "completed" || !op.ExecutionExited {
				return nil, errors.New("MODEL_OUTCOME_UNKNOWN")
			}
			raw, e := r.load(x.ctx, a, op.ResultRef)
			if e != nil {
				return nil, e
			}
			v, e := snapshot.DecodeObject(raw)
			if e != nil {
				return nil, e
			}
			reply["response"] = v
			reply["model_ref"] = op.ResultRef
		}
		return reply, nil
	case "model_finish", "model_error":
		return r.agentModelFinish(x, a, action, p, obj)
	case "propose":
		return r.proposeReport(x, a, p, obj)
	}
	return nil, agentError()
}

func (r *Runtime) operationResult(ctx context.Context, a taskstore.Attempt, key, kind string) (string, error) {
	var ref string
	e := r.pool.QueryRow(ctx, `SELECT result_ref FROM app.operations WHERE run_id=$1 AND logical_key=$2 AND kind=$3 AND status='completed' AND execution_exited`, a.RunID, key, kind).Scan(&ref)
	return ref, e
}
func (r *Runtime) toolData(ctx context.Context, a taskstore.Attempt, ref string) (map[string]any, error) {
	raw, e := r.load(ctx, a, ref)
	if e != nil {
		return nil, e
	}
	var execution sandbox.Result
	if json.Unmarshal(raw, &execution) != nil || !execution.ExitConfirmed || !execution.CleanupComplete {
		return nil, agentError()
	}
	frame, e := snapshot.DecodeObject(execution.Stdout)
	if e != nil {
		return nil, e
	}
	result, ok := frame["result"].(map[string]any)
	if !ok || frame["status"] != "ok" {
		return nil, agentError()
	}
	return result, nil
}
func (r *Runtime) runAgentTool(x *activeAttempt, a taskstore.Attempt, name, key string, reportInput any) (string, map[string]any, error) {
	raw, e := r.load(x.ctx, a, a.Run.SnapshotRef)
	if e != nil {
		return "", nil, e
	}
	s, e := snapshot.DecodeObject(raw)
	if e != nil {
		return "", nil, e
	}
	payload := map[string]any{"schema_version": "0.1.0", "tool_name": name, "call_id": a.RunID + "." + key, "input_hash": a.Run.SnapshotRef, "snapshot": s}
	if reportInput != nil {
		payload["report_input"] = reportInput
	}
	input, _ := json.Marshal(payload)
	if a.Run.InputContract == taskstore.HistoryContract {
		if name != "history_observation" && name != "history_metrics" && name != "history_cashflow_analysis" && name != "history_debt_analysis" && name != "history_validate_report" {
			return "", nil, agentError()
		}
		payload["schema_version"] = "history-tool.1.0"
		delete(payload, "snapshot")
		payload["analysis_input"] = s
		input, _ = json.Marshal(payload)
	}
	scope := sandbox.Scope{DeploymentID: r.cfg.Deployment, RunID: a.RunID, AttemptID: a.ID, ExecutionID: "t_" + a.ID + "_" + key}
	op, created, e := r.beginOperation(x, a, key, scope.ExecutionID, "tool", snapshot.Digest(input))
	if e != nil {
		return "", nil, e
	}
	if !created {
		if op.Status != "completed" {
			return "", nil, agentError()
		}
		data, e := r.toolData(x.ctx, a, op.ResultRef)
		return op.ResultRef, data, e
	}
	result, toolErr := r.tools.RunScoped(x.ctx, name, input, 30*time.Second, scope)
	// Measurement for the output-ceiling question: actual stdout bytes per
	// tool execution versus the 1 MiB admission limit, bodies excluded.
	fmt.Fprintf(os.Stderr, "tool %s: output_bytes=%d limit=%d exit=%v\n", name, len(result.Stdout), sandbox.MaxJSONBytes, toolErr == nil)
	serialized, _ := json.Marshal(result)
	c, stop := context.WithTimeout(context.Background(), 5*time.Second)
	defer stop()
	ref, e := r.save(c, a, serialized, "tool_result")
	if e != nil {
		return "", nil, e
	}
	if toolErr != nil {
		_ = r.tasks.FailOperation(c, a.ID, a.Token, op.ID, ref.SHA256, result.ExitConfirmed && result.CleanupComplete)
		var response struct {
			Error struct {
				Code string `json:"code"`
			} `json:"error"`
		}
		if json.Unmarshal(result.Stdout, &response) == nil && stableFailure.MatchString(response.Error.Code) {
			return "", nil, codedFailure(response.Error.Code)
		}
		return "", nil, toolErr
	}
	if !result.ExitConfirmed || !result.CleanupComplete {
		return "", nil, errors.New("TOOL_EXIT_UNCONFIRMED")
	}
	if e = r.completeExitedOperation(c, a, op.ID, ref.SHA256); e != nil {
		return "", nil, e
	}
	data, e := r.toolData(c, a, ref.SHA256)
	return ref.SHA256, data, e
}
func (r *Runtime) agentTool(x *activeAttempt, a taskstore.Attempt, p taskstore.StepInfo, obj map[string]any) (any, error) {
	if !only(obj, "tool_name", "arguments") {
		return nil, agentError()
	}
	name := str(obj, "tool_name")
	args, ok := obj["arguments"].(map[string]any)
	if !ok || !only(args, "reason_code", "evidence_ids") || (name != "cashflow_analysis" && name != "debt_analysis") {
		return nil, agentError()
	}
	want := "cashflow_quality"
	if name == "debt_analysis" {
		want = "leverage_structure"
	}
	if str(args, "reason_code") != want || p.StepID != "tool_"+name {
		return nil, agentError()
	}
	bound, e := agentHash(map[string]any{"snapshot_hash": a.Run.SnapshotRef, "name": name, "args": args})
	if e != nil || p.InputHash != bound {
		return nil, agentError()
	}
	ids, ok := args["evidence_ids"].([]any)
	if !ok || len(ids) < 1 || len(ids) > 12 {
		return nil, agentError()
	}
	ref, e := r.operationResult(x.ctx, a, "financial_metrics", "tool")
	if e != nil {
		return nil, e
	}
	basics, e := r.toolData(x.ctx, a, ref)
	if e != nil {
		return nil, e
	}
	evidence := basics["evidence"].(map[string]any)
	metrics := basics["metrics"].(map[string]any)
	for _, v := range ids {
		sid, ok := v.(string)
		if !ok {
			return nil, agentError()
		}
		if _, yes := evidence[sid]; !yes {
			if _, yes = metrics[sid]; !yes {
				return nil, agentError()
			}
		}
	}
	ref, data, e := r.runAgentTool(x, a, name, "tool_"+name, nil)
	return map[string]any{"tool_ref": ref, "result": data}, e
}
func (r *Runtime) agentModelFinish(x *activeAttempt, a taskstore.Attempt, action string, p taskstore.StepInfo, obj map[string]any) (any, error) {
	id := str(obj, "operation_id")
	var key string
	e := r.pool.QueryRow(x.ctx, `SELECT logical_key FROM app.operations WHERE id=$1 AND attempt_id=$2 AND kind='model' AND status='running'`, id, a.ID).Scan(&key)
	if e != nil || key != p.StepID {
		return nil, agentError()
	}
	c, stop := context.WithTimeout(context.Background(), 5*time.Second)
	defer stop()
	if action == "model_error" {
		if !only(obj, "operation_id", "error_code") || !agentID.MatchString(str(obj, "error_code")) {
			return nil, agentError()
		}
		raw, _ := json.Marshal(map[string]any{"error_code": str(obj, "error_code"), "local_request_exited": true})
		ref, e := r.save(c, a, raw, "model_error")
		if e != nil {
			return nil, e
		}
		e = r.tasks.FailOperation(c, a.ID, a.Token, id, ref.SHA256, true)
		return map[string]bool{"accepted": e == nil}, e
	}
	if !only(obj, "operation_id", "response") {
		return nil, agentError()
	}
	v, ok := obj["response"].(map[string]any)
	if !ok || !only(v, "model", "message", "finish_reason", "usage") {
		return nil, agentError()
	}
	model := str(v, "model")
	if model == "" || len(model) > 128 {
		return nil, agentError()
	}
	message, ok := v["message"].(map[string]any)
	if !ok || str(message, "role") != "assistant" {
		return nil, agentError()
	}
	if _, yes := message["reasoning_content"]; yes {
		return nil, agentError()
	}
	raw, e := json.Marshal(v)
	responseLimit := 256 * 1024
	if research22Run(a.Run) || research23Run(a.Run) || research24Run(a.Run) || research25Run(a.Run) || research26Run(a.Run) || research27Run(a.Run) || research28Run(a.Run) {
		responseLimit = 16 << 20
	}
	if e != nil || len(raw) > responseLimit {
		return nil, agentError()
	}
	if r.cfg.ModelKey != "" && strings.Contains(string(raw), r.cfg.ModelKey) {
		return nil, agentError()
	}
	ref, e := r.save(c, a, raw, "model_response")
	if e != nil {
		return nil, e
	}
	e = r.completeExitedOperation(c, a, id, ref.SHA256)
	return map[string]any{"model_ref": ref.SHA256, "response": v}, e
}

func (r *Runtime) sourceMetadata(ctx context.Context, a taskstore.Attempt) map[string]any {
	source := map[string]any{}
	rows, e := r.pool.Query(ctx, `SELECT sha256 FROM app.artifacts WHERE run_id=$1 AND kind='source_evidence'`, a.RunID)
	if e != nil {
		return source
	}
	var refs []string
	for rows.Next() {
		var ref string
		if rows.Scan(&ref) == nil {
			refs = append(refs, ref)
		}
	}
	rows.Close()
	for _, ref := range refs {
		raw, e := r.load(ctx, a, ref)
		if e != nil {
			continue
		}
		m, e := snapshot.DecodeObject(raw)
		if e != nil {
			continue
		}
		ann, ok := m["announcement"].(map[string]any)
		if !ok {
			continue
		}
		source["latest_status"] = "source_confirmed_latest"
		for _, k := range []string{"disclosed_at", "queried_at"} {
			if v, ok := ann[k].(string); ok {
				source[k] = v
			}
		}
		for _, k := range []string{"source_url", "detail_url", "url", "pdf_url"} {
			if v, ok := ann[k].(string); ok {
				source["announcement_url"] = v
				break
			}
		}
		if items, ok := m["raw_responses"].([]any); ok {
			for _, item := range items {
				if record, ok := item.(map[string]any); ok {
					if v, ok := record["finished_at"].(string); ok {
						source["financial_fetched_at"] = v
					}
				}
			}
		}
		break
	}
	return source
}
func (r *Runtime) proposeReport(x *activeAttempt, a taskstore.Attempt, p taskstore.StepInfo, obj map[string]any) (any, error) {
	if p.StepID != "propose" || !only(obj, "claims", "model_refs", "supplemental_refs", "decision_trace") {
		return nil, agentError()
	}
	bound, e := agentHash(obj)
	if e != nil || p.InputHash != bound {
		return nil, agentError()
	}
	modelRefs, ok := obj["model_refs"].([]any)
	if !ok || len(modelRefs) < 2 || len(modelRefs) > 6 {
		return nil, agentError()
	}
	var explainRef string
	var response map[string]any
	for _, key := range []string{"explain_retry", "explain"} {
		ref, e := r.operationResult(x.ctx, a, key, "model")
		if e == nil {
			explainRef = ref
			raw, e := r.load(x.ctx, a, ref)
			if e != nil {
				return nil, e
			}
			response, e = snapshot.DecodeObject(raw)
			if e != nil {
				return nil, e
			}
			break
		}
	}
	if explainRef == "" {
		return nil, agentError()
	}
	found := false
	for _, v := range modelRefs {
		ref, ok := v.(string)
		if !ok {
			return nil, agentError()
		}
		var count int
		e := r.pool.QueryRow(x.ctx, `SELECT count(*) FROM app.operations WHERE run_id=$1 AND kind='model' AND status='completed' AND execution_exited AND result_ref=$2`, a.RunID, ref).Scan(&count)
		if e != nil || count < 1 {
			return nil, agentError()
		}
		if ref == explainRef {
			found = true
		}
	}
	if !found {
		return nil, agentError()
	}
	message, ok := response["message"].(map[string]any)
	if !ok {
		return nil, agentError()
	}
	claims, e := snapshot.DecodeObject([]byte(str(message, "content")))
	if e != nil {
		return nil, agentError()
	}
	expected, _ := json.Marshal(claims)
	actual, _ := json.Marshal(obj["claims"])
	if string(expected) != string(actual) {
		return nil, agentError()
	}
	basicsKey, validateName, workflowVersion, promptVersion := "financial_metrics", "validate_report", "finrun-agent-0.1.0", "financial-claims-0.5.0"
	names := []string{"cashflow_analysis", "debt_analysis"}
	if a.Run.InputContract == taskstore.HistoryContract {
		basicsKey = "history_metrics"
		validateName = "history_validate_report"
		workflowVersion = "finrun-history-agent.1.0"
		promptVersion = "history-claims.1.0"
		names = []string{"history_cashflow_analysis", "history_debt_analysis"}
	}
	basicsRef, e := r.operationResult(x.ctx, a, basicsKey, "tool")
	if e != nil {
		return nil, e
	}
	basics, e := r.toolData(x.ctx, a, basicsRef)
	if e != nil {
		return nil, e
	}
	supplied, ok := obj["supplemental_refs"].(map[string]any)
	if !ok || len(supplied) > 2 {
		return nil, agentError()
	}
	supplemental := map[string]any{}
	var selectedCount int
	if e = r.pool.QueryRow(x.ctx, `SELECT count(*) FROM app.operations WHERE run_id=$1 AND logical_key IN ($2,$3) AND status='completed' AND execution_exited`, a.RunID, "tool_"+names[0], "tool_"+names[1]).Scan(&selectedCount); e != nil || selectedCount != len(supplied) {
		return nil, agentError()
	}
	for name, v := range supplied {
		if name != names[0] && name != names[1] {
			return nil, agentError()
		}
		ref, e := r.operationResult(x.ctx, a, "tool_"+name, "tool")
		if e != nil || v != ref {
			return nil, agentError()
		}
		result, e := r.toolData(x.ctx, a, ref)
		if e != nil {
			return nil, e
		}
		supplemental[name] = result
	}
	current, e := r.tasks.Get(x.ctx, a.Run.OwnerID, a.RunID)
	if e != nil {
		return nil, e
	}
	var generatedAt time.Time
	if e = r.pool.QueryRow(x.ctx, `SELECT completed_at FROM app.operations WHERE run_id=$1 AND kind='model' AND result_ref=$2 AND execution_exited`, a.RunID, explainRef).Scan(&generatedAt); e != nil {
		return nil, e
	}
	metadata := map[string]any{"run_id": a.RunID, "model": str(response, "model"), "model_mode": r.modelMode(), "model_calls": current.ModelBudgetUsed, "generated_at": generatedAt.UTC().Format(time.RFC3339Nano), "workflow_version": workflowVersion, "prompt_version": promptVersion, "source": r.sourceMetadata(x.ctx, a), "tool_decisions": obj["decision_trace"]}
	if current.MonitorID != "" {
		metadata["monitor_context"] = map[string]any{"monitor_id": current.MonitorID, "version_id": current.MonitorVersionID, "comparison_baseline_report_id": current.ComparisonBaselineReportID}
	}
	_, validated, e := r.runAgentTool(x, a, validateName, validateName, map[string]any{"basics": basics, "supplemental": supplemental, "claims": claims, "metadata": metadata})
	if e != nil {
		return nil, e
	}
	report, ok := validated["report"].(map[string]any)
	if !ok {
		return nil, agentError()
	}
	text, ok := validated["markdown"].(string)
	if !ok {
		return nil, agentError()
	}
	raw, _ := json.Marshal(report)
	jsonRef, e := r.save(x.ctx, a, raw, "report_json_candidate")
	if e != nil {
		return nil, e
	}
	mdRef, e := r.save(x.ctx, a, []byte(text), "report_markdown_candidate")
	if e != nil {
		return nil, e
	}
	snapshotRaw, e := r.load(x.ctx, a, a.Run.SnapshotRef)
	if e != nil {
		return nil, e
	}
	snapshotBody, e := snapshot.DecodeObject(snapshotRaw)
	if e != nil {
		return nil, e
	}
	var states map[string]string
	scope := ""
	var historyRules json.RawMessage
	if a.Run.InputContract == taskstore.HistoryContract {
		historyRules, e = json.Marshal(map[string]any{"schema_version": "history-rule-projection.1.0", "rules": report["rules"], "effective_hash": report["effective_hash"], "signal_hash": report["signal_hash"], "analysis_quality": report["analysis_quality"]})
	} else {
		states, scope, e = monitorProjection(report, snapshotBody)
	}
	if e != nil {
		return nil, e
	}
	e = r.tasks.StageReport(x.ctx, a.ID, a.Token, taskstore.ReportInput{JSONRef: jsonRef.SHA256, MarkdownRef: mdRef.SHA256, SnapshotRef: a.Run.SnapshotRef, Quality: str(report, "quality"), ModelRef: explainRef, RuleStates: states, ComparisonScope: scope, ComparisonBaselineReportID: current.ComparisonBaselineReportID, HistoryRules: historyRules})
	return map[string]any{"accepted": e == nil, "report_ref": jsonRef.SHA256, "markdown_ref": mdRef.SHA256}, e
}
