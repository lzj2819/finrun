package runtimeapp

// The v2 path accepts artifact references, never candidate prose or executable
// commands. Every referenced model/node/tool must be a completed run operation.
import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"regexp"
	"time"

	"finrun/internal/sandbox"
	"finrun/internal/snapshot"
	"finrun/internal/taskstore"
)

const researchWorkflow = "finrun-research-agent.2.0"
const researchPrompt = "research-nodes.2.0"
const research21Workflow = "finrun-research-agent.2.1"
const research21Prompt = "research-nodes.2.1"
const research22Workflow = "finrun-research-agent.2.2"
const research22Prompt = "research-nodes.2.2"
const research23Workflow = "finrun-research-agent.2.3"
const research23Prompt = "research-nodes.2.3"
const research25Workflow = "finrun-research-agent.2.5"
const research25Prompt = "research-nodes.2.5"
const research24Workflow = "finrun-research-agent.2.4"
const research24Prompt = "research-nodes.2.4"

var researchRoles = []string{"planner", "analyst", "reviewer", "writer"}

// Era 3.1 (ADR-0033): v28 runs insert a fourth pre-writer role — the
// interpreter. Legacy chains keep the historical order.
var research28Roles = []string{"planner", "analyst", "reviewer", "interpreter", "writer"}

func roleIndexOf(roles []string, role string) int {
	for index, name := range roles {
		if role == name {
			return index
		}
	}
	return -1
}

var researchModelStep = regexp.MustCompile(`^r_(planner|analyst|reviewer|interpreter|writer)_[1-3]$`)

func researchRun(run taskstore.Run) bool {
	return run.InputContract == taskstore.HistoryContract && run.PipelineKind == "history_research" && (run.VersionPins.WorkflowVersion == researchWorkflow || run.VersionPins.WorkflowVersion == research21Workflow || run.VersionPins.WorkflowVersion == research22Workflow || run.VersionPins.WorkflowVersion == research23Workflow || run.VersionPins.WorkflowVersion == research24Workflow || run.VersionPins.WorkflowVersion == research25Workflow || run.VersionPins.WorkflowVersion == research26Workflow || run.VersionPins.WorkflowVersion == research27Workflow || run.VersionPins.WorkflowVersion == research28Workflow)
}

func research21Run(run taskstore.Run) bool {
	return researchRun(run) && run.VersionPins.WorkflowVersion == research21Workflow
}

func research22Run(run taskstore.Run) bool {
	return researchRun(run) && run.VersionPins.WorkflowVersion == research22Workflow
}

func research23Run(run taskstore.Run) bool {
	return researchRun(run) && run.VersionPins.WorkflowVersion == research23Workflow
}

func research24Run(run taskstore.Run) bool {
	return researchRun(run) && run.VersionPins.WorkflowVersion == research24Workflow
}

func research25Run(run taskstore.Run) bool {
	return researchRun(run) && run.VersionPins.WorkflowVersion == research25Workflow
}

func researchToolLimit(run taskstore.Run) int {
	if research22Run(run) || research23Run(run) || research24Run(run) || research25Run(run) || research26Run(run) || research27Run(run) || research28Run(run) {
		return 32
	}
	return 4
}

func researchPrefix(run taskstore.Run) string {
	if research28Run(run) {
		return "research28_"
	}
	if research27Run(run) {
		return "research27_"
	}
	if research26Run(run) {
		return "research26_"
	}
	if research25Run(run) {
		return "research25_"
	}
	if research24Run(run) {
		return "research24_"
	}
	if research23Run(run) {
		return "research23_"
	}
	if research22Run(run) {
		return "research22_"
	}
	if research21Run(run) {
		return "research21_"
	}
	return "research_"
}

func researchModelStepForRun(run taskstore.Run, key string) bool {
	if research28Run(run) {
		// Era 3.1 (ADR-0033): v28 runs carry the interpreter step.
		return regexp.MustCompile(`^r_(planner_[12]|(analyst|reviewer)_[1-3]|interpreter_[12])$`).MatchString(key)
	}
	if research21Run(run) || research22Run(run) || research23Run(run) || research24Run(run) || research25Run(run) || research26Run(run) || research27Run(run) {
		return regexp.MustCompile(`^r_(planner_[12]|(analyst|reviewer)_[1-3])$`).MatchString(key)
	}
	return researchModelStep.MatchString(key)
}

func roleIndex(role string) int {
	return roleIndexOf(researchRoles, role)
}

func (r *Runtime) researchNode(ctx context.Context, a taskstore.Attempt, role, ref string) (map[string]any, error) {
	if roleIndex(role) < 0 && roleIndexOf(research28Roles, role) < 0 {
		return nil, agentError()
	}
	var key string
	err := r.pool.QueryRow(ctx, `SELECT logical_key FROM app.operations WHERE run_id=$1 AND kind='tool' AND status='completed' AND execution_exited AND result_ref=$2`, a.RunID, ref).Scan(&key)
	if err != nil || !regexp.MustCompile(`^r_accept_`+role+`_[1-3]$`).MatchString(key) {
		return nil, agentError()
	}
	value, err := r.toolData(ctx, a, ref)
	if err != nil || value["accepted"] != true {
		return nil, agentError()
	}
	provenance, ok := value["provenance"].(map[string]any)
	if !ok || str(provenance, "node") != role || str(provenance, "model_step") != "r_"+key[len("r_accept_"):] {
		return nil, agentError()
	}
	modelRef, err := r.operationResult(ctx, a, str(provenance, "model_step"), "model")
	if err != nil || modelRef != str(provenance, "model_ref") {
		return nil, agentError()
	}
	return value, nil
}

func (r *Runtime) researchDocuments(ctx context.Context, a taskstore.Attempt, refs map[string]any, count int) (map[string]any, map[string]map[string]any, error) {
	return r.researchDocumentsChain(ctx, a, refs, count, researchRoles)
}

// researchDocumentsChain walks the given role chain (v28 runs insert the
// interpreter before the writer, era 3.1 / ADR-0033).
func (r *Runtime) researchDocumentsChain(ctx context.Context, a taskstore.Attempt, refs map[string]any, count int, roles []string) (map[string]any, map[string]map[string]any, error) {
	if len(refs) != count || count > len(roles) {
		return nil, nil, agentError()
	}
	docs := map[string]any{}
	records := map[string]map[string]any{}
	for index, role := range roles[:count] {
		record, err := r.researchNode(ctx, a, role, str(refs, role))
		if err != nil {
			return nil, nil, err
		}
		provenance := record["provenance"].(map[string]any)
		parents, ok := provenance["node_refs"].(map[string]any)
		if !ok || len(parents) != index {
			return nil, nil, agentError()
		}
		for _, parent := range roles[:index] {
			if parents[parent] != refs[parent] {
				return nil, nil, agentError()
			}
		}
		docs[role] = record["document"]
		records[role] = record
	}
	return docs, records, nil
}

func (r *Runtime) researchResults(ctx context.Context, a taskstore.Attempt, refs map[string]any) ([]any, error) {
	if len(refs) > researchToolLimit(a.Run) {
		return nil, agentError()
	}
	var count int
	pattern := `^r_tool_[1-4]$`
	if research22Run(a.Run) || research23Run(a.Run) || research24Run(a.Run) || research25Run(a.Run) || research26Run(a.Run) || research27Run(a.Run) || research28Run(a.Run) {
		pattern = `^r_tool_([1-9]|[12][0-9]|3[0-2])$`
	}
	err := r.pool.QueryRow(ctx, `SELECT count(*) FROM app.operations WHERE run_id=$1 AND kind='tool' AND logical_key ~ $2 AND status='completed' AND execution_exited`, a.RunID, pattern).Scan(&count)
	if err != nil || count != len(refs) {
		return nil, agentError()
	}
	result := []any{}
	for index := 1; index <= len(refs); index++ {
		key := fmt.Sprintf("r_tool_%d", index)
		ref, err := r.operationResult(ctx, a, key, "tool")
		if err != nil || refs[key] != ref {
			return nil, agentError()
		}
		value, err := r.toolData(ctx, a, ref)
		if err != nil {
			return nil, err
		}
		result = append(result, value)
	}
	return result, nil
}

// All v2 effects use fixed entries in the content-addressed history image.
func (r *Runtime) runResearchTool(x *activeAttempt, a taskstore.Attempt, name, key string, data map[string]any) (string, map[string]any, error) {
	if !researchRun(a.Run) {
		return "", nil, agentError()
	}
	raw, err := r.load(x.ctx, a, a.Run.SnapshotRef)
	if err != nil {
		return "", nil, err
	}
	s, err := snapshot.DecodeObject(raw)
	if err != nil {
		return "", nil, err
	}
	data["binding"] = map[string]any{"snapshot_id": a.RunID, "input_hash": a.Run.SnapshotRef}
	version := "research-effect.2.0"
	if research21Run(a.Run) {
		version = "research-effect.2.1"
	}
	if research22Run(a.Run) {
		version = "research-effect.2.2"
	}
	if research25Run(a.Run) {
		version = "research-effect.2.5"
	}
	if research28Run(a.Run) {
		version = "research-effect.2.8"
	} else if research27Run(a.Run) {
		version = "research-effect.2.7"
	} else if research26Run(a.Run) {
		version = "research-effect.2.6"
	} else if research24Run(a.Run) {
		version = "research-effect.2.4"
	}
	if research23Run(a.Run) {
		version = "research-effect.2.3"
	}
	payload := map[string]any{"schema_version": version, "tool_name": name, "call_id": a.RunID + "." + key, "input_hash": a.Run.SnapshotRef, "analysis_input": s, "report_input": data}
	input, err := json.Marshal(payload)
	if err != nil {
		return "", nil, err
	}
	scope := sandbox.Scope{DeploymentID: r.cfg.Deployment, RunID: a.RunID, AttemptID: a.ID, ExecutionID: "t_" + a.ID + "_" + key}
	op, created, err := r.beginOperation(x, a, key, scope.ExecutionID, "tool", snapshot.Digest(input))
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
	execution, toolErr := r.tools.RunScoped(x.ctx, name, input, 30*time.Second, scope)
	serialized, _ := json.Marshal(execution)
	cleanup, done := context.WithTimeout(context.Background(), 5*time.Second)
	defer done()
	ref, err := r.save(cleanup, a, serialized, "research_tool_result")
	if err != nil {
		return "", nil, err
	}
	if toolErr != nil {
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

func (r *Runtime) dispatchResearchTool(x *activeAttempt, a taskstore.Attempt, p taskstore.StepInfo, obj map[string]any) (any, error) {
	expected, err := agentHash(mergeResearchBinding(a.Run.SnapshotRef, obj))
	if err != nil || expected != p.InputHash {
		return nil, agentError()
	}
	switch str(obj, "operation") {
	case "task":
		if !only(obj, "operation", "plan_ref", "index") {
			return nil, agentError()
		}
		num, ok := obj["index"].(json.Number)
		if !ok {
			return nil, agentError()
		}
		index, err := num.Int64()
		if err != nil || index < 0 || index >= int64(researchToolLimit(a.Run)) || p.StepID != fmt.Sprintf("r_tool_%d", index+1) {
			return nil, agentError()
		}
		node, err := r.researchNode(x.ctx, a, "planner", str(obj, "plan_ref"))
		if err != nil {
			return nil, err
		}
		plan, ok := node["document"].(map[string]any)
		if !ok {
			return nil, agentError()
		}
		intents, ok := plan["tool_intents"].([]any)
		if !ok || int(index) >= len(intents) {
			return nil, agentError()
		}
		intent, ok := intents[index].(map[string]any)
		if !ok {
			return nil, agentError()
		}
		name := str(intent, "tool")
		if name != "financial_context" && name != "compare_period_metrics" && name != "analyze_cashflow_quality" && name != "analyze_debt_liquidity" {
			return nil, agentError()
		}
		ref, result, err := r.runResearchTool(x, a, researchPrefix(a.Run)+name, p.StepID, map[string]any{"plan": plan, "index": index})
		return map[string]any{"tool_ref": ref, "result": result}, err
	case "accept":
		if !only(obj, "operation", "node", "model_step", "node_refs", "tool_refs") {
			return nil, agentError()
		}
		role, modelStep := str(obj, "node"), str(obj, "model_step")
		v28 := research28Run(a.Run)
		if (research21Run(a.Run) || research22Run(a.Run) || research23Run(a.Run) || research24Run(a.Run) || research25Run(a.Run) || research26Run(a.Run) || research27Run(a.Run) || v28) && role == "writer" {
			return nil, agentError()
		}
		index := roleIndexOf(research28Roles, role)
		if !v28 {
			index = roleIndex(role)
		}
		if index < 0 || !researchModelStep.MatchString(modelStep) || !regexp.MustCompile(`^r_`+role+`_[1-3]$`).MatchString(modelStep) || p.StepID != "r_accept_"+modelStep[2:] {
			return nil, agentError()
		}
		refs, ok := obj["node_refs"].(map[string]any)
		tools, toolsOK := obj["tool_refs"].(map[string]any)
		if !ok || !toolsOK {
			return nil, agentError()
		}
		docs, _, err := r.researchDocuments(x.ctx, a, refs, index)
		if err != nil {
			return nil, err
		}
		results := []any{}
		if role == "analyst" || role == "reviewer" || (v28 && role == "interpreter") {
			// Era 3.1: the interpreter accept carries the same tool receipts as
			// the reviewer for dispatch-identity binding (ADR-0033).
			results, err = r.researchResults(x.ctx, a, tools)
			if err != nil {
				return nil, err
			}
		} else if len(tools) != 0 {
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
		data := map[string]any{"node": role, "response": response, "documents": docs, "tool_results": results,
			"provenance": map[string]any{"node": role, "model_step": modelStep, "model_ref": modelRef, "node_refs": refs, "tool_refs": tools}}
		if v28 && (role == "reviewer" || role == "interpreter") {
			source, err := r.research28ReviewSource(x, a, modelStep, modelRef, refs, tools)
			if err != nil {
				return nil, err
			}
			data["review_source"] = source
		}
		if research27Run(a.Run) && role == "reviewer" {
			source, err := r.research27ReviewSource(x, a, modelStep, modelRef, refs, tools)
			if err != nil {
				return nil, err
			}
			data["review_source"] = source
		}
		ref, result, err := r.runResearchTool(x, a, researchPrefix(a.Run)+"validate_node", p.StepID, data)
		return map[string]any{"tool_ref": ref, "result": result}, err
	}
	return nil, agentError()
}

func mergeResearchBinding(hash string, obj map[string]any) map[string]any {
	result := map[string]any{"snapshot_hash": hash}
	for key, value := range obj {
		result[key] = value
	}
	return result
}

func (r *Runtime) proposeResearchReport(x *activeAttempt, a taskstore.Attempt, p taskstore.StepInfo, obj map[string]any) (any, error) {
	hashed, err := agentHash(obj)
	if err != nil || p.StepID != "propose" || p.InputHash != hashed || !only(obj, "node_refs", "tool_refs", "model_refs") {
		return nil, agentError()
	}
	refs, ok := obj["node_refs"].(map[string]any)
	tools, toolsOK := obj["tool_refs"].(map[string]any)
	models, modelsOK := obj["model_refs"].([]any)
	v28 := research28Run(a.Run)
	roles := researchRoles
	roleCount := 4
	if v28 {
		// Era 3.1 (ADR-0033): planner/analyst/reviewer/interpreter.
		roles = research28Roles
		roleCount = 4
	} else if research21Run(a.Run) || research22Run(a.Run) || research23Run(a.Run) || research24Run(a.Run) || research25Run(a.Run) || research26Run(a.Run) || research27Run(a.Run) {
		roleCount = 3
	}
	if !ok || !toolsOK || !modelsOK || len(models) < roleCount || len(models) > 7 {
		return nil, agentError()
	}
	docs, records, err := r.researchDocumentsChain(x.ctx, a, refs, roleCount, roles)
	if err != nil {
		return nil, err
	}
	results, err := r.researchResults(x.ctx, a, tools)
	if err != nil {
		return nil, err
	}
	toolBinds := []string{"analyst", "reviewer"}
	if v28 {
		toolBinds = []string{"analyst", "reviewer", "interpreter"}
	}
	for _, role := range toolBinds {
		actual, _ := agentHash(records[role]["provenance"].(map[string]any)["tool_refs"])
		expected, _ := agentHash(tools)
		if actual != expected {
			return nil, agentError()
		}
	}
	rows, err := r.pool.Query(x.ctx, `SELECT result_ref FROM app.operations WHERE run_id=$1 AND kind='model' AND status='completed' AND execution_exited`, a.RunID)
	if err != nil {
		return nil, err
	}
	counts := map[string]int{}
	for rows.Next() {
		var ref string
		if err = rows.Scan(&ref); err != nil {
			rows.Close()
			return nil, err
		}
		counts[ref]++
	}
	err = rows.Err()
	rows.Close()
	if err != nil {
		return nil, err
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
	lastRole := roles[roleCount-1]
	writer := records[lastRole]["provenance"].(map[string]any)
	modelRef := str(writer, "model_ref")
	var generatedAt time.Time
	if err = r.pool.QueryRow(x.ctx, `SELECT completed_at FROM app.operations WHERE run_id=$1 AND logical_key=$2 AND kind='model' AND result_ref=$3 AND execution_exited`, a.RunID, str(writer, "model_step"), modelRef).Scan(&generatedAt); err != nil {
		return nil, err
	}
	meta := map[string]any{"run_id": a.RunID, "workflow_version": a.Run.VersionPins.WorkflowVersion, "prompt_version": a.Run.VersionPins.PromptVersion, "model_mode": r.modelMode(), "model": r.cfg.ModelName, "reviewer_model": reviewerModel(r.cfg), "model_calls": current.ModelBudgetUsed, "generated_at": generatedAt.UTC().Format(time.RFC3339Nano), "node_refs": refs, "tool_refs": tools, "model_refs": models}
	_, validated, err := r.runResearchTool(x, a, researchPrefix(a.Run)+"validate_candidate", "research_validate_candidate", map[string]any{"documents": docs, "tool_results": results, "metadata": meta})
	if err != nil {
		return nil, err
	}
	report, ok := validated["report"].(map[string]any)
	markdown, mdOK := validated["markdown"].(string)
	reportVersion := "history-report.2.0"
	if research21Run(a.Run) {
		reportVersion = "history-report.2.1"
	}
	if research22Run(a.Run) {
		reportVersion = "history-report.2.2"
	}
	if research25Run(a.Run) {
		reportVersion = "history-report.2.5"
	}
	if research28Run(a.Run) {
		reportVersion = "history-report.2.8"
	} else if research27Run(a.Run) {
		reportVersion = "history-report.2.7"
	} else if research26Run(a.Run) {
		reportVersion = "history-report.2.6"
	} else if research24Run(a.Run) {
		reportVersion = "history-report.2.4"
	}
	if research23Run(a.Run) {
		reportVersion = "history-report.2.3"
	}
	if !ok || !mdOK || str(report, "schema_version") != reportVersion {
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
	rules, err := json.Marshal(map[string]any{"schema_version": "history-rule-projection.1.0", "rules": report["rules"], "effective_hash": report["effective_hash"], "signal_hash": report["signal_hash"], "analysis_quality": report["analysis_quality"]})
	if err != nil {
		return nil, err
	}
	err = r.tasks.StageReport(x.ctx, a.ID, a.Token, taskstore.ReportInput{JSONRef: jsonRef.SHA256, MarkdownRef: mdRef.SHA256, SnapshotRef: a.Run.SnapshotRef, Quality: str(report, "quality"), ModelRef: modelRef, HistoryRules: rules, ComparisonBaselineReportID: current.ComparisonBaselineReportID})
	return map[string]any{"accepted": err == nil, "report_ref": jsonRef.SHA256, "markdown_ref": mdRef.SHA256}, err
}

// reviewerModel reports the tier the reviewer role runs on. Separating the
// reviewer from the generator tier (附H #6) breaks the same-model
// generate-and-review loop; empty config keeps all roles on ModelName.
func reviewerModel(cfg Config) string {
	if cfg.ReviewerModel != "" {
		return cfg.ReviewerModel
	}
	return cfg.ModelName
}
