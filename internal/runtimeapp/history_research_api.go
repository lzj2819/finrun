package runtimeapp

import (
	"context"
	"encoding/json"
	"finrun/internal/artifacts"
	"finrun/internal/history"
	"finrun/internal/snapshot"
	"finrun/internal/taskapi"
	"finrun/internal/taskstore"
)

func (s controlStore) researchRun(ctx context.Context, owner, id string) (taskstore.Run, error) {
	if !s.runtime.cfg.HistoryEnabled || !s.runtime.cfg.AgentEnabled {
		return taskstore.Run{}, taskapi.ErrNotFound
	}
	run, err := s.tasks.GetHistory(ctx, owner, id)
	if err == nil && run.PipelineKind != "history_research" {
		err = taskstore.ErrNotFound
	}
	return run, apiError(err)
}
func (s controlStore) SubmitHistoryResearch(ctx context.Context, owner string, in taskapi.HistoryResearchSubmit) (taskapi.HistoryQuery, bool, error) {
	if !s.runtime.cfg.HistoryEnabled || !s.runtime.cfg.AgentEnabled {
		return taskapi.HistoryQuery{}, false, taskapi.ErrNotFound
	}
	s.runtime.mu.Lock()
	ready := s.runtime.ready
	s.runtime.mu.Unlock()
	if !ready {
		return taskapi.HistoryQuery{}, false, taskapi.ErrRecoveryNotReady
	}
	request := taskstore.HistoryRequest{Market: in.Market, Code: in.Code, Refresh: in.Refresh, QueryID: in.QueryID, ModelLimit: in.ModelLimit, NewStudy: in.NewStudy}
	if s.runtime.cfg.ResearchV28Enabled && !s.runtime.cfg.HistoryLiveValidation {
		pins := s.runtime.versionsForRun(taskstore.Run{InputContract: taskstore.HistoryContract, PipelineKind: "history_research"})
		request.ReusePins = &pins
	} else if in.ModelLimit != 0 || in.NewStudy {
		return taskapi.HistoryQuery{}, false, taskapi.ErrInvalidInput
	}
	if in.QueryID != "" {
		run, err := s.historyRun(ctx, owner, in.QueryID)
		if err != nil {
			return taskapi.HistoryQuery{}, false, err
		}
		if run.Status != "succeeded" {
			return taskapi.HistoryQuery{}, false, taskapi.ErrConflict
		}
		frozen, err := s.tasks.HistoryInput(ctx, owner, in.QueryID)
		if err != nil {
			return taskapi.HistoryQuery{}, false, apiError(err)
		}
		request.Market = frozen.Market
		request.Code = frozen.Code
		if frozen.Market == "CN" {
			request.Code += "." + frozen.Exchange
		}
	}
	run, created, err := s.tasks.SubmitHistory(ctx, owner, in.RequestKey, "history_research", request)
	return taskapi.HistoryQuery{Run: apiRun(run), Market: run.Market, Pipeline: run.PipelineKind}, !created, apiError(err)
}
func (s controlStore) ListHistoryResearch(ctx context.Context, owner string, limit int) ([]taskapi.HistoryQuery, error) {
	if !s.runtime.cfg.HistoryEnabled {
		return nil, taskapi.ErrNotFound
	}
	rows, err := s.tasks.ListHistory(ctx, owner, "history_research", limit)
	if err != nil {
		return nil, apiError(err)
	}
	out := make([]taskapi.HistoryQuery, len(rows))
	var missing []string
	for i, r := range rows {
		out[i] = taskapi.HistoryQuery{Run: apiRun(r), Market: r.Market, Pipeline: r.PipelineKind}
		if r.Status != "succeeded" || r.ReportRef == "" {
			continue
		}
		out[i].Summary = s.runtime.researchSummaries.get(r.ReportRef)
		if out[i].Summary == nil {
			missing = append(missing, r.ID)
		}
	}
	if len(missing) == 0 {
		return out, nil
	}
	refs, err := s.tasks.HistoryReportRefs(ctx, owner, missing)
	if err != nil {
		return nil, apiError(err)
	}
	for i, r := range rows {
		if ctx.Err() != nil {
			return nil, ctx.Err()
		}
		ref, ok := refs[r.ID]
		if !ok || ref.SHA256 != r.ReportRef {
			continue
		}
		// Unavailable historical artifacts must not hide the rest of the list.
		raw, err := s.runtime.historyFiles.Get(ref)
		if err != nil {
			continue
		}
		if summary := publishedSummary(raw); summary != nil {
			s.runtime.researchSummaries.put(ref.SHA256, *summary)
			out[i].Summary = summary
		}
	}
	return out, nil
}
func (s controlStore) GetHistoryResearch(ctx context.Context, owner, id string) (taskapi.HistoryQuery, error) {
	run, err := s.researchRun(ctx, owner, id)
	if err != nil {
		return taskapi.HistoryQuery{}, err
	}
	out := taskapi.HistoryQuery{Run: apiRun(run), Market: run.Market, Pipeline: run.PipelineKind}
	data := map[string]any{}
	trace, traceErr := s.researchTrace(ctx, run)
	if traceErr != nil {
		return out, traceErr
	}
	data["trace"] = trace
	if request, ok := investigationRequest(run); ok && request.InvestigationParent != nil {
		data["investigation_parent_run_id"] = request.InvestigationParent.RunID
	}
	var plan history.AnalysisInput
	if run.SnapshotRef != "" {
		ref, err := s.tasks.Artifact(ctx, owner, id, run.SnapshotRef)
		if err != nil {
			return out, apiError(err)
		}
		raw, err := s.runtime.historyFiles.Get(artifacts.Ref{SHA256: ref.SHA256, Size: ref.Size})
		if err != nil {
			return out, err
		}
		if investigationRun(run) {
			input, decodeErr := snapshot.DecodeObject(raw)
			identity, identityOK := input["identity"].(map[string]any)
			provenance, provenanceOK := input["provenance"].(map[string]any)
			if decodeErr != nil || !identityOK || !provenanceOK || str(input, "schema_version") != "investigation-canary-input.1" || snapshot.Digest(raw) != run.SnapshotRef {
				return out, taskapi.ErrInvalidInput
			}
			data["company"] = identity
			data["investigation_identity"] = identity
			data["provenance"] = provenance
			data["periods"] = []any{}
			if anchor, _ := input["report_anchor"].(map[string]any); str(anchor, "parent_run_id") != "" {
				data["investigation_parent_run_id"] = str(anchor, "parent_run_id")
			}
		} else {
			if json.Unmarshal(raw, &plan) != nil {
				return out, taskapi.ErrInvalidInput
			}
			display := map[string]bool{}
			for _, end := range plan.DisplayPeriods {
				display[end] = true
			}
			periods := []history.AnalysisPeriod{}
			for _, p := range plan.Periods {
				if display[p.End] {
					periods = append(periods, p)
				}
			}
			data["company"] = plan.Company
			data["mapping_version"] = plan.MappingVersion
			if plan.Company.Market == "HK" && plan.MappingVersion == history.LegacyMappingVersion {
				data["mapping_warning"] = "此版本保留旧来源口径，尚未证实总收入。旧报告原文保留用于追溯；从此版本新建研究时，相关分析按 unknown 处理。"
			}
			data["eligibility"] = plan.Eligibility
			data["periods"] = periods
			data["observed_at"] = plan.ObservedAt
			data["history_input_hash"] = plan.HistoryHash
		}
	}
	var attemptID string
	_ = s.runtime.pool.QueryRow(ctx, `SELECT id,coalesce(exit_proof->>'error_code','') FROM app.attempts WHERE run_id=$1 ORDER BY epoch DESC LIMIT 1`, id).Scan(&attemptID, &out.ErrorCode)
	if run.Status == "succeeded" {
		report, err := s.HistoryResearchReport(ctx, owner, id, "json")
		if err != nil {
			return out, err
		}
		var body any
		if json.Unmarshal(report.Data, &body) != nil {
			return out, taskapi.ErrInvalidInput
		}
		data["report"] = body
		if !investigationRun(run) {
			data["monitor_enabled"] = s.runtime.cfg.MonitorEnabled
			if s.runtime.cfg.MonitorEnabled {
				in, inputErr := s.tasks.HistoryInput(ctx, owner, id)
				doc, _ := body.(map[string]any)
				data["followable"] = inputErr == nil && researchRun(run) && canFollowReport(run, in, plan, doc)
			}
		}
		if brief, err := buildResearchBrief(report.Data, &plan); err == nil {
			s.runtime.addDisclosures(run, brief)
			data["brief"] = brief
		}
	}
	if len(data) > 0 {
		out.Data = data
	}
	return out, nil
}
func (s controlStore) HistoryResearchControl(ctx context.Context, owner, id, action, key string) (taskapi.HistoryQuery, bool, error) {
	run, err := s.researchRun(ctx, owner, id)
	if err != nil {
		return taskapi.HistoryQuery{}, false, err
	}
	if action == "retry" {
		s.runtime.controlCheckMu.Lock()
		defer s.runtime.controlCheckMu.Unlock()
		if err := s.runtime.workersForRun(run).CheckRunQuiescent(ctx, id); err != nil {
			return taskapi.HistoryQuery{}, false, taskapi.ErrRecoveryNotReady
		}
		run, created, err := s.tasks.RetryHistory(ctx, owner, id, key)
		return taskapi.HistoryQuery{Run: apiRun(run), Market: run.Market, Pipeline: run.PipelineKind}, !created, controlAPIError(err)
	}
	out, err := s.controlRun(ctx, owner, id, action, run)
	return taskapi.HistoryQuery{Run: out, Market: run.Market, Pipeline: run.PipelineKind}, false, err
}
func (s controlStore) HistoryResearchEvents(ctx context.Context, owner, id string, after int64, limit int) ([]taskapi.Event, error) {
	if _, err := s.researchRun(ctx, owner, id); err != nil {
		return nil, err
	}
	rows, err := s.tasks.Events(ctx, owner, id, after, limit)
	out := []taskapi.Event{}
	for _, e := range rows {
		out = append(out, taskapi.Event{Seq: e.Seq, Kind: e.Kind, Payload: e.Payload, CreatedAt: e.CreatedAt})
	}
	return out, apiError(err)
}
func (s controlStore) HistoryResearchCheckpoint(ctx context.Context, owner, id string) (any, error) {
	run, err := s.researchRun(ctx, owner, id)
	if err != nil {
		return nil, err
	}
	return s.checkpointRun(ctx, run)
}
func (s controlStore) HistoryResearchReport(ctx context.Context, owner, id, format string) (taskapi.Artifact, error) {
	run, runErr := s.researchRun(ctx, owner, id)
	if runErr != nil {
		return taskapi.Artifact{}, runErr
	}
	report, err := s.tasks.GetReport(ctx, owner, id)
	if err != nil {
		return taskapi.Artifact{}, apiError(err)
	}
	sha := report.JSONRef
	kind := "application/json"
	if format == "markdown" {
		sha = report.MarkdownRef
		kind = "text/markdown; charset=utf-8"
	}
	ref, err := s.tasks.Artifact(ctx, owner, id, sha)
	if err != nil {
		return taskapi.Artifact{}, apiError(err)
	}
	raw, err := s.runtime.historyFiles.Get(artifacts.Ref{SHA256: sha, Size: ref.Size})
	if err != nil {
		return taskapi.Artifact{}, err
	}
	if investigationRun(run) {
		if format != "json" && format != "markdown" && format != "bundle" {
			return taskapi.Artifact{}, taskapi.ErrInvalidInput
		}
		return s.investigationReportArtifact(ctx, owner, run, report, format, raw)
	}
	if format == "markdown" && research28Run(run) {
		parentArtifact, loadErr := s.tasks.Artifact(ctx, owner, id, report.JSONRef)
		if loadErr != nil {
			return taskapi.Artifact{}, apiError(loadErr)
		}
		parentRaw, loadErr := s.runtime.historyFiles.Get(artifacts.Ref{SHA256: report.JSONRef, Size: parentArtifact.Size})
		if loadErr != nil {
			return taskapi.Artifact{}, loadErr
		}
		parent, decodeErr := snapshot.DecodeObject(parentRaw)
		if decodeErr != nil || !boundResearchReport(parent, run) {
			return taskapi.Artifact{}, taskapi.ErrInvalidInput
		}
		if reading, ok := parent["reading"].(map[string]any); ok && (str(reading, "schema_version") == "research-reading.2.0" || str(reading, "schema_version") == "research-reading.3.0" || str(reading, "schema_version") == "research-reading.4.0" || str(reading, "schema_version") == "research-reading.5.0") {
			if _, checkErr := research28Bundle(parent, parentRaw, raw); checkErr != nil {
				return taskapi.Artifact{}, taskapi.ErrInvalidInput
			}
		}
	}
	if format == "bundle" {
		body, decodeErr := snapshot.DecodeObject(raw)
		if decodeErr != nil || !boundResearchReport(body, run) {
			return taskapi.Artifact{}, taskapi.ErrInvalidInput
		}
		mdArtifact, loadErr := s.tasks.Artifact(ctx, owner, id, report.MarkdownRef)
		if loadErr != nil {
			return taskapi.Artifact{}, apiError(loadErr)
		}
		md, loadErr := s.runtime.historyFiles.Get(artifacts.Ref{SHA256: report.MarkdownRef, Size: mdArtifact.Size})
		if loadErr != nil {
			return taskapi.Artifact{}, loadErr
		}
		zipped, zipErr := research28Bundle(body, raw, md)
		if zipErr != nil {
			return taskapi.Artifact{}, taskapi.ErrInvalidInput
		}
		return taskapi.Artifact{ContentType: "application/zip", Data: zipped}, nil
	}
	if format == "brief" || format == "html" || format == "brief_bundle" {
		parent, err := snapshot.DecodeObject(raw)
		if err != nil || !boundResearchReport(parent, run) {
			return taskapi.Artifact{}, taskapi.ErrInvalidInput
		}
		frozen, loadErr := s.runtime.load(ctx, taskstore.Attempt{Run: run, RunID: run.ID}, run.SnapshotRef)
		var plan history.AnalysisInput
		if loadErr != nil || snapshot.Digest(frozen) != run.SnapshotRef || json.Unmarshal(frozen, &plan) != nil {
			return taskapi.Artifact{}, taskapi.ErrInvalidInput
		}
		b, err := buildResearchBrief(raw, &plan)
		if err != nil {
			return taskapi.Artifact{}, taskapi.ErrInvalidInput
		}
		s.runtime.addDisclosures(run, b)
		return b.export(format)
	}
	if format == "json" {
		var body map[string]any
		if json.Unmarshal(raw, &body) != nil || (body["schema_version"] != "history-report.1.0" && body["schema_version"] != "history-report.2.0" && body["schema_version"] != "history-report.2.1" && body["schema_version"] != "history-report.2.2" && body["schema_version"] != "history-report.2.3" && body["schema_version"] != "history-report.2.4" && body["schema_version"] != "history-report.2.5" && body["schema_version"] != "history-report.2.6" && body["schema_version"] != "history-report.2.7" && body["schema_version"] != "history-report.2.8") {
			return taskapi.Artifact{}, taskapi.ErrInvalidInput
		}
		if body["schema_version"] != "history-report.1.0" && !boundResearchReport(body, run) {
			return taskapi.Artifact{}, taskapi.ErrInvalidInput
		}
		body["formal_report"] = true
		body["status"] = "published"
		body["published_at"] = report.PublishedAt
		raw, err = json.Marshal(body)
	}
	return taskapi.Artifact{ContentType: kind, Data: raw}, err
}

func boundResearchReport(body map[string]any, run taskstore.Run) bool {
	meta, ok := body["metadata"].(map[string]any)
	w, p := researchWorkflow, researchPrompt
	v := "history-report.2.0"
	if research21Run(run) {
		w, p, v = research21Workflow, research21Prompt, "history-report.2.1"
	}
	if research22Run(run) {
		w, p, v = research22Workflow, research22Prompt, "history-report.2.2"
	}
	if research23Run(run) {
		w, p, v = research23Workflow, research23Prompt, "history-report.2.3"
	}
	if research24Run(run) {
		w, p, v = research24Workflow, research24Prompt, "history-report.2.4"
	}
	if research28Run(run) {
		w, p, v = research28Workflow, research28Prompt, "history-report.2.8"
		if run.VersionPins.PromptVersion != "" {
			// New admissions use the current era, but immutable reports must bind
			// to the prompt frozen on their own run (for example 3.1 versus 3.2).
			p = run.VersionPins.PromptVersion
		}
	}
	if research27Run(run) {
		w, p, v = research27Workflow, research27Prompt, "history-report.2.7"
	}
	if research26Run(run) {
		w, p, v = research26Workflow, research26Prompt, "history-report.2.6"
	}
	if research25Run(run) {
		w, p, v = research25Workflow, research25Prompt, "history-report.2.5"
	}
	return ok && body["schema_version"] == v && researchRun(run) && body["input_hash"] == run.SnapshotRef && meta["run_id"] == run.ID && meta["workflow_version"] == w && meta["prompt_version"] == p
}
