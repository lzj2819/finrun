package runtimeapp

import (
	"context"
	"encoding/json"
	"errors"
	"math"
	"time"

	"finrun/internal/artifacts"
	"finrun/internal/snapshot"
	"finrun/internal/taskapi"
	"finrun/internal/taskstore"
)

type monitorStore struct{ controlStore }

func (s monitorStore) available() bool {
	s.runtime.mu.Lock()
	defer s.runtime.mu.Unlock()
	return s.runtime.cfg.MonitorEnabled && s.runtime.ready
}
func monitorAPIError(e error) error {
	switch {
	case errors.Is(e, taskstore.ErrMonitorLimit):
		return taskapi.ErrMonitorLimit
	case errors.Is(e, taskstore.ErrCheckCooldown):
		return taskapi.ErrMonitorCooldown
	case errors.Is(e, taskstore.ErrMonitorDisabled):
		return taskapi.ErrMonitorPaused
	case errors.Is(e, taskstore.ErrConflict):
		return taskapi.ErrMonitorConflict
	}
	return apiError(e)
}
func apiMonitorVersion(v taskstore.MonitorVersion) taskapi.MonitorVersion {
	status := v.AnalysisStatus
	if status == "" {
		if v.State == "ready" {
			status = "pending_analysis"
		} else {
			status = v.State
		}
	}
	return taskapi.MonitorVersion{ID: v.ID, PeriodEnd: v.PeriodEnd, PeriodSeq: v.PeriodSeq, InputHash: v.EffectiveHash, AnnouncementID: v.AnnouncementIdentity, RevisionID: v.AnnouncementRevision, DataStatus: v.State, AnalysisStatus: status, RunID: v.LatestRunID, ReportRef: v.ReportRef, ReportQuality: v.ReportQuality, ComparisonBaselineReportID: v.ComparisonBaselineReportID, DiscoveredAt: v.DiscoveredAt}
}

func (s monitorStore) project(ctx context.Context, m taskstore.Monitor) (taskapi.Monitor, []taskapi.MonitorVersion, error) {
	versions, e := s.tasks.MonitorVersions(ctx, m.OwnerID, m.ID)
	if e != nil {
		return taskapi.Monitor{}, nil, e
	}
	out := taskapi.Monitor{ID: m.ID, Code: m.CompanyCode, ExchangeHint: m.ExchangeHint, SourceMode: m.SourceMode, Enabled: m.Enabled, RemovedAt: m.RemovedAt, Status: "waiting_baseline", CreatedAt: m.CreatedAt, UpdatedAt: m.UpdatedAt, LastCheckedAt: m.LastCheckedAt, LastSuccessfulCheckAt: m.LastSuccessAt, LastErrorCode: m.LastErrorCode, LastErrorAt: m.LastErrorAt, Checking: m.CurrentCheckID != "", CurrentCheckID: m.CurrentCheckID, NextManualCheckAt: m.NextManualCheckAt, BaselineReportID: m.BaselineReportID, BaselineRunID: m.BaselineReportID}
	list := []taskapi.MonitorVersion{}
	for _, v := range versions {
		row := apiMonitorVersion(v)
		list = append(list, row)
		if v.ID == m.LatestDiscoveredVersionID {
			copy := row
			out.LatestDiscoveredVersion = &copy
			out.Status = row.AnalysisStatus
			if v.LatestRunID != "" {
				run, e := s.tasks.Get(ctx, m.OwnerID, v.LatestRunID)
				if e == nil {
					dto := apiRun(run)
					out.LatestRun = &dto
				}
			}
			if v.State == "ready" && v.FrozenInputRef != "" {
				raw, e := s.files.Get(artifacts.Ref{SHA256: v.FrozenInputRef, Size: v.FrozenInputSize})
				if e == nil {
					if b, e := snapshot.DecodeObject(raw); e == nil {
						snap, _, e := monitorSnapshot(b)
						if e == nil {
							company, _ := snap["company"].(map[string]any)
							out.CompanyName = str(company, "name")
						}
					}
				}
			}
		}
		// The ledger's successful watermark also includes partial reports. The
		// public field represents the complete comparison baseline exclusively.
		if v.ID == m.BaselineVersionID && v.ReportQuality == "complete" {
			copy := row
			out.LatestSuccessfulVersion = &copy
		}
	}
	if m.LastCheckState == "waiting_data" || m.LastCheckState == "revision_unconfirmed" {
		for _, v := range versions {
			if v.ID == m.LastCheckVersionID && (out.LatestDiscoveredVersion == nil || v.PeriodEnd >= out.LatestDiscoveredVersion.PeriodEnd) {
				row := apiMonitorVersion(v)
				out.LatestDiscoveredVersion = &row
				out.Status = m.LastCheckState
				break
			}
		}
	}
	if m.LastErrorCode != "" {
		out.Status = "check_failed"
	}
	if out.Checking {
		out.Status = "checking"
		var pendingCode string
		if err := s.runtime.pool.QueryRow(ctx, `SELECT error_code FROM app.monitor_checks WHERE id=$1 AND monitor_id=$2 AND finished_at IS NULL`, m.CurrentCheckID, m.ID).Scan(&pendingCode); err == nil && pendingCode != "" {
			out.CurrentCheckErrorCode = pendingCode
			out.Status = "checking_recovery"
		}
	}
	if !m.Enabled {
		out.Status = "paused"
	}
	if m.RemovedAt != nil {
		out.Status = "removed"
	}
	return out, list, nil
}

func (s monitorStore) CreateMonitor(ctx context.Context, owner string, in taskapi.MonitorCreateInput) (taskapi.Monitor, bool, error) {
	if !s.available() {
		return taskapi.Monitor{}, false, taskapi.ErrMonitorUnavailable
	}
	seed, e := s.runtime.findMonitorSeed(ctx, owner, in.Code, in.SourceMode, in.ExchangeHint)
	if e != nil {
		return taskapi.Monitor{}, false, monitorAPIError(e)
	}
	monitor, created, e := s.tasks.CreateMonitor(ctx, owner, taskstore.MonitorInput{CompanyCode: in.Code, ExchangeHint: in.ExchangeHint, SourceMode: in.SourceMode, Config: monitorConfig(), RequestKey: in.RequestKey}, seed)
	if e != nil {
		return taskapi.Monitor{}, false, monitorAPIError(e)
	}
	if monitor.Enabled && monitor.RemovedAt == nil && monitor.LastCheckedAt == nil {
		if _, _, e = s.tasks.BeginMonitorCheck(ctx, owner, monitor.ID, "create"); e != nil {
			return taskapi.Monitor{}, false, monitorAPIError(e)
		}
	}
	monitor, e = s.tasks.GetMonitor(ctx, owner, monitor.ID)
	if e != nil {
		return taskapi.Monitor{}, false, monitorAPIError(e)
	}
	dto, _, e := s.project(ctx, monitor)
	return dto, !created, monitorAPIError(e)
}
func (s monitorStore) ListMonitors(ctx context.Context, owner string, removed bool) (taskapi.MonitorList, error) {
	if !s.runtime.cfg.MonitorEnabled {
		return taskapi.MonitorList{}, taskapi.ErrMonitorUnavailable
	}
	monitors, e := s.tasks.ListMonitors(ctx, owner)
	if e != nil {
		return taskapi.MonitorList{}, monitorAPIError(e)
	}
	out := taskapi.MonitorList{Monitors: []taskapi.Monitor{}, CapacityLimit: 10}
	for _, m := range monitors {
		if m.RemovedAt == nil {
			out.CapacityUsed++
		}
		if m.RemovedAt != nil && !removed {
			continue
		}
		dto, _, e := s.project(ctx, m)
		if e != nil {
			return out, monitorAPIError(e)
		}
		out.Monitors = append(out.Monitors, dto)
	}
	return out, nil
}
func (s monitorStore) GetMonitor(ctx context.Context, owner, id string) (taskapi.MonitorDetail, error) {
	if !s.runtime.cfg.MonitorEnabled {
		return taskapi.MonitorDetail{}, taskapi.ErrMonitorUnavailable
	}
	m, e := s.tasks.GetMonitor(ctx, owner, id)
	if e != nil {
		return taskapi.MonitorDetail{}, monitorAPIError(e)
	}
	dto, versions, e := s.project(ctx, m)
	return taskapi.MonitorDetail{Monitor: dto, Versions: versions}, monitorAPIError(e)
}
func (s monitorStore) MonitorEvents(ctx context.Context, owner, id string, after int64, limit int) ([]taskapi.Event, error) {
	events, e := s.tasks.MonitorEvents(ctx, owner, id, after, limit)
	if e != nil {
		return nil, monitorAPIError(e)
	}
	out := []taskapi.Event{}
	for _, item := range events {
		var payload map[string]any
		if json.Unmarshal(item.Payload, &payload) != nil {
			payload = map[string]any{}
		}
		payload["version_id"] = item.VersionID
		payload["run_id"] = item.RunID
		payload["baseline_report_id"] = item.BaselineReportID
		payload["rule_id"] = item.RuleID
		payload["comparison_baseline_report_id"] = item.BaselineReportID
		changes := map[string]string{"rule_added": "added", "rule_persisted": "persisted", "rule_resolved": "resolved", "rule_incomparable": "incomparable"}
		if change := changes[item.Kind]; change != "" {
			payload["change"] = change
		}
		raw, _ := json.Marshal(payload)
		out = append(out, taskapi.Event{Seq: item.ID, Kind: item.Kind, CreatedAt: item.CreatedAt, Payload: raw})
	}
	return out, nil
}
func (s monitorStore) CheckMonitor(ctx context.Context, owner, id string) (taskapi.Monitor, taskapi.MonitorCheck, error) {
	if !s.available() {
		return taskapi.Monitor{}, taskapi.MonitorCheck{}, taskapi.ErrMonitorUnavailable
	}
	check, _, e := s.tasks.BeginMonitorCheck(ctx, owner, id, "manual")
	if errors.Is(e, taskstore.ErrCheckCooldown) {
		m, readErr := s.tasks.GetMonitor(ctx, owner, id)
		if readErr == nil && m.NextManualCheckAt != nil {
			return taskapi.Monitor{}, taskapi.MonitorCheck{}, &taskapi.MonitorCooldownError{NextManualCheckAt: *m.NextManualCheckAt, RetryAfterSeconds: int(math.Max(1, math.Ceil(time.Until(*m.NextManualCheckAt).Seconds())))}
		}
	}
	if e != nil {
		return taskapi.Monitor{}, taskapi.MonitorCheck{}, monitorAPIError(e)
	}
	m, e := s.tasks.GetMonitor(ctx, owner, id)
	if e != nil {
		return taskapi.Monitor{}, taskapi.MonitorCheck{}, monitorAPIError(e)
	}
	dto, _, e := s.project(ctx, m)
	return dto, taskapi.MonitorCheck{ID: check.ID, MonitorID: id, Status: check.Status, CreatedAt: check.StartedAt}, monitorAPIError(e)
}
func (s monitorStore) SetMonitorEnabled(ctx context.Context, owner, id string, enabled bool) (taskapi.Monitor, error) {
	if !s.available() {
		return taskapi.Monitor{}, taskapi.ErrMonitorUnavailable
	}
	m, e := s.tasks.SetMonitorEnabled(ctx, owner, id, enabled)
	if e != nil {
		return taskapi.Monitor{}, monitorAPIError(e)
	}
	dto, _, e := s.project(ctx, m)
	return dto, monitorAPIError(e)
}
func (s monitorStore) RemoveMonitor(ctx context.Context, owner, id string) (taskapi.Monitor, error) {
	if !s.available() {
		return taskapi.Monitor{}, taskapi.ErrMonitorUnavailable
	}
	m, e := s.tasks.RemoveMonitor(ctx, owner, id)
	if e != nil {
		return taskapi.Monitor{}, monitorAPIError(e)
	}
	dto, _, e := s.project(ctx, m)
	return dto, monitorAPIError(e)
}

func (r *Runtime) findMonitorSeed(ctx context.Context, owner, code, mode, hint string) (*taskstore.MonitorSeed, error) {
	rows, e := r.pool.Query(ctx, `SELECT p.run_id,p.json_ref,p.snapshot_ref,p.published_at FROM app.reports p JOIN app.runs r ON r.id=p.run_id WHERE r.deployment=$1 AND r.owner_id=$2 AND r.company_code=$3 AND r.source_mode=$4 AND r.input_contract='legacy' AND r.status='succeeded' AND p.quality='complete' AND r.report_ref=p.json_ref ORDER BY p.published_at DESC`, r.cfg.Deployment, owner, code, mode)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	var best *taskstore.MonitorSeed
	for rows.Next() {
		var runID, reportRef, snapshotRef string
		var published time.Time
		if e = rows.Scan(&runID, &reportRef, &snapshotRef, &published); e != nil {
			return nil, e
		}
		ref, e := r.tasks.Artifact(ctx, owner, runID, reportRef)
		if e != nil {
			return nil, e
		}
		raw, e := r.files.Get(artifacts.Ref{SHA256: ref.SHA256, Size: ref.Size})
		if e != nil {
			return nil, e
		}
		report, e := snapshot.DecodeObject(raw)
		if e != nil {
			return nil, e
		}
		snapRef, e := r.tasks.Artifact(ctx, owner, runID, snapshotRef)
		if e != nil {
			return nil, e
		}
		raw, e = r.files.Get(artifacts.Ref{SHA256: snapRef.SHA256, Size: snapRef.Size})
		if e != nil {
			return nil, e
		}
		snap, e := snapshot.DecodeObject(raw)
		if e != nil {
			return nil, e
		}
		company, _ := snap["company"].(map[string]any)
		if hint != "" && company["exchange"] != hint {
			continue
		}
		if report["input_hash"] != snapshotRef || report["source_mode"] != mode || report["quality"] != "complete" {
			continue
		}
		current, _ := snap["current"].(map[string]any)
		period, _ := current["period"].(map[string]any)
		periodEnd := str(period, "end")
		if best != nil && periodEnd <= best.Version.PeriodEnd {
			continue
		}
		states, scope, e := monitorProjection(report, snap)
		if e != nil {
			continue
		}
		hash, e := monitorHash(snap)
		if e != nil {
			return nil, e
		}
		best = &taskstore.MonitorSeed{ReportRunID: runID, ReportRef: reportRef, Version: taskstore.MonitorObservation{PeriodEnd: periodEnd, AnnouncementIdentity: "seed_" + runID, EffectiveHash: hash, State: "ready"}, RuleStates: states, ComparisonScope: scope}
	}
	return best, rows.Err()
}
