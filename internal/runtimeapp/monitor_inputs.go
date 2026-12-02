package runtimeapp

import (
	"context"
	"encoding/json"
	"errors"
	"strings"

	"finrun/internal/artifacts"
	"finrun/internal/snapshot"
	"finrun/internal/taskstore"
)

// A monitor bundle preserves the checked financial input before queue admission.
// Rebinding its snapshot ID is deterministic and never queries newer sources.
func monitorSnapshot(bundle map[string]any) (map[string]any, map[string]any, error) {
	var snap, ann map[string]any
	if bundle["source_mode"] == "online" {
		env, ok := bundle["envelope"].(map[string]any)
		if !ok {
			return nil, nil, errors.New("MONITOR_ENVELOPE_INVALID")
		}
		snap, _ = env["snapshot"].(map[string]any)
		ann, _ = env["announcement"].(map[string]any)
	} else if bundle["source_mode"] == "sample" {
		snap, _ = bundle["snapshot"].(map[string]any)
		ann, _ = bundle["announcement"].(map[string]any)
	}
	if snap == nil || ann == nil {
		return nil, nil, errors.New("MONITOR_INPUT_INVALID")
	}
	return snap, ann, nil
}

func monitorHash(snap map[string]any) (string, error) {
	projection, e := snapshot.EffectiveProjection(snap)
	if e != nil {
		return "", e
	}
	if c, ok := projection["company"].(map[string]any); ok {
		projection["company"] = map[string]any{"code": c["code"], "exchange": c["exchange"]}
	}
	return snapshot.Hash(projection)
}

func monitorObservation(bundle map[string]any, ref artifacts.Ref) (taskstore.MonitorObservation, error) {
	snap, ann, e := monitorSnapshot(bundle)
	if e != nil {
		return taskstore.MonitorObservation{}, e
	}
	if e = snapshot.Validate(snap, bundle["source_mode"] == "online"); e != nil {
		return taskstore.MonitorObservation{}, e
	}
	current := snap["current"].(map[string]any)
	period := current["period"].(map[string]any)
	hash, e := monitorHash(snap)
	if e != nil {
		return taskstore.MonitorObservation{}, e
	}
	identity := str(ann, "announcement_id")
	if identity == "" {
		return taskstore.MonitorObservation{}, errors.New("MONITOR_ANNOUNCEMENT_MISSING")
	}
	revision := ""
	if ann["is_revision"] == true {
		revision = identity
	}
	return taskstore.MonitorObservation{PeriodEnd: str(period, "end"), AnnouncementIdentity: identity, AnnouncementRevision: revision, EffectiveHash: hash, FrozenInputRef: ref.SHA256, FrozenInputSize: ref.Size, State: "ready"}, nil
}

func (r *Runtime) fetchMonitorInput(x *activeAttempt, a taskstore.Attempt) (any, error) {
	ref := artifacts.Ref{SHA256: a.Run.FrozenInputRef, Size: a.Run.FrozenInputSize}
	raw, e := r.files.Get(ref)
	if e != nil {
		return nil, e
	}
	bundle, e := snapshot.DecodeObject(raw)
	if e != nil {
		return nil, e
	}
	if bundle["source_mode"] != a.Run.SourceMode {
		return nil, errors.New("MONITOR_SOURCE_MODE_MISMATCH")
	}
	snap, _, e := monitorSnapshot(bundle)
	if e != nil {
		return nil, e
	}
	company, _ := snap["company"].(map[string]any)
	if company["code"] != a.Run.CompanyCode {
		return nil, errors.New("MONITOR_COMPANY_MISMATCH")
	}
	snap["snapshot_id"] = a.RunID
	var snapshotRef artifacts.Ref
	entries := []taskstore.Artifact{{SHA256: ref.SHA256, Size: ref.Size, Kind: "monitor_frozen_input"}}
	if a.Run.SourceMode == "online" {
		env := bundle["envelope"].(map[string]any)
		env["input_hash"], e = snapshot.Hash(snap)
		if e != nil {
			return nil, e
		}
		// Source envelopes include boolean announcement flags and numeric receipt
		// metadata. Only the financial snapshot uses the strict canonical format.
		body, e := json.Marshal(env)
		if e != nil {
			return nil, e
		}
		frozen, e := r.files.FreezeOnline(a.Run.OwnerID, a.RunID, body)
		if e != nil {
			return nil, e
		}
		snapshotRef = frozen.Snapshot
		for _, v := range []artifacts.Ref{frozen.Snapshot, frozen.Envelope, frozen.Receipt} {
			entries = append(entries, taskstore.Artifact{SHA256: v.SHA256, Size: v.Size, Kind: "source_evidence"})
		}
		for _, v := range frozen.RawResponses {
			entries = append(entries, taskstore.Artifact{SHA256: v.SHA256, Size: v.Size, Kind: "source_evidence"})
		}
	} else {
		if e = snapshot.Validate(snap, false); e != nil {
			return nil, e
		}
		body, e := snapshot.Canonical(snap)
		if e != nil {
			return nil, e
		}
		snapshotRef, e = r.files.Put(body)
		if e != nil {
			return nil, e
		}
		entries = append(entries, taskstore.Artifact{SHA256: snapshotRef.SHA256, Size: snapshotRef.Size, Kind: "sample_snapshot"})
	}
	if e = r.tasks.RegisterArtifacts(x.ctx, a.ID, a.Token, entries); e != nil {
		return nil, e
	}
	e = r.tasks.FreezeSnapshot(x.ctx, a.ID, a.Token, snapshotRef.SHA256)
	return map[string]string{"snapshot_id": a.RunID, "snapshot_hash": snapshotRef.SHA256}, e
}

func (r *Runtime) monitorContext(ctx context.Context, a taskstore.Attempt) (map[string]any, error) {
	if a.Run.MonitorID == "" {
		return nil, nil
	}
	out := map[string]any{"monitor_id": a.Run.MonitorID, "version_id": a.Run.MonitorVersionID, "comparison_baseline_report_id": a.Run.ComparisonBaselineReportID}
	if a.Run.ComparisonBaselineReportID != "" {
		report, e := r.tasks.GetReport(ctx, a.Run.OwnerID, a.Run.ComparisonBaselineReportID)
		if e != nil {
			return nil, e
		}
		ref, e := r.tasks.Artifact(ctx, a.Run.OwnerID, report.RunID, report.JSONRef)
		if e != nil {
			return nil, e
		}
		raw, e := r.files.Get(artifacts.Ref{SHA256: ref.SHA256, Size: ref.Size})
		if e != nil {
			return nil, e
		}
		var body map[string]any
		if e = json.Unmarshal(raw, &body); e != nil {
			return nil, e
		}
		out["baseline_report"] = map[string]any{"current_period": body["current_period"], "rules": body["rules"], "metrics": body["metrics"]}
	}
	return out, nil
}

func monitorProjection(report, snap map[string]any) (map[string]string, string, error) {
	states := map[string]string{}
	rules, ok := report["rules"].(map[string]any)
	if !ok {
		return nil, "", agentError()
	}
	for _, id := range []string{"R-01", "R-02", "R-03", "R-04"} {
		rule, ok := rules[id].(map[string]any)
		if !ok {
			return nil, "", agentError()
		}
		v := str(rule, "state")
		if v != "triggered" && v != "not_triggered" && v != "unknown" {
			return nil, "", agentError()
		}
		states[id] = v
	}
	current, ok := snap["current"].(map[string]any)
	if !ok {
		return nil, "", agentError()
	}
	period, ok := current["period"].(map[string]any)
	if !ok {
		return nil, "", agentError()
	}
	scope := strings.Join([]string{str(period, "type"), str(current, "currency"), str(current, "amount_unit"), str(current, "consolidation"), str(current, "flow_basis"), str(report, "rules_version")}, "|")
	return states, scope, nil
}
