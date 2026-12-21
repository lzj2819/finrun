package runtimeapp

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"math/big"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"finrun/internal/history"
	"finrun/internal/sandbox"
	"finrun/internal/snapshot"
	"finrun/internal/taskapi"
	"finrun/internal/taskstore"
	"finrun/internal/worker"
	"github.com/moby/moby/client"
)

type cashflowPilotTransport struct {
	upstream http.RoundTripper
	sends    atomic.Int32
}

func (p *cashflowPilotTransport) RoundTrip(request *http.Request) (*http.Response, error) {
	if request.URL.String() != deepSeekCompletions || request.Method != http.MethodPost {
		return nil, errors.New("cashflow pilot provider request rejected")
	}
	if p.sends.Add(1) > 5 {
		p.sends.Add(-1)
		return nil, errors.New("cashflow pilot provider send limit reached")
	}
	return p.upstream.RoundTrip(request)
}

func pilotJSON(t *testing.T, path string, data any) {
	t.Helper()
	raw, err := json.MarshalIndent(data, "", "  ")
	if err == nil {
		err = os.WriteFile(path, append(raw, '\n'), 0600)
	}
	if err != nil {
		t.Fatal(err)
	}
}

// TestReportBoundCashflowPilot consumes verified local public data. The only
// optional outbound model request path is the fixed provider gateway below.
func TestReportBoundCashflowPilot(t *testing.T) {
	envelopePath := os.Getenv("FINRUN_PILOT_HISTORY_ENVELOPE")
	if envelopePath == "" {
		t.Skip("no verified public history analysis envelope configured")
	}
	output := os.Getenv("FINRUN_A1_OUTPUT")
	image, network, cp := os.Getenv("FINRUN_A1_IMAGE"), os.Getenv("FINRUN_A1_NETWORK"), os.Getenv("FINRUN_A1_CP_DSN")
	if output == "" || image == "" || network == "" || cp == "" {
		t.Fatal("isolated cashflow pilot environment incomplete")
	}
	read := func(path string) []byte {
		t.Helper()
		info, err := os.Lstat(path)
		if err != nil || !info.Mode().IsRegular() || info.Size() <= 0 || info.Size() > snapshot.MaxEnvelopeBytes {
			t.Fatal("pilot input missing or oversized")
		}
		raw, err := os.ReadFile(path)
		if err != nil {
			t.Fatal("pilot input unreadable")
		}
		return raw
	}
	rawEnvelope := read(envelopePath)
	envelope, err := history.ValidateAnalysis(rawEnvelope)
	if err != nil {
		t.Fatal("unverified public financial envelope", err)
	}
	analysis, err := history.BuildAnalysis(envelope)
	period := os.Getenv("FINRUN_PILOT_REPORT_PERIOD")
	if err != nil || envelope.History.Dataset.SourceMode != "online" || analysis.Eligibility.State != "nonfinancial" ||
		len(analysis.DisplayPeriods) == 0 || analysis.DisplayPeriods[0] != period {
		t.Fatal("the frozen public data do not qualify for this report period", err)
	}
	analysisJSON, err := json.Marshal(analysis)
	if err != nil {
		t.Fatal(err)
	}
	input, err := decodeHistoryObject(analysisJSON)
	if err != nil {
		t.Fatal(err)
	}
	analysisJSON, err = history.Canonical(input)
	if err != nil {
		t.Fatal(err)
	}
	filing := os.Getenv("FINRUN_PILOT_FILING")
	filingDigest := snapshot.Digest(read(filing))
	if want := os.Getenv("FINRUN_PILOT_FILING_SHA256"); want == "" || want != filingDigest {
		t.Fatal("official filing hash does not match the verified pilot input")
	}
	if err = os.WriteFile(filepath.Join(output, "verified-history-analysis-envelope.json"), rawEnvelope, 0600); err != nil {
		t.Fatal(err)
	}
	pilotJSON(t, filepath.Join(output, "cashflow-input-manifest.json"), map[string]any{
		"envelope_sha256": snapshot.Digest(rawEnvelope), "snapshot_sha256": snapshot.Digest(analysisJSON),
		"filing_sha256": filingDigest, "period_end": period, "company": analysis.Company, "source_mode": "online",
		"source_url": os.Getenv("FINRUN_PILOT_OFFICIAL_URL"),
	})

	ctx, r, old := regressionRuntimeWithin(t, 16*time.Minute)
	check := func(err error) {
		t.Helper()
		if err != nil {
			t.Fatal(err)
		}
	}
	check(r.tasks.FinishAttempt(ctx, old.ID, old.Token, taskstore.ExitProof{ContainerID: "regression-worker-no-container",
		WorkerExited: true, WorkerRemoved: true, ExitedAt: time.Now().UTC(), ExitCode: 1}, "failed"))
	r.active = nil
	engine, err := client.New(client.WithHost(os.Getenv("FINRUN_A1_DOCKER_HOST")))
	check(err)
	defer engine.Close()
	r.historyFiles, err = r.files.History()
	check(err)
	workers, err := worker.New(engine, worker.Config{Image: image, DeploymentID: r.cfg.Deployment, NetworkMode: network, AgentEnabled: true})
	check(err)
	candidateReplay := &pilotCandidateCapture{Client: engine}
	tools, err := sandbox.New(candidateReplay, image)
	check(err)
	r.tools, err = tools.WithHistory(image)
	check(err)
	r.workers, r.historyWorkers = workers, workers
	r.cfg.AgentEnabled, r.cfg.HistoryEnabled, r.cfg.InvestigationEnabled, r.cfg.ResearchV28Enabled = true, true, true, true
	r.cfg.WorkerImage, r.cfg.HistoryWorkerImage, r.cfg.ToolImage = image, image, image
	r.cfg.ModelMode, r.cfg.ModelName, r.cfg.ModelKey, r.cfg.CheckpointDSN = "mock", "deepseek-flash", "controlled-not-real-key", cp
	r.cfg.ModelGatewayEnabled = true
	r.ready = true
	listener, err := net.Listen("tcp", "0.0.0.0:0")
	check(err)
	port := listener.Addr().(*net.TCPAddr).Port
	r.cfg.WorkerURL = fmt.Sprintf("http://host.docker.internal:%d", port)
	r.cfg.Origin = fmt.Sprintf("http://127.0.0.1:%d", port)
	handler, err := r.Handler(ctx)
	if err != nil {
		listener.Close()
		t.Fatal(err)
	}
	server := httptest.NewUnstartedServer(handler)
	server.Listener.Close()
	server.Listener = listener
	server.Start()
	defer server.Close()
	execute := func(a taskstore.Attempt) {
		t.Helper()
		runCtx, cancel := context.WithCancel(ctx)
		defer cancel()
		x := &activeAttempt{a: a, ctx: runCtx, cancel: cancel}
		r.active = x
		r.wg.Add(1)
		r.execute(x)
	}
	owner := old.Run.OwnerID
	code := analysis.Company.Code
	if analysis.Company.Market == "CN" {
		code += "." + analysis.Company.Exchange
	}
	parent, _, err := r.tasks.SubmitHistory(ctx, owner, "cashflow-pilot-parent", "history_research",
		taskstore.HistoryRequest{Market: analysis.Company.Market, Code: code})
	check(err)
	attempt, err := r.tasks.Claim(ctx)
	check(err)
	if attempt.RunID != parent.ID {
		t.Fatal("unexpected parent claim")
	}
	envelopeRef, err := r.save(ctx, attempt, rawEnvelope, "verified_public_analysis_envelope")
	check(err)
	ref, err := r.save(ctx, attempt, analysisJSON, "verified_public_analysis_input")
	check(err)
	check(r.tasks.FreezeSnapshot(ctx, attempt.ID, attempt.Token, ref.SHA256))
	token := attempt.Token
	attempt, err = r.tasks.Authorize(ctx, attempt.ID, token)
	check(err)
	attempt.Token = token
	execute(attempt)
	store := controlStore{apiStore: apiStore{tasks: r.tasks, files: r.files}, runtime: r}
	parent, err = r.tasks.Get(ctx, owner, parent.ID)
	check(err)
	requirePilotSuccess(t, ctx, r, parent)
	parentReport, err := store.HistoryResearchReport(ctx, owner, parent.ID, "json")
	check(err)
	parentPath := filepath.Join(output, "cashflow-parent-report.json")
	check(os.WriteFile(parentPath, parentReport.Data, 0600))
	body, err := snapshot.DecodeObject(parentReport.Data)
	check(err)
	published, err := r.tasks.GetReport(ctx, owner, parent.ID)
	check(err)
	facts := investigationParentFacts(parent, published, body)
	if facts.permission.Status != "ready" || facts.permission.ReportPeriod != period || parent.SourceMode != "online" {
		t.Fatalf("official inputs do not produce a matching R-03: %s", facts.permission.Reason)
	}
	for field, env := range map[string]string{"net_profit": "FINRUN_PILOT_NET_PROFIT", "operating_cash_flow": "FINRUN_PILOT_CASHFLOW"} {
		fact := facts.metrics[field].(map[string]any)
		amount, ok := new(big.Rat).SetString(str(fact, "value_decimal"))
		expected, expectedOK := new(big.Rat).SetString(os.Getenv(env))
		if !ok || !expectedOK || amount.Cmp(expected) != 0 || str(fact, "currency") != os.Getenv("FINRUN_PILOT_CURRENCY") {
			t.Fatalf("official filing no longer agrees with frozen %s", field)
		}
	}
	r.cfg.InvestigationEvidenceDir = filepath.Join(output, "registry")
	check(os.Mkdir(r.cfg.InvestigationEvidenceDir, 0700))
	if os.Getenv("FINRUN_PILOT_AUTO_PREPARE") == "1" {
		exercisePilotOfficialPreparation(t, ctx, r, store, parent, envelopeRef.SHA256, output, filing, filingDigest)
	} else {
		script, err := filepath.Abs("../../scripts/prepare_report_investigation_evidence.py")
		check(err)
		args := []string{script, "--report", parentPath, "--official-url", os.Getenv("FINRUN_PILOT_OFFICIAL_URL"),
			"--filing-period", period, "--output-dir", r.cfg.InvestigationEvidenceDir}
		if os.Getenv("FINRUN_PILOT_FILING_KIND") == "pdf" {
			args = append(args, "--pdf", filing, "--page-start", os.Getenv("FINRUN_PILOT_PAGE_START"), "--page-end", os.Getenv("FINRUN_PILOT_PAGE_END"))
		} else {
			args = append(args, "--sec-html", filing)
		}
		prepare := exec.CommandContext(ctx, os.Getenv("FINRUN_PILOT_PYTHON"), args...)
		for _, entry := range os.Environ() {
			if !strings.HasPrefix(entry, "FINRUN_PILOT_MODEL_") && !strings.HasPrefix(entry, "DEEPSEEK_") {
				prepare.Env = append(prepare.Env, entry)
			}
		}
		prepared, err := prepare.CombinedOutput()
		check(os.WriteFile(filepath.Join(output, "official-evidence-preparation.log"), prepared, 0600))
		check(err)
	}

	runInvestigation := func(mode string) (taskstore.Run, map[string]any) {
		t.Helper()
		start, availability, err := store.StartInvestigation(ctx, owner, parent.ID, taskapi.InvestigationSubmit{
			QuestionID: taskapi.CashflowInvestigationQuestion, RequestKey: "cashflow-pilot-" + mode})
		if err != nil || !start.Created || start.RunID == "" {
			t.Fatalf("could not admit the %s investigation: %+v, %v", mode, availability, err)
		}
		attempt, err := r.tasks.Claim(ctx)
		check(err)
		if attempt.RunID != start.RunID || attempt.Run.ModelBudgetLimit != 5 {
			t.Fatal("investigation claim or send budget mismatch")
		}
		captured := candidateReplay.watch(r.cfg.Deployment, attempt.RunID, attempt.ID)
		execute(attempt)
		auditCtx, cancelAudit := context.WithTimeout(context.Background(), 10*time.Second)
		defer cancelAudit()
		current, err := store.researchRun(auditCtx, owner, start.RunID)
		check(err)
		var exitCode string
		_ = r.pool.QueryRow(auditCtx, `SELECT coalesce(exit_proof->>'error_code','') FROM app.attempts WHERE run_id=$1 ORDER BY epoch DESC LIMIT 1`, current.ID).Scan(&exitCode)
		status := map[string]any{
			"run_id": current.ID, "parent_run_id": parent.ID, "attempt_id": attempt.ID, "source_mode": current.SourceMode, "status": current.Status,
			"model_sends_reserved": current.ModelBudgetUsed, "model_send_limit": current.ModelBudgetLimit, "terminal_error": exitCode,
			"report_ref": current.ReportRef, "snapshot_ref": current.SnapshotRef,
		}
		trace, traceErr := store.researchTrace(auditCtx, current)
		savePilotTerminalEvidence(t, output, mode, status, trace, traceErr)
		replay := savePilotCandidateReplay(t, auditCtx, r, current, attempt.ID, output, mode, captured.bytes(),
			filingDigest, os.Getenv("FINRUN_PILOT_OFFICIAL_URL"), r.cfg.ModelKey)
		check(workers.CheckRunQuiescent(ctx, current.ID))
		requirePilotSuccess(t, ctx, r, current)
		if traceErr != nil {
			t.Fatal("could not export the owner-scoped execution trace")
		}
		if replay.Status != "captured" || replay.ReportContentSHA == "" || replay.MarkdownSHA == "" {
			t.Fatalf("could not retain public candidate replay evidence: %s", replay.Status)
		}
		var reportContent map[string]any
		for _, item := range []struct{ format, extension string }{{"json", "json"}, {"markdown", "md"}, {"bundle", "zip"}} {
			report, err := store.HistoryResearchReport(ctx, owner, current.ID, item.format)
			check(err)
			check(os.WriteFile(filepath.Join(output, "cashflow-"+mode+"-report."+item.extension), report.Data, 0600))
			if item.format == "json" {
				content, err := snapshot.DecodeObject(report.Data)
				check(err)
				reportContent = content
				anchor, _ := content["report_anchor"].(map[string]any)
				if content["formal_report"] != true || str(content, "model_mode") != mode || current.SourceMode != "online" ||
					str(anchor, "parent_run_id") != parent.ID || str(anchor, "parent_report_hash") != parent.ReportRef ||
					str(anchor, "parent_snapshot_hash") != parent.SnapshotRef || str(anchor, "report_period") != period {
					t.Fatal("official report lost its mode, provenance or parent binding")
				}
			}
		}
		return current, reportContent
	}
	mockRun, mockReport := runInvestigation("mock")
	if mockRun.ModelBudgetUsed < 2 || mockRun.ModelBudgetUsed > 5 {
		t.Fatal("Mock evidence flow did not complete within its send budget")
	}
	ledger := os.Getenv("FINRUN_PILOT_LIVE_LEDGER")
	expectedPageText, expectedText := os.Getenv("FINRUN_PILOT_EXPECTED_CHANGE_PAGE"), os.Getenv("FINRUN_PILOT_EXPECTED_CHANGE_TEXT")
	expectPartial := os.Getenv("FINRUN_PILOT_EXPECT_PARTIAL") == "1"
	if ledger != "" || expectedPageText != "" || expectedText != "" || expectPartial {
		expectedPage, _ := strconv.Atoi(expectedPageText)
		audit := auditPilotMockEvidence(mockReport, filingDigest, period, os.Getenv("FINRUN_PILOT_OFFICIAL_URL"), expectedPage, expectedText, expectPartial)
		pilotJSON(t, filepath.Join(output, "cashflow-mock-evidence-gate.json"), audit)
		if audit.Reason != "" {
			t.Fatalf("Mock evidence gate rejected the pilot: %s", audit.Reason)
		}
	}
	if ledger != "" {
		model := os.Getenv("FINRUN_PILOT_MODEL_NAME")
		if !validPilotModelPreflight(os.Getenv("FINRUN_PILOT_MODEL_PREFLIGHT"), image, model) {
			t.Fatal("live pilot requires successful offline construction in the pinned worker image")
		}
		key := os.Getenv("FINRUN_PILOT_MODEL_KEY")
		if key == "" || model == "" {
			t.Fatal("explicit live pilot has no model configuration")
		}
		receipt, err := os.OpenFile(ledger, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
		if err != nil {
			t.Fatal("live pilot dispatch receipt exists or is unavailable")
		}
		_, err = fmt.Fprintf(receipt, "parent_run_id=%s\nparent_snapshot_hash=%s\nfiling_sha256=%s\nlimit=5\n", parent.ID, parent.SnapshotRef, filingDigest)
		check(err)
		check(receipt.Sync())
		check(receipt.Close())
		transport := &cashflowPilotTransport{upstream: http.DefaultTransport}
		previous := gatewayHTTPClient
		gatewayHTTPClient = &http.Client{Transport: transport, Timeout: previous.Timeout,
			CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
		defer func() {
			gatewayHTTPClient = previous
			pilotJSON(t, filepath.Join(output, "cashflow-live-dispatch.json"), map[string]any{
				"provider_https_attempts": transport.sends.Load(), "provider": deepSeekCompletions,
			})
		}()
		r.cfg.ModelMode, r.cfg.ModelName, r.cfg.ModelKey = "live", model, key
		runInvestigation("live")
	}
}

func savePilotTerminalEvidence(t *testing.T, output, mode string, status, trace map[string]any, traceErr error) {
	t.Helper()
	status["trace_status"] = "saved"
	if traceErr != nil {
		status["trace_status"] = "unavailable"
		trace = map[string]any{"run_id": status["run_id"], "status": "unavailable", "reason": "LEDGER_TRACE_UNAVAILABLE"}
	} else {
		status["model_operations"] = trace["model_operations"]
	}
	pilotJSON(t, filepath.Join(output, "cashflow-"+mode+"-trace.json"), trace)
	pilotJSON(t, filepath.Join(output, "cashflow-"+mode+"-status.json"), status)
}

func validPilotModelPreflight(raw, image, model string) bool {
	var result struct {
		Image         string `json:"image"`
		Model         string `json:"model"`
		Gateway       bool   `json:"gateway"`
		RequestBytes  int    `json:"request_bytes"`
		ResponseBytes int    `json:"response_bytes"`
	}
	return image != "" && model != "" && json.Unmarshal([]byte(raw), &result) == nil &&
		result.Image == image && result.Model == model && result.Gateway &&
		result.RequestBytes == gatewayRequestLimit && result.ResponseBytes == gatewayResponseLimit
}

func TestPilotLiveModelRequiresMatchingOfflinePreflight(t *testing.T) {
	const good = `{"image":"pinned-image","model":"deepseek-flash","gateway":true,"request_bytes":524288,"response_bytes":2097152}`
	if !validPilotModelPreflight(good, "pinned-image", "deepseek-flash") {
		t.Fatal("matching protocol15 preflight was rejected")
	}
	for _, raw := range []string{"", strings.Replace(good, "pinned-image", "another-image", 1),
		strings.Replace(good, "deepseek-flash", "other", 1), strings.Replace(good, "true", "false", 1),
		strings.Replace(good, "524288", "12582912", 1)} {
		if validPilotModelPreflight(raw, "pinned-image", "deepseek-flash") {
			t.Fatal("live gate accepted missing or incompatible model preflight")
		}
	}
}

type pilotMockEvidenceAudit struct {
	Result             string `json:"result"`
	Reason             string `json:"reason,omitempty"`
	ExpectedPage       int    `json:"expected_change_page"`
	ExpectedText       string `json:"expected_change_text"`
	ExpectPartial      bool   `json:"expect_partial"`
	MockQuestionStatus string `json:"mock_question_status"`
	MatchedChangeRef   string `json:"matched_change_ref,omitempty"`
}

// Mock verifies execution and routing to an operator-verified passage. Its
// generated prose alone is not evidence of research quality.
func auditPilotMockEvidence(report map[string]any, digest, period, officialURL string, page int, expected string, expectPartial bool) pilotMockEvidenceAudit {
	audit := pilotMockEvidenceAudit{Result: "fail", ExpectedPage: page, ExpectedText: expected, ExpectPartial: expectPartial}
	if page <= 0 || strings.TrimSpace(expected) == "" || officialURL == "" || digest == "" || period == "" {
		audit.Reason = "EXPECTED_CHANGE_EVIDENCE_NOT_CONFIGURED"
		return audit
	}
	question, _ := anchoredInvestigationQuestion(report)
	audit.MockQuestionStatus = str(question, "status")
	coverage, _ := question["coverage"].(map[string]any)
	if coverage["cashflow_change"] != true || (expectPartial && (audit.MockQuestionStatus != "partially_answered" || coverage["profit_divergence"] != false)) {
		audit.Reason = "MOCK_QUESTION_COVERAGE_MISMATCH"
		return audit
	}
	ledger, _ := report["tool_ledger"].(map[string]any)
	log, _ := ledger["log"].([]any)
	read := map[string]bool{}
	for _, item := range log {
		entry, _ := item.(map[string]any)
		status := str(entry, "status")
		if str(entry, "document_sha256") != digest || str(entry, "operation") != "read_context" || (status != "read" && status != "cache_hit") {
			continue
		}
		blocks, _ := entry["block_ids"].([]any)
		for _, block := range blocks {
			if id, ok := block.(string); ok {
				read[digest+":"+id] = true
			}
		}
	}
	index, _ := report["evidence_index"].(map[string]any)
	claims, _ := report["claims"].([]any)
	for _, item := range claims {
		claim, _ := item.(map[string]any)
		if str(claim, "claim_type") != "company_explanation" || str(claim, "question_id") != taskapi.CashflowInvestigationQuestion || str(claim, "answered_aspect") != "cashflow_change" {
			continue
		}
		refs, _ := claim["evidence_refs"].([]any)
		for _, item := range refs {
			ref, _ := item.(string)
			entry, _ := index[ref].(map[string]any)
			if read[ref] && ref == digest+":"+str(entry, "locator") &&
				strings.HasPrefix(str(entry, "locator"), fmt.Sprintf("/page[%d]/", page)) &&
				fmt.Sprint(entry["page_number"]) == strconv.Itoa(page) && str(entry, "report_period") == period &&
				str(entry, "official_url") == officialURL && str(entry, "extraction_method") == "native" &&
				str(entry, "quality_status") == "native" && strings.Contains(str(entry, "source_text"), expected) {
				audit.Result, audit.MatchedChangeRef = "pass", ref
				return audit
			}
		}
	}
	audit.Reason = "EXPECTED_NATIVE_CHANGE_EVIDENCE_NOT_USED"
	return audit
}

func TestPilotMockEvidenceGateRequiresCitedOfficialPassage(t *testing.T) {
	digest, period := strings.Repeat("a", 64), "2026-09-30"
	officialURL := "https://example.invalid/filing.pdf"
	const expected = "收款攻坚"
	cases := []struct {
		name       string
		citedPage  int
		url        string
		native     string
		text       string
		read       bool
		unresolved bool
		pass       bool
	}{
		{"verified partial", 4, officialURL, "native", expected, true, true, true},
		{"p4 read but p22 cited", 22, officialURL, "native", expected, true, true, false},
		{"p4 cited without read", 4, officialURL, "native", expected, false, true, false},
		{"different filing URL", 4, "https://example.invalid/other.pdf", "native", expected, true, true, false},
		{"OCR text", 4, officialURL, "ocr", expected, true, true, false},
		{"different text", 4, officialURL, "native", "无相关原因", true, true, false},
		{"unsupported full coverage", 4, officialURL, "native", expected, true, false, false},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			id := fmt.Sprintf("/page[%d]/block[1]", tc.citedPage)
			ref := digest + ":" + id
			reads := []any{}
			if tc.read {
				reads = append(reads, map[string]any{"operation": "read_context", "status": "read", "document_sha256": digest,
					"block_ids": []any{"/page[4]/block[1]", id}})
			}
			report := map[string]any{
				"questions": []any{map[string]any{"status": "partially_answered",
					"coverage": map[string]any{"cashflow_change": true, "profit_divergence": !tc.unresolved}}},
				"claims": []any{map[string]any{"question_id": taskapi.CashflowInvestigationQuestion, "answered_aspect": "cashflow_change",
					"claim_type": "company_explanation", "evidence_refs": []any{ref}}},
				"evidence_index": map[string]any{ref: map[string]any{"locator": id, "page_number": tc.citedPage, "report_period": period,
					"official_url": tc.url, "extraction_method": tc.native, "quality_status": tc.native, "source_text": tc.text}},
				"tool_ledger": map[string]any{"log": reads},
			}
			audit := auditPilotMockEvidence(report, digest, period, officialURL, 4, expected, true)
			if (audit.Result == "pass" && audit.MatchedChangeRef == ref) != tc.pass {
				t.Fatalf("unexpected audit: %+v", audit)
			}
		})
	}
}

func requirePilotSuccess(t *testing.T, ctx context.Context, r *Runtime, run taskstore.Run) {
	t.Helper()
	if run.Status != "succeeded" {
		var code string
		_ = r.pool.QueryRow(ctx, `SELECT coalesce(exit_proof->>'error_code','') FROM app.attempts WHERE run_id=$1 ORDER BY epoch DESC LIMIT 1`, run.ID).Scan(&code)
		t.Fatalf("pilot run %s failed: status=%s error=%s sends=%d", run.ID, run.Status, code, run.ModelBudgetUsed)
	}
}
