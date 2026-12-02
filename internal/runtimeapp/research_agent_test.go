package runtimeapp

import (
	"encoding/json"
	"strings"
	"testing"
	"time"

	"finrun/internal/taskstore"
	"finrun/internal/worker"
)

func TestResearchVersionAdmissionFlagPreservesPinnedWorkflow(t *testing.T) {
	r := &Runtime{cfg: Config{HistoryWorkerImage: "sha256:" + strings.Repeat("a", 64), ModelName: "deepseek-flash", ModelMode: "mock"}}
	run := taskstore.Run{InputContract: taskstore.HistoryContract, PipelineKind: "history_research"}
	if r.versionsForRun(run).WorkflowVersion != "finrun-history-agent.1.0" {
		t.Fatal("new workflow enabled by default")
	}
	r.cfg.ResearchV2Enabled = true
	pins := r.versionsForRun(run)
	if pins.WorkflowVersion != researchWorkflow || pins.PromptVersion != researchPrompt {
		t.Fatal("explicit admission did not select v2")
	}
	run.VersionPins.WorkflowVersion = "finrun-history-agent.1.0"
	if r.versionsForRun(run).WorkflowVersion != "finrun-history-agent.1.0" {
		t.Fatal("old resume selected new graph")
	}
	run.VersionPins = pins
	r.cfg.ResearchV2Enabled = false
	if r.versionsForRun(run) != pins || !researchRun(run) {
		t.Fatal("flag change invalidated v2 frozen task")
	}
	for _, pipeline := range []string{"history_view", "history_check"} {
		run.PipelineKind = pipeline
		if r.versionsForRun(run).WorkflowVersion == researchWorkflow || researchRun(run) {
			t.Fatal("data-only selected agent graph")
		}
	}
}

func TestPGResearchModelLedgerBudgetAndUnknownOutcome(t *testing.T) {
	testPGResearchLedger(t, false, false)
}

func TestPGResearch21ModelLedgerBudgetAndUnknownOutcome(t *testing.T) {
	testPGResearchLedger(t, true, false)
}

func TestPGResearch22LargeModelLedgerBudgetAndUnknownOutcome(t *testing.T) {
	testPGResearchLedger(t, false, true)
}

func testPGResearchLedger(t *testing.T, v21, v22 bool) {
	testPGResearchLedgerVersion(t, v21, v22, false)
}

func TestPGResearch23LargeModelLedgerBudgetAndUnknownOutcome(t *testing.T) {
	testPGResearchLedgerVersion(t, false, false, true)
}

func TestPGResearch24LargeModelLedgerBudgetAndUnknownOutcome(t *testing.T) {
	testPGResearchLedgerVersion(t, false, false, false, true)
}

func testPGResearchLedgerVersion(t *testing.T, v21, v22, v23 bool, versions24 ...bool) {
	v24 := len(versions24) >= 1 && versions24[0]
	v25 := len(versions24) >= 2 && versions24[1]
	v26 := len(versions24) >= 3 && versions24[2]
	ctx, r, old := regressionRuntime(t)
	var storeErr error
	r.historyFiles, storeErr = r.files.History()
	if storeErr != nil {
		t.Fatal(storeErr)
	}
	if err := r.tasks.FinishAttempt(ctx, old.ID, old.Token, taskstore.ExitProof{ContainerID: "regression-worker-no-container", WorkerExited: true, WorkerRemoved: true, ExitedAt: time.Now().UTC(), ExitCode: 1, ErrorCode: "CONTROLLED_TEST"}, "failed"); err != nil {
		t.Fatal(err)
	}
	_, _, err := r.tasks.SubmitHistory(ctx, old.Run.OwnerID, "research-v2-test", "history_research", taskstore.HistoryRequest{Market: "CN", Code: "600519"})
	if err != nil {
		t.Fatal(err)
	}
	a, err := r.tasks.Claim(ctx)
	if err != nil {
		t.Fatal(err)
	}
	r.cfg.ResearchV2Enabled = true
	r.cfg.ResearchV21Enabled = v21
	r.cfg.ResearchV22Enabled = v22
	r.cfg.ResearchV23Enabled = v23
	r.cfg.ResearchV24Enabled = v24
	r.cfg.ResearchV25Enabled = v25
	r.cfg.ResearchV26Enabled = v26
	r.cfg.HistoryWorkerImage = "sha256:" + strings.Repeat("a", 64)
	r.cfg.ModelName, r.cfg.ModelMode = "deepseek-flash", "mock"
	if err = r.tasks.PinVersions(ctx, a.ID, a.Token, r.versionsForRun(a.Run)); err != nil {
		t.Fatal(err)
	}
	if err = r.tasks.PrepareWorker(ctx, a.ID, a.Token, worker.Name(intent(a)), r.cfg.HistoryWorkerImage); err != nil {
		t.Fatal(err)
	}
	if err = r.tasks.ConfirmWorker(ctx, a.ID, a.Token, "controlled-v2-worker-no-container"); err != nil {
		t.Fatal(err)
	}
	if err = r.tasks.StartAttempt(ctx, a.ID, a.Token, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	r.active.a = a
	parse := func(action string, payload map[string]any) map[string]any {
		t.Helper()
		response := agentRequest(r, a.ID, a.Token, a.Epoch, action, payload)
		if response.Code != 200 {
			t.Fatalf("%s HTTP %d", action, response.Code)
		}
		var value map[string]any
		if json.Unmarshal(response.Body.Bytes(), &value) != nil {
			t.Fatal("invalid response")
		}
		return value
	}
	steps := []string{"r_planner_1", "r_planner_2", "r_analyst_1", "r_reviewer_1", "r_writer_1", "r_writer_2"}
	if v21 || v22 || v23 || v24 || v25 || v26 {
		steps = []string{"r_planner_1", "r_planner_2", "r_analyst_1", "r_reviewer_1", "r_analyst_2", "r_reviewer_2"}
	}
	for index, key := range steps {
		hash := sha256Text(key)
		permit := parse("permit", map[string]any{"step_id": key, "input_hash": hash})
		payload := map[string]any{"step_id": key, "step_token": permit["step_token"], "logical_key": key, "input_hash": hash}
		begun := parse("model_begin", payload)
		if begun["dispatch"] != true {
			t.Fatal("not newly reserved")
		}
		if index == 5 {
			if response := agentRequest(r, a.ID, a.Token, a.Epoch, "model_begin", payload); response.Code != 422 {
				t.Fatal("unknown outcome replay authorized")
			}
		} else {
			response := map[string]any{"model": "controlled", "finish_reason": "stop", "usage": nil, "message": map[string]any{"role": "assistant", "content": "{}"}}
			if v22 || v23 || v24 || v25 || v26 {
				response["message"].(map[string]any)["content"] = strings.Repeat("测", 150*1024)
			}
			saved := parse("model_finish", map[string]any{"step_id": key, "step_token": permit["step_token"], "operation_id": begun["operation_id"], "response": response})
			replay := parse("model_begin", payload)
			if replay["dispatch"] != false || replay["model_ref"] != saved["model_ref"] {
				t.Fatal("completed send was reserved twice")
			}
		}
	}
	key, hash := "r_writer_3", sha256Text("last-send")
	if v21 || v22 || v23 || v24 || v25 || v26 {
		key = "r_reviewer_3"
	}
	permit := parse("permit", map[string]any{"step_id": key, "input_hash": hash})
	payload := map[string]any{"step_id": key, "step_token": permit["step_token"], "logical_key": key, "input_hash": hash}
	// Era 3.1 raises the ceiling to 7 (ADR-0033): the seventh send is admitted...
	seventh := parse("model_begin", payload)
	if seventh["dispatch"] != true {
		t.Fatal("seventh reservation rejected")
	}
	overKey, overHash := "r_analyst_3", sha256Text("over-budget")
	overPermit := parse("permit", map[string]any{"step_id": overKey, "input_hash": overHash})
	if response := agentRequest(r, a.ID, a.Token, a.Epoch, "model_begin", map[string]any{"step_id": overKey, "step_token": overPermit["step_token"], "logical_key": overKey, "input_hash": overHash}); response.Code != 422 {
		t.Fatal("eighth reservation accepted")
	}
	current, err := r.tasks.Get(ctx, a.Run.OwnerID, a.RunID)
	if err != nil || current.ModelBudgetUsed != 7 {
		t.Fatal("global budget did not preserve reservations")
	}
	if _, err := r.researchNode(ctx, a, "planner", strings.Repeat("b", 64)); err == nil {
		t.Fatal("foreign/unrecorded node accepted")
	}
}

func TestResearchModelStepWhitelistHasNoLegacyOrArbitraryKeys(t *testing.T) {
	for _, key := range []string{"r_planner_1", "r_planner_3", "r_analyst_2", "r_reviewer_2", "r_writer_3"} {
		if !researchModelStep.MatchString(key) {
			t.Fatal(key)
		}
	}
	for _, key := range []string{"decide_1", "explain", "r_writer_4", "r_planner_0", "r_accept_planner_1", "bash", "r_tool_1"} {
		if researchModelStep.MatchString(key) {
			t.Fatal(key)
		}
	}
}

func TestPGResearch25LargeModelLedgerBudgetAndUnknownOutcome(t *testing.T) {
	testPGResearchLedgerVersion(t, false, false, false, false, true)
}

func TestPGResearch26LargeModelLedgerBudgetAndUnknownOutcome(t *testing.T) {
	testPGResearchLedgerVersion(t, false, false, false, false, false, true)
}
