package runtimeapp

// 冻结证据调查。所有 effect 都通过现有 attempt/epoch/permit、
// operation 账本与 StageReport 发布事务。

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"regexp"
	"strings"
	"time"

	"finrun/internal/history"
	"finrun/internal/sandbox"
	"finrun/internal/snapshot"
	"finrun/internal/taskstore"
)

const investigationWorkflow = "finrun-investigation-agent.1.0"
const investigationPrompt = "investigation-nodes.1.0"
const investigationReading = "investigation-reading.1.0"
const anchoredInvestigationReading = "investigation-reading.2.0"

var investigationModelStep = regexp.MustCompile(`^i_(planner_1|analyst_[12]|reviewer_[12])$`)
var investigationAcceptStep = regexp.MustCompile(`^i_accept_(planner_1|analyst_[12]|reviewer_[12])$`)
var investigationAnchorHash = regexp.MustCompile(`^[a-f0-9]{64}$`)

func investigationRequest(run taskstore.Run) (taskstore.HistoryRequest, bool) {
	var request taskstore.HistoryRequest
	if json.Unmarshal(run.HistoryRequest, &request) != nil {
		return taskstore.HistoryRequest{}, false
	}
	return request, request.InvestigationInputRef != nil
}

func investigationRun(run taskstore.Run) bool {
	_, requested := investigationRequest(run)
	return run.InputContract == taskstore.HistoryContract && run.PipelineKind == "history_research" &&
		(run.VersionPins.WorkflowVersion == investigationWorkflow || requested)
}

// SubmitInvestigationCanary 是受控内部入口，不挂载到公共 HTTP API。
func (r *Runtime) SubmitInvestigationCanary(ctx context.Context, owner, key string, raw []byte) (taskstore.Run, error) {
	run, _, err := r.submitInvestigationCanary(ctx, owner, key, raw)
	return run, err
}

func (r *Runtime) submitInvestigationCanary(ctx context.Context, owner, key string, raw []byte) (taskstore.Run, bool, error) {
	if !r.cfg.InvestigationEnabled || !r.cfg.HistoryEnabled || !r.cfg.AgentEnabled || r.historyFiles == nil || r.tasks == nil {
		return taskstore.Run{}, false, codedFailure("INVESTIGATION_CANARY_DISABLED")
	}
	body, err := snapshot.DecodeObject(raw)
	if err != nil || str(body, "schema_version") != "investigation-canary-input.1" {
		return taskstore.Run{}, false, taskstore.ErrInvalid
	}
	identity, ok := body["identity"].(map[string]any)
	provenance, provenanceOK := body["provenance"].(map[string]any)
	if !ok || !provenanceOK || (str(provenance, "source_mode") != "online" && str(provenance, "source_mode") != "sample") {
		return taskstore.Run{}, false, taskstore.ErrInvalid
	}
	market, code := str(identity, "market"), str(identity, "code")
	normalized, err := history.Normalize(market, code)
	if err != nil || normalized != code {
		return taskstore.Run{}, false, taskstore.ErrInvalid
	}
	canonical, err := agentCanonical(body)
	if err != nil {
		return taskstore.Run{}, false, err
	}
	ref, err := r.historyFiles.Put(canonical)
	if err != nil {
		return taskstore.Run{}, false, err
	}
	var parent *taskstore.InvestigationParent
	if anchor, anchored := body["report_anchor"].(map[string]any); anchored {
		parent = &taskstore.InvestigationParent{
			RunID: str(anchor, "parent_run_id"), ReportHash: str(anchor, "parent_report_hash"),
			SnapshotHash: str(anchor, "parent_snapshot_hash"), QuestionID: str(anchor, "question_id"),
			ModelMode: r.modelMode(),
		}
	}
	return r.tasks.SubmitHistory(ctx, owner, key, "history_research", taskstore.HistoryRequest{
		Market: market, Code: code, InvestigationInputRef: &ref, InvestigationParent: parent,
		InvestigationSourceMode: str(provenance, "source_mode")})
}

func (r *Runtime) fetchInvestigation(x *activeAttempt, a taskstore.Attempt, p taskstore.StepInfo, obj map[string]any) (any, error) {
	expected, _ := agentHash(map[string]any{})
	if !r.cfg.InvestigationEnabled || !only(obj) || p.StepID != "i_fetch" || p.InputHash != expected {
		return nil, agentError()
	}
	request, ok := investigationRequest(a.Run)
	if !ok {
		return nil, agentError()
	}
	if a.Run.SnapshotRef == "" {
		raw, err := r.historyFiles.Get(*request.InvestigationInputRef)
		if err != nil {
			return nil, err
		}
		ref, err := r.save(x.ctx, a, raw, "investigation_canary_input")
		if err != nil {
			return nil, err
		}
		if ref.SHA256 != request.InvestigationInputRef.SHA256 {
			return nil, agentError()
		}
		if err = r.tasks.FreezeSnapshot(x.ctx, a.ID, a.Token, ref.SHA256); err != nil {
			return nil, err
		}
	}
	current, err := r.tasks.Authorize(x.ctx, a.ID, a.Token)
	if err != nil {
		return nil, err
	}
	current.Token = a.Token
	_, result, err := r.runInvestigationTool(x, current, "investigation_validate_input", "investigation_validate_input", map[string]any{})
	if err != nil {
		return nil, err
	}
	return map[string]any{"snapshot_id": a.RunID, "snapshot_hash": current.Run.SnapshotRef, "input_projection": result}, nil
}

func (r *Runtime) runInvestigationTool(x *activeAttempt, a taskstore.Attempt, name, key string, data map[string]any) (string, map[string]any, error) {
	if !investigationRun(a.Run) {
		return "", nil, agentError()
	}
	raw, err := r.load(x.ctx, a, a.Run.SnapshotRef)
	if err != nil {
		return "", nil, err
	}
	input, err := snapshot.DecodeObject(raw)
	if err != nil {
		return "", nil, err
	}
	payload := map[string]any{"schema_version": "investigation-effect.1", "tool_name": name,
		"call_id": a.RunID + "." + key, "input_hash": a.Run.SnapshotRef, "analysis_input": input, "report_input": data}
	encoded, err := json.Marshal(payload)
	if err != nil {
		return "", nil, err
	}
	scope := sandbox.Scope{DeploymentID: r.cfg.Deployment, RunID: a.RunID, AttemptID: a.ID, ExecutionID: "t_" + a.ID + "_" + key}
	op, created, err := r.beginOperation(x, a, key, scope.ExecutionID, "tool", snapshot.Digest(encoded))
	if err != nil {
		return "", nil, err
	}
	if !created {
		if op.Status != "completed" || !op.ExecutionExited {
			return "", nil, errors.New("TOOL_OUTCOME_UNKNOWN")
		}
		value, err := r.toolData(x.ctx, a, op.ResultRef)
		return op.ResultRef, value, err
	}
	execution, toolErr := r.tools.RunScoped(x.ctx, name, encoded, 30*time.Second, scope)
	serialized, _ := json.Marshal(execution)
	cleanup, done := context.WithTimeout(context.Background(), 8*time.Second)
	defer done()
	ref, err := r.save(cleanup, a, serialized, "investigation_tool_result")
	if err != nil {
		return "", nil, err
	}
	if toolErr != nil {
		// 仅输出注册工具名和固定 effect 的稳定错误代码；不打印输入或正文。
		code := "INVESTIGATION_EFFECT_REJECTED"
		if frame, decodeErr := snapshot.DecodeObject(execution.Stdout); decodeErr == nil {
			if failure, ok := frame["error"].(map[string]any); ok && stableFailure.MatchString(str(failure, "code")) {
				code = str(failure, "code")
			}
		}
		for _, line := range strings.Split(execution.Stderr, "\n") {
			var diagnostic struct {
				Code string `json:"error_code"`
			}
			if json.Unmarshal([]byte(line), &diagnostic) == nil && stableFailure.MatchString(diagnostic.Code) {
				code = diagnostic.Code
			}
		}
		fmt.Fprintf(os.Stderr, "investigation tool %s failed: %s\n", name, code)
		_ = r.tasks.FailOperation(cleanup, a.ID, a.Token, op.ID, ref.SHA256, execution.ExitConfirmed && execution.CleanupComplete)
		return "", nil, toolErr
	}
	if !execution.ExitConfirmed || !execution.CleanupComplete {
		return "", nil, errors.New("TOOL_EXIT_UNCONFIRMED")
	}
	if err = r.completeExitedOperation(cleanup, a, op.ID, ref.SHA256); err != nil {
		return "", nil, err
	}
	value, err := r.toolData(cleanup, a, ref.SHA256)
	return ref.SHA256, value, err
}

func (r *Runtime) investigationNode(ctx context.Context, a taskstore.Attempt, role, modelStep, ref string) (map[string]any, error) {
	if !investigationModelStep.MatchString(modelStep) || modelStep != "i_"+role+"_"+modelStep[len(modelStep)-1:] {
		return nil, agentError()
	}
	var key string
	err := r.pool.QueryRow(ctx, `SELECT logical_key FROM app.operations WHERE run_id=$1 AND kind='tool' AND status='completed' AND execution_exited AND result_ref=$2`, a.RunID, ref).Scan(&key)
	if err != nil || key != "i_accept_"+modelStep[2:] || !investigationAcceptStep.MatchString(key) {
		return nil, agentError()
	}
	value, err := r.toolData(ctx, a, ref)
	if err != nil || value["accepted"] != true {
		return nil, agentError()
	}
	provenance, ok := value["provenance"].(map[string]any)
	if !ok || str(provenance, "node") != role || str(provenance, "model_step") != modelStep {
		return nil, agentError()
	}
	modelRef, err := r.operationResult(ctx, a, modelStep, "model")
	if err != nil || modelRef != str(provenance, "model_ref") {
		return nil, agentError()
	}
	return value, nil
}

func (r *Runtime) investigationRetrieval(ctx context.Context, a taskstore.Attempt, key, ref string) (map[string]any, error) {
	if key != "i_retrieval_1" && key != "i_retrieval_2" {
		return nil, agentError()
	}
	actual, err := r.operationResult(ctx, a, key, "tool")
	if err != nil || actual != ref {
		return nil, agentError()
	}
	return r.toolData(ctx, a, ref)
}

func (r *Runtime) dispatchInvestigationTool(x *activeAttempt, a taskstore.Attempt, p taskstore.StepInfo, obj map[string]any) (any, error) {
	expected, err := agentHash(mergeResearchBinding(a.Run.SnapshotRef, obj))
	if err != nil || expected != p.InputHash {
		return nil, agentError()
	}
	switch str(obj, "operation") {
	case "retrieve":
		followup := p.StepID == "i_retrieval_2"
		if (!followup && (!only(obj, "operation", "plan_ref") || p.StepID != "i_retrieval_1")) ||
			(followup && !only(obj, "operation", "plan_ref", "analyst_ref", "previous_ref")) {
			return nil, agentError()
		}
		planNode, err := r.investigationNode(x.ctx, a, "planner", "i_planner_1", str(obj, "plan_ref"))
		if err != nil {
			return nil, err
		}
		data := map[string]any{"plan": planNode["document"]}
		if followup {
			analyst, err := r.investigationNode(x.ctx, a, "analyst", "i_analyst_1", str(obj, "analyst_ref"))
			if err != nil {
				return nil, err
			}
			previous, err := r.investigationRetrieval(x.ctx, a, "i_retrieval_1", str(obj, "previous_ref"))
			if err != nil {
				return nil, err
			}
			data["analyst"] = analyst["document"].(map[string]any)["response"]
			data["previous"] = previous
		}
		ref, result, err := r.runInvestigationTool(x, a, "investigation_retrieve", p.StepID, data)
		return map[string]any{"tool_ref": ref, "result": result}, err
	case "accept":
		if !only(obj, "operation", "node", "model_step") && !only(obj, "operation", "node", "model_step", "plan_ref", "retrieval_ref", "correction_state") &&
			!only(obj, "operation", "node", "model_step", "analyst_ref", "retrieval_ref") {
			return nil, agentError()
		}
		role, modelStep := str(obj, "node"), str(obj, "model_step")
		if !investigationModelStep.MatchString(modelStep) || modelStep != "i_"+role+"_"+modelStep[len(modelStep)-1:] || p.StepID != "i_accept_"+modelStep[2:] {
			return nil, agentError()
		}
		modelRef, err := r.operationResult(x.ctx, a, modelStep, "model")
		if err != nil {
			return nil, err
		}
		raw, err := r.load(x.ctx, a, modelRef)
		if err != nil {
			return nil, err
		}
		response, err := snapshot.DecodeObject(raw)
		if err != nil {
			return nil, err
		}
		provenance := map[string]any{"node": role, "model_step": modelStep, "model_ref": modelRef}
		data := map[string]any{"node": role, "response": response, "provenance": provenance}
		if role == "analyst" {
			planNode, err := r.investigationNode(x.ctx, a, "planner", "i_planner_1", str(obj, "plan_ref"))
			if err != nil {
				return nil, err
			}
			retrievalKey := "i_retrieval_1"
			if modelStep == "i_analyst_2" && str(obj, "correction_state") == "followup_exhausted" {
				retrievalKey = "i_retrieval_2"
			}
			retrieval, err := r.investigationRetrieval(x.ctx, a, retrievalKey, str(obj, "retrieval_ref"))
			if err != nil {
				return nil, err
			}
			state := str(obj, "correction_state")
			if state != "initial" && state != "followup_exhausted" && state != "revision" {
				return nil, agentError()
			}
			data["plan"], data["retrieval"], data["correction_state"] = planNode["document"], retrieval, state
			provenance["plan_ref"], provenance["retrieval_ref"] = str(obj, "plan_ref"), str(obj, "retrieval_ref")
		} else if role == "reviewer" {
			analystModel := "i_analyst_1"
			if modelStep == "i_reviewer_2" {
				analystModel = "i_analyst_2"
			}
			analyst, err := r.investigationNode(x.ctx, a, "analyst", analystModel, str(obj, "analyst_ref"))
			if err != nil {
				return nil, err
			}
			analystDoc := analyst["document"].(map[string]any)
			retrievalRef := str(analyst["provenance"].(map[string]any), "retrieval_ref")
			if retrievalRef == "" || retrievalRef != str(obj, "retrieval_ref") {
				return nil, agentError()
			}
			retrievalKey := "i_retrieval_1"
			if _, err := r.operationResult(x.ctx, a, "i_retrieval_2", "tool"); err == nil {
				retrievalKey = "i_retrieval_2"
			}
			retrieval, err := r.investigationRetrieval(x.ctx, a, retrievalKey, retrievalRef)
			if err != nil {
				return nil, err
			}
			data["claims"], data["retrieval"] = analystDoc["claims"], retrieval
			provenance["analyst_ref"], provenance["retrieval_ref"] = str(obj, "analyst_ref"), retrievalRef
		} else if role != "planner" {
			return nil, agentError()
		}
		ref, result, err := r.runInvestigationTool(x, a, "investigation_validate_node", p.StepID, data)
		return map[string]any{"tool_ref": ref, "result": result}, err
	}
	return nil, agentError()
}

func (r *Runtime) proposeInvestigationReport(x *activeAttempt, a taskstore.Attempt, p taskstore.StepInfo, obj map[string]any) (any, error) {
	hashed, err := agentHash(mergeResearchBinding(a.Run.SnapshotRef, obj))
	if err != nil || p.StepID != "publisher" || p.InputHash != hashed ||
		!only(obj, "operation", "node_refs", "retrieval_refs", "model_refs", "revision_budget_exhausted") || str(obj, "operation") != "publish" {
		return nil, agentError()
	}
	refs, refsOK := obj["node_refs"].(map[string]any)
	retrievalRefs, retrievalOK := obj["retrieval_refs"].(map[string]any)
	models, modelsOK := obj["model_refs"].([]any)
	revisionExhausted, revisionOK := obj["revision_budget_exhausted"].(bool)
	if !refsOK || !retrievalOK || !modelsOK || !revisionOK || len(models) < 2 || len(models) > 5 || len(retrievalRefs) < 1 || len(retrievalRefs) > 2 {
		return nil, agentError()
	}
	for key := range refs {
		if key != "planner" && key != "analyst" && key != "reviewer" {
			return nil, agentError()
		}
	}
	planner, err := r.investigationNode(x.ctx, a, "planner", "i_planner_1", str(refs, "planner"))
	if err != nil {
		return nil, err
	}
	var analystModel string
	if _, err = r.operationResult(x.ctx, a, "i_analyst_2", "model"); err == nil {
		analystModel = "i_analyst_2"
	} else {
		analystModel = "i_analyst_1"
	}
	analyst, err := r.investigationNode(x.ctx, a, "analyst", analystModel, str(refs, "analyst"))
	if err != nil {
		return nil, err
	}
	analystDoc := analyst["document"].(map[string]any)
	retrievalRef := str(analyst["provenance"].(map[string]any), "retrieval_ref")
	retrievalKey := "i_retrieval_1"
	if len(retrievalRefs) == 2 {
		retrievalKey = "i_retrieval_2"
	}
	if str(retrievalRefs, retrievalKey) != retrievalRef {
		return nil, agentError()
	}
	retrieval, err := r.investigationRetrieval(x.ctx, a, retrievalKey, retrievalRef)
	if err != nil {
		return nil, err
	}
	if retrievalKey == "i_retrieval_2" {
		initialRef := str(retrievalRefs, "i_retrieval_1")
		initial, err := r.investigationRetrieval(x.ctx, a, "i_retrieval_1", initialRef)
		if err != nil {
			return nil, err
		}
		initialRefs, initialOK := initial["read_refs"].([]any)
		recordedRefs, recordedOK := retrieval["initial_read_refs"].([]any)
		if !initialOK || !recordedOK || len(initialRefs) != len(recordedRefs) {
			return nil, agentError()
		}
		for index := range initialRefs {
			if initialRefs[index] != recordedRefs[index] {
				return nil, agentError()
			}
		}
	}
	decisions := []any{}
	unchangedRevision := false
	frozenRaw, err := r.load(x.ctx, a, a.Run.SnapshotRef)
	if err != nil {
		return nil, err
	}
	frozen, err := snapshot.DecodeObject(frozenRaw)
	if err != nil {
		return nil, agentError()
	}
	if reviewerRef := str(refs, "reviewer"); reviewerRef != "" {
		reviewerModel := "i_reviewer_1"
		if _, err = r.operationResult(x.ctx, a, "i_reviewer_2", "model"); err == nil {
			reviewerModel = "i_reviewer_2"
		}
		reviewer, err := r.investigationNode(x.ctx, a, "reviewer", reviewerModel, reviewerRef)
		if err != nil {
			return nil, agentError()
		}
		reviewedAnalystRef := str(reviewer["provenance"].(map[string]any), "analyst_ref")
		if reviewedAnalystRef != str(refs, "analyst") {
			_, anchored := frozen["report_anchor"].(map[string]any)
			if !anchored || !revisionExhausted || analystModel != "i_analyst_2" || reviewerModel != "i_reviewer_1" || retrievalKey != "i_retrieval_1" {
				return nil, agentError()
			}
			previous, err := r.investigationNode(x.ctx, a, "analyst", "i_analyst_1", reviewedAnalystRef)
			if err != nil || !sameInvestigationRevision(previous, analyst, reviewer, str(refs, "planner"), retrievalRef) {
				return nil, agentError()
			}
			unchangedRevision = true
		}
		decisions = reviewer["document"].(map[string]any)["decisions"].([]any)
	}
	rows, err := r.pool.Query(x.ctx, `SELECT logical_key,input_hash,result_ref,completed_at FROM app.operations WHERE run_id=$1 AND kind='model' AND status='completed' AND execution_exited ORDER BY created_at,id`, a.RunID)
	if err != nil {
		return nil, err
	}
	type modelOperation struct {
		key, inputHash, ref string
		completed           *time.Time
	}
	operations := []modelOperation{}
	counts := map[string]int{}
	for rows.Next() {
		var op modelOperation
		if err = rows.Scan(&op.key, &op.inputHash, &op.ref, &op.completed); err != nil {
			rows.Close()
			return nil, err
		}
		if !investigationModelStep.MatchString(op.key) || op.completed == nil {
			rows.Close()
			return nil, agentError()
		}
		operations = append(operations, op)
		counts[op.ref]++
	}
	rows.Close()
	if len(operations) != len(models) {
		return nil, agentError()
	}
	if unchangedRevision && (len(operations) != 4 || operations[0].key != "i_planner_1" ||
		operations[1].key != "i_analyst_1" || operations[2].key != "i_reviewer_1" || operations[3].key != "i_analyst_2") {
		return nil, agentError()
	}
	for _, value := range models {
		ref, ok := value.(string)
		if !ok || counts[ref] < 1 {
			return nil, agentError()
		}
		counts[ref]--
	}
	for _, count := range counts {
		if count != 0 {
			return nil, agentError()
		}
	}
	current, err := r.tasks.Get(x.ctx, a.Run.OwnerID, a.RunID)
	if err != nil || current.ModelBudgetUsed != len(models) {
		return nil, agentError()
	}
	steps := []any{}
	for _, op := range operations {
		steps = append(steps, map[string]any{"step": op.key, "request_hash": op.inputHash, "response_hash": op.ref})
	}
	last := operations[len(operations)-1]
	metadata := map[string]any{"run_id": a.RunID, "input_hash": a.Run.SnapshotRef,
		"workflow_version": investigationWorkflow, "prompt_version": investigationPrompt,
		"model_mode": r.modelMode(), "model": r.cfg.ModelName, "model_calls": len(models), "model_steps": steps,
		"generated_at": last.completed.UTC().Format(time.RFC3339Nano), "node_refs": refs, "retrieval_refs": retrievalRefs}
	_, validated, err := r.runInvestigationTool(x, a, "investigation_validate_candidate", "investigation_validate_candidate", map[string]any{
		"plan": planner["document"], "claims": analystDoc["claims"], "decisions": decisions,
		"retrieval": retrieval, "metadata": metadata, "revision_budget_exhausted": revisionExhausted})
	if err != nil {
		return nil, err
	}
	report, ok := validated["report"].(map[string]any)
	markdown, mdOK := validated["markdown"].(string)
	if !ok || !mdOK || !boundInvestigationReport(report, a.Run) {
		fmt.Fprintln(os.Stderr, "investigation publication rejected: INVESTIGATION_REPORT_BINDING")
		return nil, agentError()
	}
	if !investigationReportMatchesInput(report, frozen) {
		fmt.Fprintln(os.Stderr, "investigation publication rejected: INVESTIGATION_REPORT_ANCHOR")
		return nil, agentError()
	}
	projection := map[string]any{}
	for key, value := range report {
		if key != "content_hash" {
			projection[key] = value
		}
	}
	contentHash, err := agentHash(projection)
	if err != nil || contentHash != str(report, "content_hash") {
		fmt.Fprintln(os.Stderr, "investigation publication rejected: INVESTIGATION_REPORT_HASH")
		return nil, agentError()
	}
	raw, err := json.Marshal(report)
	if err != nil {
		return nil, err
	}
	jsonRef, err := r.save(x.ctx, a, raw, "report_json_candidate")
	if err != nil {
		return nil, err
	}
	mdRef, err := r.save(x.ctx, a, []byte(markdown), "report_markdown_candidate")
	if err != nil {
		return nil, err
	}
	err = r.tasks.StageReport(x.ctx, a.ID, a.Token, taskstore.ReportInput{JSONRef: jsonRef.SHA256,
		MarkdownRef: mdRef.SHA256, SnapshotRef: a.Run.SnapshotRef, Quality: investigationReportQuality(report), ModelRef: last.ref})
	if err != nil {
		fmt.Fprintln(os.Stderr, "investigation publication rejected: INVESTIGATION_STAGE_REPORT")
	}
	return map[string]any{"accepted": err == nil, "report_ref": jsonRef.SHA256, "markdown_ref": mdRef.SHA256}, err
}

// The original reviewer can govern a revision only if the trusted fixed
// effect compiled exactly the same claims from the same plan and retrieval.
func sameInvestigationRevision(previous, latest, reviewer map[string]any, planRef, retrievalRef string) bool {
	priorProvenance, _ := previous["provenance"].(map[string]any)
	latestProvenance, _ := latest["provenance"].(map[string]any)
	reviewProvenance, _ := reviewer["provenance"].(map[string]any)
	if planRef == "" || retrievalRef == "" || str(priorProvenance, "plan_ref") != planRef ||
		str(latestProvenance, "plan_ref") != planRef || str(priorProvenance, "retrieval_ref") != retrievalRef ||
		str(latestProvenance, "retrieval_ref") != retrievalRef || str(reviewProvenance, "retrieval_ref") != retrievalRef {
		return false
	}
	priorDoc, _ := previous["document"].(map[string]any)
	latestDoc, _ := latest["document"].(map[string]any)
	priorResponse, _ := priorDoc["response"].(map[string]any)
	latestResponse, _ := latestDoc["response"].(map[string]any)
	claims, _ := priorDoc["claims"].([]any)
	if str(priorResponse, "action") != "final" || str(latestResponse, "action") != "final" || len(claims) == 0 {
		return false
	}
	priorHash, priorErr := agentHash(claims)
	latestHash, latestErr := agentHash(latestDoc["claims"])
	reviewDoc, _ := reviewer["document"].(map[string]any)
	if priorErr != nil || latestErr != nil || priorHash != latestHash || priorHash != str(reviewDoc, "claims_hash") {
		return false
	}
	decisions, _ := reviewDoc["decisions"].([]any)
	for _, value := range decisions {
		decision, _ := value.(map[string]any)
		if str(decision, "decision") == "revise" {
			return true
		}
	}
	return false
}

func boundInvestigationReport(body map[string]any, run taskstore.Run) bool {
	metadata, ok := body["metadata"].(map[string]any)
	reading, readingOK := body["reading"].(map[string]any)
	if !ok || !readingOK || !investigationRun(run) || str(body, "input_hash") != run.SnapshotRef ||
		str(metadata, "run_id") != run.ID || str(metadata, "workflow_version") != investigationWorkflow ||
		str(metadata, "prompt_version") != investigationPrompt {
		return false
	}
	switch str(body, "schema_version") {
	case "investigation-report.1":
		_, anchored := body["report_anchor"]
		return !anchored && str(reading, "schema_version") == investigationReading
	case "investigation-report.2":
		anchor, valid := body["report_anchor"].(map[string]any)
		question, questionOK := anchoredInvestigationQuestion(body)
		_, indexOK := body["evidence_index"].(map[string]any)
		mode := str(body, "model_mode")
		status := str(question, "status")
		parentID := str(anchor, "parent_run_id")
		_, dateErr := time.Parse(time.DateOnly, str(anchor, "report_period"))
		return valid && questionOK && indexOK && (mode == "mock" || mode == "live") &&
			str(reading, "schema_version") == anchoredInvestigationReading &&
			only(anchor, "parent_run_id", "parent_report_hash", "parent_snapshot_hash", "question_id", "report_period") &&
			agentID.MatchString(parentID) && parentID != run.ID && dateErr == nil &&
			investigationAnchorHash.MatchString(str(anchor, "parent_report_hash")) &&
			investigationAnchorHash.MatchString(str(anchor, "parent_snapshot_hash")) &&
			str(anchor, "question_id") == "cashflow_r03" && str(question, "question_id") == "cashflow_r03" &&
			(status == "answered" || status == "partially_answered" || status == "unresolved")
	default:
		return false
	}
}

func anchoredInvestigationQuestion(report map[string]any) (map[string]any, bool) {
	questions, ok := report["questions"].([]any)
	if !ok || len(questions) != 1 {
		return nil, false
	}
	question, ok := questions[0].(map[string]any)
	return question, ok
}

func investigationReportMatchesInput(report, input map[string]any) bool {
	expected, inputAnchored := input["report_anchor"]
	actual, reportAnchored := report["report_anchor"]
	if !inputAnchored {
		return !reportAnchored && str(report, "schema_version") == "investigation-report.1"
	}
	if !reportAnchored || str(report, "schema_version") != "investigation-report.2" {
		return false
	}
	expectedHash, expectedErr := agentHash(expected)
	actualHash, actualErr := agentHash(actual)
	return expectedErr == nil && actualErr == nil && expectedHash == actualHash
}

func investigationReportQuality(report map[string]any) string {
	if str(report, "status") == "succeeded" {
		if str(report, "schema_version") == "investigation-report.1" {
			return "complete"
		}
		if question, ok := anchoredInvestigationQuestion(report); ok && str(question, "status") == "answered" {
			return "complete"
		}
	}
	return "partial"
}
