package runtimeapp

import (
	"context"
	"encoding/json"
	"strings"
	"time"

	"finrun/internal/artifacts"
	"finrun/internal/history"
	"finrun/internal/snapshot"
	"finrun/internal/taskapi"
	"finrun/internal/taskstore"
)

type companyEntry struct {
	Quick      bool                     `json:"quick,omitempty"`
	Headline   string                   `json:"headline,omitempty"`
	Cashflow   bool                     `json:"cashflow_check,omitempty"`
	Followable bool                     `json:"followable"`
	RunID      string                   `json:"run_id"`
	Kind       string                   `json:"kind"`
	SecurityID string                   `json:"security_id"`
	Exchange   string                   `json:"exchange"`
	Observed   time.Time                `json:"observed_at"`
	InputHash  string                   `json:"input_hash"`
	SourceMode string                   `json:"source_mode"`
	Summary    *taskapi.ResearchSummary `json:"summary,omitempty"`
}

// Select within this company before limiting. Unrelated recent tasks must not
// hide a previously published report or substitute a different exchange.
func (s controlStore) HistoryCompany(ctx context.Context, owner, market, code string) (any, error) {
	if !s.runtime.cfg.HistoryEnabled {
		return nil, taskapi.ErrNotFound
	}
	code, err := history.Normalize(market, code)
	if err != nil {
		return nil, taskapi.ErrInvalidInput
	}
	symbol, exchange := code, ""
	if market == "CN" {
		symbol, exchange, _ = strings.Cut(code, ".")
	}
	rows, err := s.runtime.pool.Query(ctx, `SELECT r.id,r.pipeline_kind,h.security_id,h.exchange,h.observed_at,h.input_hash,r.source_mode,coalesce(r.history_request->>'quick','false')='true'
 FROM app.runs r JOIN app.history_inputs h ON h.run_id=r.id AND h.security_id=r.security_id
 WHERE r.deployment=$1 AND r.owner_id=$2 AND r.input_contract=$3 AND h.market=$4 AND h.code=$5 AND ($6='' OR h.exchange=$6)
 AND r.status='succeeded' AND (r.pipeline_kind='history_view' OR (r.pipeline_kind='history_research' AND r.report_ref<>''))
 ORDER BY h.observed_at DESC,r.created_at DESC,r.id DESC LIMIT 100`, s.runtime.cfg.Deployment, owner, taskstore.HistoryContract, market, symbol, exchange)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	entries := []companyEntry{}
	ids := []string{}
	for rows.Next() {
		var e companyEntry
		if err = rows.Scan(&e.RunID, &e.Kind, &e.SecurityID, &e.Exchange, &e.Observed, &e.InputHash, &e.SourceMode, &e.Quick); err != nil {
			return nil, err
		}
		if e.Kind == "history_research" {
			ids = append(ids, e.RunID)
		}
		entries = append(entries, e)
	}
	if err = rows.Err(); err != nil {
		return nil, err
	}
	if len(ids) > 0 {
		refs, err := s.tasks.HistoryReportRefs(ctx, owner, ids)
		if err != nil {
			return nil, apiError(err)
		}
		best := map[string]int{}
		for i, e := range entries {
			ref, ok := refs[e.RunID]
			if !ok {
				continue
			}
			summary := s.runtime.researchSummaries.get(ref.SHA256)
			if summary == nil {
				if ctx.Err() != nil {
					return nil, ctx.Err()
				}
				raw, err := s.runtime.historyFiles.Get(ref)
				if err != nil {
					continue
				}
				summary = publishedSummary(raw)
				if summary != nil {
					s.runtime.researchSummaries.put(ref.SHA256, *summary)
				}
			}
			entries[i].Summary = summary
			if summary != nil && !summary.Investigation {
				j, seen := best[e.SecurityID]
				if !seen || summary.PeriodEnd > entries[j].Summary.PeriodEnd {
					best[e.SecurityID] = i
				}
			}
		}
		for _, i := range best {
			entry := &entries[i]
			raw, err := s.runtime.historyFiles.Get(refs[entry.RunID])
			if err != nil {
				continue
			}
			if brief, err := buildFinancialBrief(raw); err == nil {
				entry.Headline = brief.Title
				var doc struct {
					Rules []struct {
						ID     string `json:"rule_id"`
						Period string `json:"period_end"`
						State  string `json:"state"`
					} `json:"rules"`
				}
				if json.Unmarshal(raw, &doc) == nil {
					for _, r := range doc.Rules {
						if r.ID == "R-03" && r.Period == brief.Period && r.State == "triggered" {
							entry.Cashflow = true
						}
					}
				}
			}
			if s.runtime.cfg.MonitorEnabled && entry.SourceMode == "online" {
				_, err := s.reportMonitorInput(ctx, owner, entry.RunID)
				entry.Followable = err == nil
			}
		}
	}
	monitors, err := s.tasks.ListHistoryMonitors(ctx, owner, false)
	if err != nil {
		return nil, apiError(err)
	}
	follows := []any{}
	for _, m := range monitors {
		if m.Market == market && m.Code == symbol && (exchange == "" || exchange == m.Exchange) {
			follows = append(follows, publicHistoryMonitor(m))
		}
	}
	return map[string]any{"market": market, "code": code, "entries": entries, "monitors": follows, "monitor_enabled": s.runtime.cfg.MonitorEnabled, "used": len(monitors), "limit": 10}, nil
}

func canFollowReport(run taskstore.Run, in taskstore.HistoryInput, plan history.AnalysisInput, doc map[string]any) bool {
	c := plan.Company
	identity := strings.Join([]string{c.Market, c.Code, c.Exchange, c.SourceID}, ":")
	company, _ := doc["company"].(map[string]any)
	mapping := history.LegacyMappingVersion
	if c.Market == "HK" {
		mapping = history.HKMappingVersion
	}
	return run.Status == "succeeded" && run.SourceMode == "online" && run.ReportRef != "" && run.SnapshotRef != "" &&
		run.ID == in.RunID && run.Market == in.Market && run.CompanyCode == in.Code && run.SecurityID == in.SecurityID &&
		plan.Eligibility.State == "nonfinancial" && c.SourceID != "" && c.Exchange != "" && identity == in.SecurityID &&
		c.Market == in.Market && c.Code == in.Code && c.Exchange == in.Exchange && plan.MappingVersion == mapping &&
		in.MappingVersion == plan.MappingVersion && plan.HistoryHash != "" && plan.HistoryHash == in.InputHash &&
		str(doc, "history_input_hash") == in.InputHash && str(doc, "source_mode") == "online" &&
		str(company, "market") == c.Market && str(company, "code") == c.Code && str(company, "exchange") == c.Exchange && str(company, "source_company_id") == c.SourceID
}

func (s controlStore) followReport(ctx context.Context, owner, id, key string) (any, bool, error) {
	in, err := s.reportMonitorInput(ctx, owner, id)
	if err != nil {
		return nil, false, err
	}
	m, created, err := s.tasks.CreateReportMonitor(ctx, owner, key, id, in.InputHash)
	return publicHistoryMonitor(m), !created, historyMonitorAPIError(err)
}

func (s controlStore) reportMonitorInput(ctx context.Context, owner, id string) (taskstore.HistoryInput, error) {
	run, err := s.researchRun(ctx, owner, id)
	if err != nil {
		return taskstore.HistoryInput{}, err
	}
	if run.Status != "succeeded" || !researchRun(run) || investigationRun(run) {
		return taskstore.HistoryInput{}, taskapi.ErrConflict
	}
	report, err := s.tasks.GetReport(ctx, owner, id)
	if err != nil {
		return taskstore.HistoryInput{}, apiError(err)
	}
	if report.SnapshotRef != run.SnapshotRef || report.JSONRef != run.ReportRef {
		return taskstore.HistoryInput{}, taskapi.ErrConflict
	}
	in, err := s.tasks.HistoryInput(ctx, owner, id)
	if err != nil {
		return taskstore.HistoryInput{}, apiError(err)
	}
	read := func(hash string) ([]byte, error) {
		ref, err := s.tasks.Artifact(ctx, owner, id, hash)
		if err != nil {
			return nil, apiError(err)
		}
		return s.runtime.historyFiles.Get(artifacts.Ref{SHA256: hash, Size: ref.Size})
	}
	raw, err := read(report.JSONRef)
	if err != nil {
		return taskstore.HistoryInput{}, err
	}
	doc, err := snapshot.DecodeObject(raw)
	if err != nil || !boundResearchReport(doc, run) {
		return taskstore.HistoryInput{}, taskapi.ErrConflict
	}
	raw, err = read(report.SnapshotRef)
	if err != nil {
		return taskstore.HistoryInput{}, err
	}
	var plan history.AnalysisInput
	if json.Unmarshal(raw, &plan) != nil || !canFollowReport(run, in, plan, doc) {
		return taskstore.HistoryInput{}, taskapi.ErrConflict
	}
	return in, nil
}

// Resolve display names only from reports this owner can read. The monitor's
// own published version and the comparison baselines remain independent.
func (s controlStore) monitorNames(ctx context.Context, owner string, monitors []taskstore.HistoryMonitor) (map[string]string, error) {
	names := map[string]string{}
	if len(monitors) == 0 {
		return names, nil
	}
	securities := []string{}
	for _, m := range monitors {
		securities = append(securities, m.SecurityID)
	}
	rows, err := s.runtime.pool.Query(ctx, `SELECT DISTINCT ON (r.security_id) r.security_id,r.id
 FROM app.runs r WHERE r.deployment=$1 AND r.owner_id=$2 AND r.security_id=ANY($3)
 AND r.input_contract=$4 AND r.pipeline_kind='history_research' AND r.status='succeeded' AND r.report_ref<>''
 ORDER BY r.security_id,r.created_at DESC,r.id DESC`, s.runtime.cfg.Deployment, owner, securities, taskstore.HistoryContract)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	ids := []string{}
	byID := map[string]string{}
	for rows.Next() {
		var sec, id string
		if err = rows.Scan(&sec, &id); err != nil {
			return nil, err
		}
		ids = append(ids, id)
		byID[id] = sec
	}
	if err = rows.Err(); err != nil {
		return nil, err
	}
	if len(ids) == 0 {
		return names, nil
	}
	refs, err := s.tasks.HistoryReportRefs(ctx, owner, ids)
	if err != nil {
		return nil, err
	}
	for id, ref := range refs {
		summary := s.runtime.researchSummaries.get(ref.SHA256)
		if summary == nil {
			raw, err := s.runtime.historyFiles.Get(ref)
			if err != nil {
				continue
			}
			summary = publishedSummary(raw)
			if summary == nil {
				continue
			}
			s.runtime.researchSummaries.put(ref.SHA256, *summary)
		}
		names[byID[id]] = summary.CompanyName
	}
	return names, nil
}
