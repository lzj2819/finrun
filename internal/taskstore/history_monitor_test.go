package taskstore

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"github.com/jackc/pgx/v5"
	"sync"
	"testing"
	"time"
)

// These are database transaction tests with controlled financial evidence.
// Actual source/hash/metric verification has separate Go/Python/Docker tests.
func freezeControlledHistory(t *testing.T, ctx context.Context, s *Store, a Attempt) HistoryInput {
	t.Helper()
	in := HistoryInput{RunID: a.RunID, SecurityID: "US:" + a.Run.CompanyCode + ":NASDAQ:controlled", Market: "US", Code: a.Run.CompanyCode, Exchange: "NASDAQ", InputHash: digest("financial" + a.RunID), ObservedAt: time.Now().UTC(), MappingVersion: "sdk-native-seventeen.1", ReceiptRef: digest("receipt" + a.RunID), ReceiptSize: 100, EnvelopeRef: digest("envelope" + a.RunID), EnvelopeSize: 100, CacheState: "network"}
	if a.Run.Market == "CN" {
		in.Market = "CN"
		in.Exchange = "SH"
		in.SecurityID = "CN:" + a.Run.CompanyCode + ":SH:controlled"
	}
	snapshot := digest("analysis" + a.RunID)
	refs := []Artifact{{SHA256: snapshot, Size: 100, Kind: "history_analysis_input"}, {SHA256: in.ReceiptRef, Size: 100, Kind: "history_source_evidence"}, {SHA256: in.EnvelopeRef, Size: 100, Kind: "history_source_evidence"}}
	if err := s.RegisterArtifacts(ctx, a.ID, a.Token, refs); err != nil {
		t.Fatal(err)
	}
	if err := s.FreezeHistoryInput(ctx, a.ID, a.Token, in, snapshot, ""); err != nil {
		t.Fatal(err)
	}
	return in
}
func controlledHistoryMonitor(t *testing.T, ctx context.Context, s *Store) HistoryMonitor {
	t.Helper()
	r, _, err := s.SubmitHistory(ctx, "alice", "query", "history_view", HistoryRequest{Market: "US", Code: "AAPL"})
	if err != nil {
		t.Fatal(err)
	}
	a := startTest(t, ctx, s)
	freezeControlledHistory(t, ctx, s, a)
	if err = s.FinishAttempt(ctx, a.ID, a.Token, proofTest(a), "succeeded"); err != nil {
		t.Fatal(err)
	}
	m, created, err := s.CreateHistoryMonitor(ctx, "alice", "subscribe", r.ID)
	if err != nil || !created {
		t.Fatal(err)
	}
	return m
}

func TestPostgresOldHistoryPolicyRemainsReadableWithoutSilentBaselineMigration(t *testing.T) {
	ctx, s := dbStore(t)
	m := controlledHistoryMonitor(t, ctx, s)
	v := observeControlled(t, ctx, s, m, digest("old-effective"), "2025-12-31", "old-domain", map[string]string{"R-01": "triggered"})
	publishControlled(t, ctx, s, m, v, true)
	before, err := s.GetHistoryMonitor(ctx, "alice", m.ID)
	if err != nil {
		t.Fatal(err)
	}
	if _, err = s.pool.Exec(ctx, `UPDATE app.history_monitors SET config=jsonb_set(config,'{mapping_version}','"sdk-native-seventeen.1"'),config_hash=$2 WHERE id=$1`, m.ID, digest("historical-config")); err != nil {
		t.Fatal(err)
	}
	if _, _, err = s.BeginHistoryCheck(ctx, "alice", m.ID, "manual"); !errors.Is(err, ErrConflict) {
		t.Fatal("old policy silently executed new mapping", err)
	}
	if _, err = s.MutateHistoryMonitor(ctx, "alice", m.ID, "pause"); err != nil {
		t.Fatal(err)
	}
	if _, err = s.MutateHistoryMonitor(ctx, "alice", m.ID, "resume"); !errors.Is(err, ErrConflict) {
		t.Fatal("old policy silently resumed", err)
	}
	after, err := s.GetHistoryMonitor(ctx, "alice", m.ID)
	if err != nil || after.LatestSuccessful != before.LatestSuccessful {
		t.Fatal("old publication lost", err)
	}
	var baseline string
	if err = s.pool.QueryRow(ctx, `SELECT state FROM app.history_rule_baselines WHERE monitor_id=$1 AND rule_id='R-01'`, m.ID).Scan(&baseline); err != nil || baseline != "triggered" {
		t.Fatal("baseline migrated", baseline, err)
	}
	if _, err = s.MutateHistoryMonitor(ctx, "alice", m.ID, "remove"); err != nil {
		t.Fatal("old record cannot be retired", err)
	}
}
func historyProjection(t *testing.T, effective, end, scope string, states map[string]string) json.RawMessage {
	return historyProjectionSignal(t, effective, "", end, scope, states)
}
func historyProjectionSignal(t *testing.T, effective, signal, end, scope string, states map[string]string) json.RawMessage {
	t.Helper()
	rules := []HistoryRule{}
	for _, id := range monitorRuleIDs {
		state := states[id]
		if state == "" {
			state = "unknown"
		}
		rules = append(rules, HistoryRule{ID: id, Version: "history-demo.1.0", PeriodEnd: end, State: state, Dependencies: []string{"field:controlled:" + id}, Scope: digest(scope + id), Domain: []map[string]any{{"stage": "H1", "basis": "year_to_date", "currency": "USD"}}})
	}
	raw, _ := json.Marshal(HistoryRuleProjection{Version: "history-rule-projection.1.0", Rules: rules, EffectiveHash: effective, SignalHash: signal, Quality: "partial"})
	return raw
}
func observeControlled(t *testing.T, ctx context.Context, s *Store, m HistoryMonitor, effective, end, scope string, states map[string]string) HistoryMonitorVersion {
	t.Helper()
	c, created, err := s.BeginHistoryCheck(ctx, "alice", m.ID, "scheduled")
	if err != nil || !created {
		t.Fatal(err)
	}
	a := startTest(t, ctx, s)
	if a.Run.PipelineKind != "history_check" {
		t.Fatal(a.Run.PipelineKind)
	}
	f := freezeControlledHistory(t, ctx, s, a)
	if err = s.FinishAttempt(ctx, a.ID, a.Token, proofTest(a), "succeeded"); err != nil {
		t.Fatal(err)
	}
	v, err := s.FinishHistoryCheck(ctx, c.ID, HistoryObservation{PeriodEnd: end, EffectiveHash: effective, FrozenRef: f.ReceiptRef, FrozenSize: f.ReceiptSize, State: "ready", Rules: historyProjection(t, effective, end, scope, states)})
	if err != nil {
		t.Fatal(err)
	}
	return v
}
func publishControlled(t *testing.T, ctx context.Context, s *Store, m HistoryMonitor, v HistoryMonitorVersion, complete bool) (Attempt, ExitProof) {
	t.Helper()
	pins := VersionPins{InputContract: HistoryContract, WorkerImage: "sha256:" + digest("fixed-image"), ToolImage: "sha256:" + digest("fixed-image"), WorkflowVersion: "finrun-history-agent.1.0", PromptVersion: "history-claims.1.0", RulesVersion: "history-demo.1.0", AnalysisVersion: "history-analysis.1.0", MappingVersion: "sdk-native-seventeen.1", ModelName: "controlled", RuntimeVersion: "history-test-mock"}
	_, created, err := s.AdmitHistoryVersion(ctx, "alice", m.ID, v.ID, pins)
	if err != nil || !created {
		t.Fatal(err)
	}
	a := startTest(t, ctx, s)
	freezeControlledHistory(t, ctx, s, a)
	token := a.Token
	a, err = s.Authorize(ctx, a.ID, token)
	if err != nil {
		t.Fatal(err)
	}
	a.Token = token
	model := digest("model" + a.RunID)
	jsonRef := digest("json" + a.RunID)
	md := digest("md" + a.RunID)
	if err = s.RegisterArtifacts(ctx, a.ID, a.Token, []Artifact{{SHA256: model, Size: 100, Kind: "model_response"}, {SHA256: jsonRef, Size: 100, Kind: "report_json_candidate"}, {SHA256: md, Size: 100, Kind: "report_markdown_candidate"}}); err != nil {
		t.Fatal(err)
	}
	op, _, err := s.BeginOperation(ctx, a.ID, a.Token, "explain", "model_"+a.ID, "model", digest("request"))
	if err != nil {
		t.Fatal(err)
	}
	if err = s.CompleteOperation(ctx, a.ID, a.Token, op.ID, model); err != nil {
		t.Fatal(err)
	}
	if err = s.StageReport(ctx, a.ID, a.Token, ReportInput{JSONRef: jsonRef, MarkdownRef: md, SnapshotRef: a.Run.SnapshotRef, Quality: "partial", ModelRef: model, HistoryRules: v.Rules}); err != nil {
		t.Fatal(err)
	}
	proof := proofTest(a)
	if complete {
		if err = s.CompleteReportAttempt(ctx, a.ID, a.Token, proof); err != nil {
			t.Fatal(err)
		}
	}
	return a, proof
}
func baselineState(t *testing.T, ctx context.Context, s *Store, m, rule, scope string) (string, string) {
	t.Helper()
	var state, run string
	if err := s.pool.QueryRow(ctx, `SELECT state,run_id FROM app.history_rule_baselines WHERE monitor_id=$1 AND rule_id=$2 AND comparison_scope=$3`, m, rule, digest(scope+rule)).Scan(&state, &run); err != nil {
		t.Fatal(err)
	}
	return state, run
}
func TestPostgresHistoryB1PartialResolvesOneRuleUnknownPreservesAndLateIsHistorical(t *testing.T) {
	ctx, s := dbStore(t)
	m := controlledHistoryMonitor(t, ctx, s)
	v1 := observeControlled(t, ctx, s, m, digest("v1"), "2026-06-30", "same", map[string]string{"R-01": "not_triggered", "R-04": "triggered"})
	first, _ := publishControlled(t, ctx, s, m, v1, true)
	v2 := observeControlled(t, ctx, s, m, digest("v2"), "2026-06-30", "same", map[string]string{"R-04": "not_triggered"})
	second, _ := publishControlled(t, ctx, s, m, v2, true)
	if state, run := baselineState(t, ctx, s, m.ID, "R-04", "same"); state != "not_triggered" || run != second.RunID {
		t.Fatal(state, run)
	}
	if _, run := baselineState(t, ctx, s, m.ID, "R-01", "same"); run != first.RunID {
		t.Fatal("unknown cleared R-01")
	}
	v3 := observeControlled(t, ctx, s, m, digest("v3"), "2026-06-30", "same", nil)
	publishControlled(t, ctx, s, m, v3, true)
	if _, run := baselineState(t, ctx, s, m.ID, "R-04", "same"); run != second.RunID {
		t.Fatal("unknown replaced baseline")
	}
	v4 := observeControlled(t, ctx, s, m, digest("v4"), "2026-06-30", "different", map[string]string{"R-04": "triggered"})
	publishControlled(t, ctx, s, m, v4, true)
	if state, _ := baselineState(t, ctx, s, m.ID, "R-04", "same"); state != "not_triggered" {
		t.Fatal("different scope cleared prior scope")
	}
	late := observeControlled(t, ctx, s, m, digest("late"), "2025-06-30", "same", map[string]string{"R-04": "triggered"})
	publishControlled(t, ctx, s, m, late, true)
	if _, run := baselineState(t, ctx, s, m.ID, "R-04", "same"); run != second.RunID {
		t.Fatal("late version advanced current baseline")
	}
	var count int
	if err := s.pool.QueryRow(ctx, `SELECT count(*) FROM app.history_monitor_events WHERE monitor_id=$1 AND kind='rule_resolved' AND rule_id='R-04'`, m.ID).Scan(&count); err != nil || count != 1 {
		t.Fatal(count, err)
	}
	same := observeControlled(t, ctx, s, m, digest("v4"), "2026-06-30", "different", map[string]string{"R-04": "triggered"})
	if same.ID != v4.ID {
		t.Fatal("unchanged projection created a new version")
	}
	reverted := observeControlled(t, ctx, s, m, digest("v1"), "2026-06-30", "same", map[string]string{"R-04": "triggered"})
	if reverted.ID == v1.ID {
		t.Fatal("A-B-A transition incorrectly reused the original analysis slot")
	}
}
func TestPostgresHistoryReportRefsOnlyPublishedForOwner(t *testing.T) {
	ctx, s := dbStore(t)
	m := controlledHistoryMonitor(t, ctx, s)
	v := observeControlled(t, ctx, s, m, digest("first"), "2026-06-30", "same", map[string]string{"R-04": "triggered"})
	a, proof := publishControlled(t, ctx, s, m, v, false)
	ids := []string{a.RunID}
	if refs, err := s.HistoryReportRefs(ctx, "alice", ids); err != nil || len(refs) != 0 {
		t.Fatal("unpublished candidate", refs, err)
	}
	if err := s.CompleteReportAttempt(ctx, a.ID, a.Token, proof); err != nil {
		t.Fatal(err)
	}
	if refs, err := s.HistoryReportRefs(ctx, "bob", ids); err != nil || len(refs) != 0 {
		t.Fatal("unexpected cross-owner result", refs, err)
	}
	refs, err := s.HistoryReportRefs(ctx, "alice", ids)
	if err != nil || len(refs) != 1 || refs[a.RunID].SHA256 != digest("json"+a.RunID) || refs[a.RunID].Size != 100 {
		t.Fatal("missing published reference", refs, err)
	}
}

func TestPostgresHistoryPublicationRollsBackAllRuleAndReportWrites(t *testing.T) {
	ctx, s := dbStore(t)
	m := controlledHistoryMonitor(t, ctx, s)
	v1 := observeControlled(t, ctx, s, m, digest("one"), "2026-06-30", "same", map[string]string{"R-04": "triggered"})
	first, _ := publishControlled(t, ctx, s, m, v1, true)
	v2 := observeControlled(t, ctx, s, m, digest("two"), "2026-06-30", "same", map[string]string{"R-04": "not_triggered"})
	a, proof := publishControlled(t, ctx, s, m, v2, false)
	fn := pgx.Identifier{"history_fault_" + m.ID}.Sanitize()
	trigger := pgx.Identifier{"history_fault_" + m.ID}.Sanitize()
	sql := `CREATE FUNCTION app.` + fn + `() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF NEW.monitor_id='` + m.ID + `' AND NEW.kind='analysis_published' THEN RAISE EXCEPTION 'controlled publication fault'; END IF; RETURN NEW; END $$; CREATE TRIGGER ` + trigger + ` BEFORE INSERT ON app.history_monitor_events FOR EACH ROW EXECUTE FUNCTION app.` + fn + `()`
	if _, err := s.pool.Exec(ctx, sql); err != nil {
		t.Fatal(err)
	}
	defer s.pool.Exec(context.Background(), `DROP TRIGGER IF EXISTS `+trigger+` ON app.history_monitor_events; DROP FUNCTION IF EXISTS app.`+fn+`()`)
	if err := s.CompleteReportAttempt(ctx, a.ID, a.Token, proof); err == nil {
		t.Fatal("publication fault did not rollback")
	}
	if _, err := s.GetReport(ctx, "alice", a.RunID); !errors.Is(err, ErrNotFound) {
		t.Fatal("formal report leaked", err)
	}
	if state, run := baselineState(t, ctx, s, m.ID, "R-04", "same"); state != "triggered" || run != first.RunID {
		t.Fatal("baseline escaped rollback")
	}
	if _, err := s.pool.Exec(ctx, `DROP TRIGGER `+trigger+` ON app.history_monitor_events; DROP FUNCTION app.`+fn+`() `); err != nil {
		t.Fatal(err)
	}
	var wg sync.WaitGroup
	errs := make(chan error, 2)
	for i := 0; i < 2; i++ {
		wg.Add(1)
		go func() { defer wg.Done(); errs <- s.CompleteReportAttempt(ctx, a.ID, a.Token, proof) }()
	}
	wg.Wait()
	close(errs)
	for err := range errs {
		if err != nil {
			t.Fatal(err)
		}
	}
	if state, _ := baselineState(t, ctx, s, m.ID, "R-04", "same"); state != "not_triggered" {
		t.Fatal(state)
	}
}

func TestPostgresHistoryCapacityPausedAndLegacyNamespacesRemainIndependent(t *testing.T) {
	ctx, s := dbStore(t)
	var first HistoryMonitor
	var firstQuery string
	for i := 0; i < 11; i++ {
		r, _, err := s.SubmitHistory(ctx, "alice", fmt.Sprintf("quota-query-%d", i), "history_view", HistoryRequest{Market: "US", Code: fmt.Sprintf("AAA%d", i)})
		if err != nil {
			t.Fatal(err)
		}
		a := startTest(t, ctx, s)
		freezeControlledHistory(t, ctx, s, a)
		if err = s.FinishAttempt(ctx, a.ID, a.Token, proofTest(a), "succeeded"); err != nil {
			t.Fatal(err)
		}
		m, created, err := s.CreateHistoryMonitor(ctx, "alice", fmt.Sprintf("quota-sub-%d", i), r.ID)
		if i == 10 {
			if !errors.Is(err, ErrMonitorLimit) {
				t.Fatal("paused subscriptions bypassed quota", err)
			}
			break
		}
		if err != nil || !created {
			t.Fatal(err)
		}
		if i == 0 {
			first = m
			firstQuery = r.ID
		}
		if _, err = s.MutateHistoryMonitor(ctx, "alice", m.ID, "pause"); err != nil {
			t.Fatal(err)
		}
	}
	for i := 0; i < 10; i++ {
		_, _, err := s.CreateMonitor(ctx, "alice", MonitorInput{RequestKey: fmt.Sprintf("legacy-%d", i), CompanyCode: fmt.Sprintf("600%03d", i), SourceMode: "online", Config: MonitorConfig{WorkflowVersion: "finrun-agent-0.1.0", RulesVersion: "demo-0.1.0", AnalysisVersion: MonitorAnalysisVersion}}, nil)
		if err != nil {
			t.Fatal("new quota consumed legacy capacity", err)
		}
	}
	if _, _, err := s.CreateHistoryMonitor(ctx, "bob", "cross-owner", firstQuery); !errors.Is(err, ErrNotFound) {
		t.Fatal("cross owner inherited input", err)
	}
	duplicate, created, err := s.CreateHistoryMonitor(ctx, "alice", "alias-at-capacity", firstQuery)
	if err != nil || created || duplicate.ID != first.ID {
		t.Fatal("verified alias created duplicate", err)
	}
	if _, err = s.MutateHistoryMonitor(ctx, "alice", first.ID, "remove"); err != nil {
		t.Fatal(err)
	}
	if _, _, err = s.CreateHistoryMonitor(ctx, "alice", "recreated", firstQuery); !errors.Is(err, ErrCheckCooldown) {
		t.Fatal("remove/recreate bypassed cooldown", err)
	}
}
