package runtimeapp

import (
	"bytes"
	"context"
	"encoding/csv"
	"encoding/json"
	"sort"
	"strings"

	"finrun/internal/history"
	"finrun/internal/taskapi"
	"finrun/internal/taskstore"
)

// PublicHistory deliberately excludes Base64 bodies and dependency-only periods.
type publicHistory struct {
	ResearchMatch    *taskapi.Run          `json:"research_match,omitempty"`
	QuickEligibility string                `json:"quick_eligibility,omitempty"`
	DisclosureStatus string                `json:"disclosure_status,omitempty"`
	Quick            *financialBrief       `json:"quick,omitempty"`
	QuickStatus      string                `json:"quick_status,omitempty"`
	Company          history.Security      `json:"company"`
	ObservedAt       string                `json:"observed_at"`
	InputHash        string                `json:"input_hash"`
	MappingVersion   string                `json:"mapping_version"`
	CacheState       string                `json:"cache_state"`
	Quality          string                `json:"quality"`
	QualityChecks    history.QualityChecks `json:"quality_checks"`
	Periods          []history.Period      `json:"periods"`
	Sources          []publicHistorySource `json:"sources"`
}
type publicHistorySource struct {
	ID     string `json:"id"`
	Kind   string `json:"kind"`
	SHA256 string `json:"sha256"`
}

func projectHistory(e *history.Envelope, in taskstore.HistoryInput) publicHistory {
	out := publicHistory{Company: e.Dataset.Company, ObservedAt: e.Dataset.ObservedAt, InputHash: e.InputHash, MappingVersion: e.Dataset.MappingVersion, CacheState: in.CacheState, Quality: e.Quality, Periods: []history.Period{}, Sources: []publicHistorySource{}}
	display := map[string]bool{}
	for _, end := range e.Dataset.DisplayPeriods {
		display[end] = true
	}
	for _, p := range e.Dataset.Periods {
		if display[p.End] {
			out.Periods = append(out.Periods, p)
		}
	}
	out.QualityChecks = history.BalanceChecks(e)
	checks := make([]history.QualityCheck, 0, len(out.Periods))
	for _, check := range out.QualityChecks.Checks {
		if display[check.PeriodEnd] {
			checks = append(checks, check)
		}
	}
	out.QualityChecks.Checks = checks
	for _, s := range e.RawResponses {
		out.Sources = append(out.Sources, publicHistorySource{s.ID, s.Kind, s.SHA256})
	}
	return out
}
func (s controlStore) historyRun(ctx context.Context, owner, id string) (taskstore.Run, error) {
	if !s.runtime.cfg.HistoryEnabled {
		return taskstore.Run{}, taskapi.ErrNotFound
	}
	run, err := s.tasks.GetHistory(ctx, owner, id)
	if err == nil && run.PipelineKind != "history_view" {
		err = taskstore.ErrNotFound
	}
	return run, apiError(err)
}
func (s controlStore) SubmitHistoryQuery(ctx context.Context, owner string, in taskapi.HistorySubmit) (taskapi.HistoryQuery, bool, error) {
	if !s.runtime.cfg.HistoryEnabled {
		return taskapi.HistoryQuery{}, false, taskapi.ErrNotFound
	}
	s.runtime.mu.Lock()
	ready := s.runtime.ready
	s.runtime.mu.Unlock()
	if !ready {
		return taskapi.HistoryQuery{}, false, taskapi.ErrRecoveryNotReady
	}
	if in.Version != "" {
		if _, err := s.tasks.HistoryVersion(ctx, owner, in.Market, in.Code, in.Version); err != nil {
			return taskapi.HistoryQuery{}, false, apiError(err)
		}
	}
	run, created, err := s.tasks.SubmitHistory(ctx, owner, in.RequestKey, "history_view", taskstore.HistoryRequest{Quick: in.Quick, Market: in.Market, Code: in.Code, Refresh: in.Refresh, Version: in.Version})
	return taskapi.HistoryQuery{Run: apiRun(run), Market: run.Market, Pipeline: run.PipelineKind}, !created, apiError(err)
}
func (s controlStore) ListHistoryQueries(ctx context.Context, owner string, limit int) ([]taskapi.HistoryQuery, error) {
	if !s.runtime.cfg.HistoryEnabled {
		return nil, taskapi.ErrNotFound
	}
	rows, err := s.tasks.ListHistory(ctx, owner, "history_view", limit)
	out := []taskapi.HistoryQuery{}
	for _, run := range rows {
		out = append(out, taskapi.HistoryQuery{Run: apiRun(run), Market: run.Market, Pipeline: run.PipelineKind})
	}
	return out, apiError(err)
}
func (s controlStore) GetHistoryQuery(ctx context.Context, owner, id string) (taskapi.HistoryQuery, error) {
	run, err := s.historyRun(ctx, owner, id)
	if err != nil {
		return taskapi.HistoryQuery{}, err
	}
	out := taskapi.HistoryQuery{Run: apiRun(run), Market: run.Market, Pipeline: run.PipelineKind}
	if run.Status == "failed" {
		var code string
		if err := s.runtime.pool.QueryRow(ctx, `SELECT coalesce(exit_proof->>'error_code','') FROM app.attempts WHERE run_id=$1 ORDER BY epoch DESC LIMIT 1`, run.ID).Scan(&code); err == nil {
			out.ErrorCode = publicHistoryFailure(code)
		}
	}
	if run.Status == "succeeded" {
		env, in, err := s.runtime.historyEnvelope(ctx, owner, id)
		if err != nil {
			return out, apiError(err)
		}
		data := projectHistory(env, in)
		if s.runtime.cfg.ResearchV28Enabled && !s.runtime.cfg.HistoryLiveValidation {
			pins := s.runtime.versionsForRun(taskstore.Run{InputContract: taskstore.HistoryContract, PipelineKind: "history_research"})
			if match, e := s.tasks.MatchingResearch(ctx, owner, id, pins); e == nil {
				record := apiRun(match)
				data.ResearchMatch = &record
			}
		}
		if run.Quick() {
			data.QuickStatus = "unverified"
			if in.InputHash == env.InputHash && run.ModelBudgetUsed == 0 && run.ModelBudgetLimit == 0 {
				data.Quick, data.QuickStatus, data.QuickEligibility = s.runtime.quickResult(ctx, run, in)
				if data.Quick != nil {
					data.DisclosureStatus = s.disclosureStatus(run, data.Quick)
				}
			}
		}
		out.Data = data
	}
	return out, nil
}
func (s controlStore) CancelHistoryQuery(ctx context.Context, owner, id string) (taskapi.HistoryQuery, error) {
	if _, err := s.historyRun(ctx, owner, id); err != nil {
		return taskapi.HistoryQuery{}, err
	}
	run, err := s.tasks.RequestCancel(ctx, owner, id)
	if err != nil {
		return taskapi.HistoryQuery{}, controlAPIError(err)
	}
	s.runtime.mu.Lock()
	active := s.runtime.active
	if active != nil && active.a.RunID == id {
		active.cancel()
	}
	s.runtime.mu.Unlock()
	return taskapi.HistoryQuery{Run: apiRun(run), Market: run.Market, Pipeline: run.PipelineKind}, nil
}
func (s controlStore) HistoryVersions(ctx context.Context, owner, market, code string) (any, error) {
	if !s.runtime.cfg.HistoryEnabled {
		return nil, taskapi.ErrNotFound
	}
	rows, err := s.tasks.HistoryVersions(ctx, owner, market, code)
	out := []map[string]any{}
	for _, r := range rows {
		out = append(out, map[string]any{"query_id": r.RunID, "market": r.Market, "code": r.Code, "exchange": r.Exchange, "input_hash": r.InputHash, "observed_at": r.ObservedAt, "mapping_version": r.MappingVersion})
	}
	return out, apiError(err)
}
func (s controlStore) ExportHistoryQuery(ctx context.Context, owner, id, format string) (taskapi.Artifact, error) {
	query, err := s.GetHistoryQuery(ctx, owner, id)
	if err != nil {
		return taskapi.Artifact{}, err
	}
	if query.Run.Status != "succeeded" {
		return taskapi.Artifact{}, taskapi.ErrConflict
	}
	data := query.Data.(publicHistory)
	if format == "html" || format == "brief" || format == "brief_bundle" {
		if data.Quick == nil {
			return taskapi.Artifact{}, taskapi.ErrConflict
		}
		return data.Quick.export(format)
	}
	if format == "json" {
		raw, err := json.Marshal(data)
		return taskapi.Artifact{ContentType: "application/json", Data: raw}, err
	}
	var buf bytes.Buffer
	w := csv.NewWriter(&buf)
	_ = w.Write([]string{"market", "code", "observed_at", "input_hash", "period_end", "report_type", "field", "value_decimal", "currency", "amount_unit", "period_basis", "period_start", "missing_reason", "source_ref", "source_field"})
	keys := []string{}
	for key := range history.FieldTables {
		keys = append(keys, key)
	}
	sort.Strings(keys)
	ptr := func(v *string) string {
		if v == nil {
			return ""
		}
		return *v
	}
	for _, p := range data.Periods {
		for _, key := range keys {
			f := p.Fields[key]
			row := []string{data.Company.Market, data.Company.Code, data.ObservedAt, data.InputHash, p.End, p.ReportType, key, ptr(f.Value), ptr(f.Currency), f.AmountUnit, f.Basis, ptr(f.Start), ptr(f.Missing), ptr(f.SourceRef), ptr(f.SourceField)}
			for i, v := range row {
				if strings.HasPrefix(v, "=") || strings.HasPrefix(v, "+") || strings.HasPrefix(v, "@") || strings.HasPrefix(v, "\t") || strings.HasPrefix(v, "\r") || (i != 7 && strings.HasPrefix(v, "-")) {
					row[i] = "'" + v
				}
			}
			_ = w.Write(row)
		}
	}
	w.Flush()
	return taskapi.Artifact{ContentType: "text/csv; charset=utf-8", Data: buf.Bytes()}, w.Error()
}

// Never send raw provider errors, URLs, credentials or worker stderr to the browser.
func publicHistoryFailure(code string) string {
	switch code {
	case "DATA_PERIOD_MISMATCH", "SOURCE_RESPONSE_TOO_LARGE", "DATA_SCOPE_UNCONFIRMED", "DATA_IDENTITY_MISMATCH", "HISTORY_STORAGE_FULL", "SOURCE_FORMAT_CHANGED",
		"HISTORY_PERIOD_UNCONFIRMED", "DATA_VERSION_AMBIGUOUS", "REVISION_DATA_UNCONFIRMED", "LATEST_DATA_PENDING", "HISTORY_NOT_FOUND",
		"SOURCE_RATE_LIMITED", "SOURCE_ACCESS_DENIED", "SOURCE_TRANSPORT_FAILED", "SOURCE_TIMEOUT":
		return code
	}
	return ""
}
