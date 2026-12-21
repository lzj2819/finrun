package runtimeapp

import (
	"context"
	"encoding/json"
	"errors"
	"os"
	"time"
	_ "time/tzdata"

	"finrun/internal/artifacts"
	"finrun/internal/dataapi"
	"finrun/internal/snapshot"
	"finrun/internal/taskstore"
)

func monitorConfig() taskstore.MonitorConfig {
	return taskstore.MonitorConfig{WorkflowVersion: "finrun-agent-0.1.0", RulesVersion: "demo-0.1.0", AnalysisVersion: taskstore.MonitorAnalysisVersion}
}

func nextMonitorSchedule(now time.Time) time.Time {
	loc, e := time.LoadLocation("Asia/Shanghai")
	if e != nil {
		panic("embedded Shanghai timezone missing")
	}
	local := now.In(loc)
	next := time.Date(local.Year(), local.Month(), local.Day(), 9, 0, 0, 0, loc)
	if !next.After(now) {
		next = next.AddDate(0, 0, 1)
	}
	return next.UTC()
}

// One controller-owned loop serializes source checks. Browser reads never
// trigger checks; all admission, cooldown and publication facts live in PG.
func (r *Runtime) monitorLoop(ctx context.Context) {
	if r.cfg.HistoryEnabled {
		if err := r.tasks.QueueLegacyMonitorMigrations(ctx); err != nil {
			select {
			case r.fatal <- err:
			case <-ctx.Done():
			}
			return
		}
	} else {
		r.scheduleMonitors(ctx, "startup")
	}
	if r.cfg.HistoryEnabled {
		_ = r.tasks.ScheduleHistoryMonitors(ctx, "startup")
		r.collectHistoryGarbage(ctx)
		_ = r.tasks.ReconcileHistoryMonitorStaleness(ctx)
		_, _ = r.tasks.ReconcileUsageLedgers(ctx)
	}
	next := nextMonitorSchedule(time.Now())
	tick := time.NewTicker(time.Second)
	defer tick.Stop()
	retry := map[string]time.Time{}
	for {
		checks, e := r.tasks.ListOpenChecks(ctx)
		if e == nil {
			for _, check := range checks {
				if ctx.Err() != nil {
					return
				}
				if time.Now().Before(retry[check.ID]) {
					continue
				}
				if e = r.processMonitorCheck(ctx, check); e != nil {
					journal, finish := context.WithTimeout(context.Background(), 2*time.Second)
					_ = r.tasks.SetCheckReceipt(journal, check.ID, taskstore.MonitorCheckReceipt{ErrorCode: "MONITOR_RECOVERY_PENDING"})
					finish()
					retry[check.ID] = time.Now().Add(15 * time.Second)
				} else {
					delete(retry, check.ID)
				}
			}
		}
		if ctx.Err() != nil {
			return
		}
		if !r.cfg.HistoryEnabled {
			r.admitMonitorVersions(ctx)
		}
		r.processHistoryMigrations(ctx)
		r.processHistoryMonitoring(ctx)
		if !time.Now().Before(next) {
			if !r.cfg.HistoryEnabled {
				r.scheduleMonitors(ctx, "scheduled")
			}
			if r.cfg.HistoryEnabled {
				_ = r.tasks.ScheduleHistoryMonitors(ctx, "scheduled")
				r.collectHistoryGarbage(ctx)
				_ = r.tasks.ReconcileHistoryMonitorStaleness(ctx)
				_, _ = r.tasks.ReconcileUsageLedgers(ctx)
			}
			next = nextMonitorSchedule(time.Now())
		}
		select {
		case <-ctx.Done():
			return
		case <-tick.C:
		}
	}
}

func (r *Runtime) scheduleMonitors(ctx context.Context, trigger string) {
	monitors, e := r.tasks.ListEnabledMonitors(ctx)
	if e != nil {
		return
	}
	for _, m := range monitors {
		if ctx.Err() != nil {
			return
		}
		_, _, _ = r.tasks.BeginMonitorCheck(ctx, m.OwnerID, m.ID, trigger)
	}
}

func (r *Runtime) admitMonitorVersions(ctx context.Context) {
	monitors, e := r.tasks.ListEnabledMonitors(ctx)
	if e != nil {
		return
	}
	for _, m := range monitors {
		if m.LatestDiscoveredVersionID == "" || m.LastCheckState == "waiting_data" || m.LastCheckState == "revision_unconfirmed" {
			continue
		}
		versions, e := r.tasks.MonitorVersions(ctx, m.OwnerID, m.ID)
		if e != nil {
			continue
		}
		for _, v := range versions {
			if v.ID == m.LatestDiscoveredVersionID && v.State == "ready" {
				_, _, _ = r.tasks.AdmitMonitorVersion(ctx, m.OwnerID, m.ID, v.ID, taskstore.MonitorRunInput{Pins: r.versions(), Config: monitorConfig()})
				break
			}
		}
	}
}

func stableMonitorFailure(raw json.RawMessage) string {
	var m struct {
		Code string `json:"code"`
	}
	if json.Unmarshal(raw, &m) == nil && stableFailure.MatchString(m.Code) {
		return m.Code
	}
	return "SOURCE_OPERATION_FAILED"
}

func (r *Runtime) checkNonDispatch(ctx context.Context, c taskstore.MonitorCheck, code string) error {
	raw, _ := json.Marshal(map[string]any{"check_id": c.ID, "error_code": code, "operation_id": c.DataOperationID, "service_instance_id": c.DataServiceInstanceID, "execution_dispatched": false, "exit_confirmed": true})
	ref, e := r.files.Put(raw)
	if e != nil {
		return e
	}
	if e = r.tasks.SetCheckReceipt(ctx, c.ID, taskstore.MonitorCheckReceipt{ResultRef: ref.SHA256, ResultSize: ref.Size, ErrorCode: code, ExecutionExited: true, NotDispatched: true}); e != nil {
		return e
	}
	_, e = r.tasks.FinishMonitorCheck(ctx, c.ID, taskstore.MonitorCheckResult{ErrorCode: code})
	return e
}

func (r *Runtime) processMonitorCheck(parent context.Context, c taskstore.MonitorCheck) error {
	ctx, cancel := context.WithTimeout(parent, 135*time.Second)
	defer cancel()
	if c.Monitor.SourceMode == "sample" {
		return r.sampleMonitorCheck(ctx, c)
	}
	if c.ExecutionExited && c.NotDispatched && c.ResultRef != "" {
		raw, e := r.files.Get(artifacts.Ref{SHA256: c.ResultRef, Size: c.ResultSize})
		if e != nil {
			return e
		}
		var proof map[string]any
		if json.Unmarshal(raw, &proof) == nil && proof["execution_dispatched"] == false {
			_, e = r.tasks.FinishMonitorCheck(ctx, c.ID, taskstore.MonitorCheckResult{ErrorCode: c.ErrorCode})
			return e
		}
	}
	client, e := dataapi.New(r.cfg.DataURL, r.cfg.DataToken)
	if e != nil {
		return e
	}
	if c.ExecutionExited && c.ACKed && c.ResultRef != "" {
		raw, e := r.files.Get(artifacts.Ref{SHA256: c.ResultRef, Size: c.ResultSize})
		if e != nil {
			return e
		}
		var view dataapi.View
		if json.Unmarshal(raw, &view) != nil {
			return errors.New("MONITOR_RECEIPT_CORRUPT")
		}
		view.Raw = raw
		return r.finishMonitorView(ctx, c, client, view)
	}
	if e = client.Connect(ctx); e != nil {
		if c.DataOperationID == "" {
			return r.checkNonDispatch(ctx, c, "SOURCE_TRANSPORT_FAILED")
		}
		return e
	}
	if c.ExecutionExited && c.ResultRef != "" {
		raw, e := r.files.Get(artifacts.Ref{SHA256: c.ResultRef, Size: c.ResultSize})
		if e != nil {
			return e
		}
		if c.DataOperationID == "" {
			_, e = r.tasks.FinishMonitorCheck(ctx, c.ID, taskstore.MonitorCheckResult{ErrorCode: c.ErrorCode})
			return e
		}
		var view dataapi.View
		if json.Unmarshal(raw, &view) != nil {
			return errors.New("MONITOR_RECEIPT_CORRUPT")
		}
		view.Raw = raw
		return r.finishMonitorView(ctx, c, client, view)
	}
	fresh := c.DataOperationID == ""
	if fresh {
		c.DataOperationID = "mc_" + c.ID
		c.DataServiceInstanceID = client.InstanceID()
		if e = r.tasks.BindCheckOperation(ctx, c.ID, c.DataOperationID, c.DataServiceInstanceID); e != nil {
			return e
		}
	}
	if client.InstanceID() != c.DataServiceInstanceID {
		return errors.New("MONITOR_OLD_SERVICE_EXIT_UNKNOWN")
	}
	var view dataapi.View
	if fresh {
		code := c.Monitor.CompanyCode
		if c.Monitor.ExchangeHint != "" {
			code += "." + c.Monitor.ExchangeHint
		}
		view, e = client.BeginCheck(ctx, c.DataOperationID, code, c.ID)
		var rejection *dataapi.ServiceError
		if errors.As(e, &rejection) && rejection.MonitorNotDispatched(client.InstanceID()) {
			return r.checkNonDispatch(ctx, c, rejection.Code)
		}
	} else {
		// A previous controller may have dispatched the persisted intent. Recover
		// only its exact operation; never POST it again after an ambiguous crash.
		view, e = client.Get(ctx, c.DataOperationID)
	}
	if e == nil && !dataapi.Terminal(view) {
		view, e = client.Wait(ctx, c.DataOperationID)
	}
	if e != nil {
		cleanup, stop := context.WithTimeout(context.Background(), 15*time.Second)
		defer stop()
		view, e = client.Cancel(cleanup, c.DataOperationID)
		if e == nil && !dataapi.Terminal(view) {
			view, e = client.Wait(cleanup, c.DataOperationID)
		}
		if e != nil || !dataapi.Terminal(view) {
			return errors.New("MONITOR_SOURCE_EXIT_UNKNOWN")
		}
		return r.finishMonitorView(cleanup, c, client, view)
	}
	return r.finishMonitorView(ctx, c, client, view)
}

func (r *Runtime) finishMonitorView(ctx context.Context, c taskstore.MonitorCheck, client *dataapi.Client, view dataapi.View) error {
	if !dataapi.Terminal(view) || view.InstanceID != c.DataServiceInstanceID || view.OperationID != c.DataOperationID {
		return errors.New("MONITOR_TERMINAL_IDENTITY_INVALID")
	}
	ref, e := r.files.Put(view.Raw)
	if e != nil {
		return e
	}
	result := taskstore.MonitorCheckResult{}
	if view.Status != "completed" {
		result.ErrorCode = stableMonitorFailure(view.Error)
	} else {
		wrapper, e := snapshot.DecodeObject(view.Result)
		if e != nil || wrapper["schema_version"] != "0.3.0" {
			result.ErrorCode = "MONITOR_SOURCE_CONTRACT_INVALID"
		} else {
			state := str(wrapper, "availability")
			if state == "ready" {
				envelope, ok := wrapper["envelope"].(map[string]any)
				if !ok {
					result.ErrorCode = "MONITOR_SOURCE_CONTRACT_INVALID"
				} else {
					body, marshalErr := json.Marshal(envelope)
					if marshalErr != nil {
						return marshalErr
					}
					frozen, validateErr := r.files.FreezeOnline(c.Monitor.OwnerID, c.ID, body)
					if validateErr != nil {
						result.ErrorCode = "MONITOR_SOURCE_EVIDENCE_INVALID"
					} else {
						bundle := map[string]any{"source_mode": "online", "envelope": envelope}
						bundleRaw, marshalErr := json.Marshal(bundle)
						if marshalErr != nil {
							return marshalErr
						}
						bundleRef, putErr := r.files.Put(bundleRaw)
						if putErr != nil {
							return putErr
						}
						observation, obsErr := monitorObservation(bundle, bundleRef)
						if obsErr != nil || frozen.EffectiveHash == "" {
							result.ErrorCode = "MONITOR_SOURCE_EVIDENCE_INVALID"
						} else {
							result.Observation = &observation
						}
					}
				}
			} else if state == "waiting_data" || state == "revision_unconfirmed" {
				ann, ok := wrapper["announcement"].(map[string]any)
				period, _ := ann["period"].(map[string]any)
				if !ok || period == nil {
					result.ErrorCode = "MONITOR_SOURCE_CONTRACT_INVALID"
				} else {
					result.Observation = &taskstore.MonitorObservation{PeriodEnd: str(period, "end"), AnnouncementIdentity: str(ann, "announcement_id"), AnnouncementRevision: str(ann, "announcement_id"), State: state}
				}
			} else {
				result.ErrorCode = "MONITOR_SOURCE_CONTRACT_INVALID"
			}
		}
	}
	receipt := taskstore.MonitorCheckReceipt{ResultRef: ref.SHA256, ResultSize: ref.Size, ErrorCode: result.ErrorCode, ExecutionExited: true, ACKed: c.ACKed}
	if e = r.tasks.SetCheckReceipt(ctx, c.ID, receipt); e != nil {
		return e
	}
	if !c.ACKed {
		if client.InstanceID() != view.InstanceID {
			return errors.New("MONITOR_RECEIPT_INSTANCE_CHANGED")
		}
		e = client.Ack(ctx, view)
		var remote *dataapi.ServiceError
		if errors.As(e, &remote) && remote.Code == "OPERATION_ACKED" {
			e = nil
		}
		if e != nil {
			return e
		}
		receipt.ACKed = true
		if e = r.tasks.SetCheckReceipt(ctx, c.ID, receipt); e != nil {
			return e
		}
	}
	v, e := r.tasks.FinishMonitorCheck(ctx, c.ID, result)
	if e == nil {
		r.admitCheckedMonitorVersion(ctx, c, v)
	}
	return e
}

func (r *Runtime) sampleMonitorCheck(ctx context.Context, c taskstore.MonitorCheck) error {
	raw, e := os.ReadFile(r.cfg.MonitorSampleFile)
	if e != nil {
		return e
	}
	fixture, e := snapshot.DecodeObject(raw)
	if e != nil {
		return e
	}
	selected := "V1"
	var completed int
	if err := r.pool.QueryRow(ctx, `SELECT count(*) FROM app.monitor_checks WHERE monitor_id=$1 AND finished_at IS NOT NULL`, c.MonitorID).Scan(&completed); err != nil {
		return err
	}
	if sequence, ok := fixture["sequence"].([]any); ok && len(sequence) > 0 {
		if completed >= len(sequence) {
			completed = len(sequence) - 1
		}
		if choice, ok := sequence[completed].(string); ok {
			selected = choice
		}
	}
	if r.cfg.MonitorSampleCaseFile != "" {
		b, readErr := os.ReadFile(r.cfg.MonitorSampleCaseFile)
		if readErr == nil {
			var v struct {
				Case string `json:"case"`
			}
			if json.Unmarshal(b, &v) != nil {
				return errors.New("SAMPLE_CASE_INVALID")
			}
			selected = v.Case
		} else if !os.IsNotExist(readErr) {
			return readErr
		}
	}
	cases, ok := fixture["cases"].(map[string]any)
	if !ok {
		return errors.New("SAMPLE_FIXTURE_INVALID")
	}
	entry, ok := cases[selected].(map[string]any)
	if !ok {
		return errors.New("SAMPLE_CASE_INVALID")
	}
	if c.ExecutionExited && c.ResultRef != "" {
		saved, e := r.files.Get(artifacts.Ref{SHA256: c.ResultRef, Size: c.ResultSize})
		if e != nil {
			return e
		}
		record, e := snapshot.DecodeObject(saved)
		if e != nil {
			return e
		}
		entry, ok = record["entry"].(map[string]any)
		if !ok {
			return errors.New("SAMPLE_RECEIPT_INVALID")
		}
		selected = str(record, "case")
	}
	result := taskstore.MonitorCheckResult{}
	state := str(entry, "availability")
	if state == "failure" {
		result.ErrorCode = str(entry, "error_code")
	} else if state == "ready" {
		bundle := map[string]any{"source_mode": "sample", "snapshot": entry["snapshot"], "announcement": entry["announcement"]}
		body, marshalErr := json.Marshal(bundle)
		if marshalErr != nil {
			return marshalErr
		}
		ref, e := r.files.Put(body)
		if e != nil {
			return e
		}
		observation, e := monitorObservation(bundle, ref)
		if e != nil {
			return e
		}
		result.Observation = &observation
	} else {
		ann, ok := entry["announcement"].(map[string]any)
		if !ok {
			return errors.New("SAMPLE_ANNOUNCEMENT_INVALID")
		}
		period, _ := ann["period"].(map[string]any)
		result.Observation = &taskstore.MonitorObservation{PeriodEnd: str(period, "end"), AnnouncementIdentity: str(ann, "announcement_id"), AnnouncementRevision: str(ann, "announcement_id"), State: state}
	}
	body, _ := json.Marshal(map[string]any{"check_id": c.ID, "source_mode": "sample", "case": selected, "entry": entry, "execution_dispatched": false, "exit_confirmed": true})
	ref, e := r.files.Put(body)
	if e != nil {
		return e
	}
	if e = r.tasks.SetCheckReceipt(ctx, c.ID, taskstore.MonitorCheckReceipt{ResultRef: ref.SHA256, ResultSize: ref.Size, ExecutionExited: true, NotDispatched: true, ErrorCode: result.ErrorCode}); e != nil {
		return e
	}
	v, e := r.tasks.FinishMonitorCheck(ctx, c.ID, result)
	if e == nil {
		r.admitCheckedMonitorVersion(ctx, c, v)
	}
	return e
}

func (r *Runtime) admitCheckedMonitorVersion(ctx context.Context, c taskstore.MonitorCheck, v taskstore.MonitorVersion) {
	if v.State != "ready" {
		return
	}
	m, e := r.tasks.GetMonitor(ctx, c.Monitor.OwnerID, c.MonitorID)
	if e != nil || !m.Enabled || m.RemovedAt != nil || m.LatestDiscoveredVersionID != v.ID {
		return
	}
	_, _, _ = r.tasks.AdmitMonitorVersion(ctx, m.OwnerID, m.ID, v.ID, taskstore.MonitorRunInput{Pins: r.versions(), Config: monitorConfig()})
}
