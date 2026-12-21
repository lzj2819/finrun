package runtimeapp

import (
	"encoding/json"
	"errors"
	"finrun/internal/artifacts"
	"finrun/internal/history"
	"finrun/internal/taskapi"
	"finrun/internal/taskstore"
	"strings"
	"testing"
)

func companyFixture() (history.AnalysisInput, taskstore.HistoryInput) {
	c := history.Security{Market: "HK", Code: "00700", Exchange: "HK", SourceID: "00700.HK", Name: "受控公司"}
	h := strings.Repeat("a", 64)
	return history.AnalysisInput{Company: c, MappingVersion: history.HKMappingVersion, HistoryHash: h, Eligibility: history.Eligibility{State: "nonfinancial"}}, taskstore.HistoryInput{SecurityID: "HK:00700:HK:00700.HK", Market: "HK", Code: c.Code, Exchange: "HK", InputHash: h, MappingVersion: history.HKMappingVersion}
}
func TestCompanyFollowBoundaries(t *testing.T) {
	plan, in := companyFixture()
	run := taskstore.Run{ID: "example", Status: "succeeded", Market: in.Market, CompanyCode: in.Code, SourceMode: "online", SecurityID: in.SecurityID, SnapshotRef: "snapshot", ReportRef: "report"}
	in.RunID = run.ID
	raw, _ := json.Marshal(plan.Company)
	var c map[string]any
	json.Unmarshal(raw, &c)
	doc := map[string]any{"company": c, "source_mode": "online", "history_input_hash": in.InputHash}
	if !canFollowReport(run, in, plan, doc) {
		t.Fatal("valid report rejected")
	}
	for _, state := range []string{"financial", "unconfirmed", ""} {
		bad := plan
		bad.Eligibility.State = state
		if canFollowReport(run, in, bad, doc) {
			t.Fatal(state)
		}
	}
	old := plan
	old.MappingVersion = history.LegacyMappingVersion
	other := in
	other.MappingVersion = old.MappingVersion
	if canFollowReport(run, other, old, doc) {
		t.Fatal("legacy HK mapping accepted")
	}
	for k, v := range map[string]string{"source_mode": "sample", "history_input_hash": "other"} {
		save := doc[k]
		doc[k] = v
		if canFollowReport(run, in, plan, doc) {
			t.Fatal(k)
		}
		doc[k] = save
	}
	c["source_company_id"] = "other"
	if canFollowReport(run, in, plan, doc) {
		t.Fatal("wrong security")
	}
}

// Seed a controlled published artifact. The production publisher has its own
// transaction tests. Here we exercise the read paths and real follow writes.
func TestPGCompanyFollow(t *testing.T) {
	ctx, r, a := regressionRuntime(t)
	r.cfg.HistoryEnabled = true
	r.cfg.AgentEnabled = true
	r.cfg.MonitorEnabled = true
	files, err := artifacts.NewHistoryStore(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	r.historyFiles = files
	store := controlStore{apiStore: apiStore{tasks: r.tasks, files: r.files}, runtime: r}
	plan, in := companyFixture()
	owner := a.Run.OwnerID
	exec := func(sql string, args ...any) {
		if _, err := r.pool.Exec(ctx, sql, args...); err != nil {
			t.Fatal(err)
		}
	}
	put := func(v any) string {
		data, _ := json.Marshal(v)
		ref, err := files.Put(data)
		if err != nil {
			t.Fatal(err)
		}
		exec(`INSERT INTO app.artifacts(run_id,sha256,size_bytes,kind,attempt_id) VALUES($1,$2,$3,'controlled',$4)`, a.RunID, ref.SHA256, ref.Size, a.ID)
		return ref.SHA256
	}
	snap := put(plan)
	report := put(map[string]any{"schema_version": "history-report.2.8", "input_hash": snap, "source_mode": "online", "company": plan.Company, "history_input_hash": in.InputHash, "metadata": map[string]any{"run_id": a.RunID, "workflow_version": research28Workflow, "prompt_version": research28Prompt, "model_mode": "mock"}, "reading": map[string]any{"latest_period_end": "2026-06-30"}})
	exec(`UPDATE app.runs SET status='succeeded',input_contract='history.1',pipeline_kind='history_research',market='HK',company_code='00700',source_mode='online',security_id=$1,snapshot_ref=$2,report_ref=$3,version_pins=$4 WHERE id=$5`, in.SecurityID, snap, report, taskstore.VersionPins{WorkflowVersion: research28Workflow, PromptVersion: research28Prompt}, a.RunID)
	exec(`INSERT INTO app.history_inputs(run_id,security_id,market,code,exchange,input_hash,observed_at,mapping_version,receipt_ref,receipt_size,envelope_ref,envelope_size,cache_state) VALUES($1,$2,'HK','00700','HK',$3,now(),$4,$3,1,$3,1,'network')`, a.RunID, in.SecurityID, in.InputHash, in.MappingVersion)
	t.Cleanup(func() {
		for _, table := range []string{"history_monitor_analysis_slots", "history_monitor_versions", "history_monitor_events", "history_monitor_submissions"} {
			exec("DELETE FROM app."+table+" WHERE monitor_id IN (SELECT id FROM app.history_monitors WHERE deployment=$1)", r.cfg.Deployment)
		}
		exec("DELETE FROM app.history_monitors WHERE deployment=$1", r.cfg.Deployment)
		exec("DELETE FROM app.history_inputs WHERE run_id=$1", a.RunID)
		exec("DELETE FROM app.reports WHERE run_id=$1", a.RunID)
	})
	sub := taskapi.HistoryMonitorSubmit{ReportRunID: a.RunID, RequestKey: "follow"}
	if _, _, err := store.CreateHistoryMonitor(ctx, owner, sub); err == nil {
		t.Fatal("unpublished accepted")
	}
	exec(`INSERT INTO app.reports(run_id,attempt_id,epoch,json_ref,markdown_ref,snapshot_ref,quality,model_ref) VALUES($1,$2,1,$3,$3,$4,'partial',$3)`, a.RunID, a.ID, report, snap)
	if _, _, err := store.CreateHistoryMonitor(ctx, "other", sub); !errors.Is(err, taskapi.ErrNotFound) {
		t.Fatal("cross owner", err)
	}
	for i, key := range []string{"follow", "follow", "follow-another"} {
		sub.RequestKey = key
		out, replay, err := store.CreateHistoryMonitor(ctx, owner, sub)
		if err != nil || replay != (i > 0) {
			t.Fatal(i, err, replay)
		}
		m := out.(map[string]any)
		if m["pending_trigger"] != "create" || m["latest_successful_version_id"] != "" {
			t.Fatal("old baseline installed")
		}
	}
	for _, who := range []string{owner, "other"} {
		result, err := store.HistoryCompany(ctx, who, "HK", "700")
		if err != nil {
			t.Fatal(err)
		}
		data := result.(map[string]any)
		entries := data["entries"].([]companyEntry)
		want := 0
		if who == owner {
			want = 1
		}
		if want == 1 && !entries[0].Followable {
			t.Fatal("missing follow action")
		}
		if len(entries) != want || len(data["monitors"].([]any)) != want || want == 1 && entries[0].Summary == nil {
			t.Fatal(who, data)
		}
	}

	list, err := store.ListHistoryMonitors(ctx, owner, false)
	if err != nil {
		t.Fatal(err)
	}
	m := list.(map[string]any)["monitors"].([]map[string]any)[0]
	if m["company_name"] != "受控公司" {
		t.Fatal("missing name")
	}
	id := m["id"].(string)
	version := "hv_" + r.cfg.Deployment
	exec(`INSERT INTO app.history_monitor_versions(id,monitor_id,period_end,period_seq,observation_hash,frozen_input_ref,frozen_input_size,state) VALUES($1,$2,'2026-06-30',1,$3,$3,1,'ready')`, version, id, snap)
	exec(`UPDATE app.history_monitors SET latest_successful_version_id=$1 WHERE id=$2`, version, id)
	exec(`UPDATE app.runs SET monitor_id=$1,monitor_version_id=$2 WHERE id=$3`, id, version, a.RunID)
	_, cfg := taskstore.HistoryMonitorConfig()
	exec(`INSERT INTO app.history_monitor_analysis_slots(monitor_id,version_id,config_hash,active_run_id,successful_report_id) VALUES($1,$2,$3,'missing',$4)`, id, version, cfg, report)
	result, err := store.GetHistoryMonitor(ctx, owner, id)
	if err != nil {
		t.Fatal(err)
	}
	detail := result.(map[string]any)
	if detail["published_run_id"] != a.RunID || detail["published_period"] != "2026-06-30" {
		t.Fatal("lost last publication", detail)
	}
}
