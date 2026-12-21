package taskstore

import (
	"context"
	"errors"
	"finrun/internal/history"
	"fmt"
	"os"
	"strings"
	"testing"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"
)

func TestPostgresHistoryIdentityAndLegacyIdempotency(t *testing.T) {
	ctx, s := dbStore(t)
	legacy, created, err := s.Submit(ctx, "alice", "shared-key", "600519", "sample")
	if err != nil || !created {
		t.Fatal(err)
	}
	request := HistoryRequest{Market: "HK", Code: "700.HK"}
	h, created, err := s.SubmitHistory(ctx, "alice", "shared-key", "history_view", request)
	if err != nil || !created || h.CompanyCode != "00700" || h.Market != "HK" || h.InputContract != HistoryContract {
		t.Fatal(h, err)
	}
	again, created, err := s.SubmitHistory(ctx, "alice", "shared-key", "history_view", HistoryRequest{Market: "HK", Code: "00700"})
	if err != nil || created || again.ID != h.ID {
		t.Fatal("history normalization/idempotency changed", err)
	}
	old, created, err := s.Submit(ctx, "alice", "shared-key", "600519", "sample")
	if err != nil || created || old.ID != legacy.ID {
		t.Fatal("legacy request key changed", err)
	}
	if _, _, err = s.SubmitHistory(ctx, "alice", "shared-key", "history_view", HistoryRequest{Market: "US", Code: "AAPL"}); !errors.Is(err, ErrConflict) {
		t.Fatal("conflicting history input accepted", err)
	}
	list, err := s.List(ctx, "alice", 50)
	if err != nil || len(list) != 1 || list[0].ID != legacy.ID {
		t.Fatal("history leaked into legacy list", err)
	}
	list, err = s.ListHistory(ctx, "alice", "history_view", 50)
	if err != nil || len(list) != 1 || list[0].ID != h.ID {
		t.Fatal("history list lost row", err)
	}
	if _, err = s.GetHistory(ctx, "bob", h.ID); !errors.Is(err, ErrNotFound) {
		t.Fatal("cross-owner read accepted", err)
	}
	if _, err = s.GetHistory(ctx, "alice", legacy.ID); !errors.Is(err, ErrNotFound) {
		t.Fatal("legacy object accepted as history", err)
	}
	for _, in := range []HistoryRequest{{Market: "CN", Code: "600519.SH"}, {Market: "US", Code: "aapl"}} {
		if _, _, err = s.SubmitHistory(ctx, "alice", "key-"+in.Market, "history_research", in); err != nil {
			t.Fatal(in, err)
		}
	}
	_, err = s.pool.Exec(ctx, `INSERT INTO app.runs(id,deployment,owner_id,request_key,input_hash,company_code,source_mode,status) VALUES($1,$2,'alice','invalid-legacy',$3,'AAPL','online','queued')`, "bad-"+s.deployment, s.deployment, strings.Repeat("a", 64))
	if err == nil {
		t.Fatal("legacy six-digit constraint relaxed")
	}
}

func TestPostgresHistoryViewForbidsModelToolAndPause(t *testing.T) {
	ctx, s := dbStore(t)
	run, _, err := s.SubmitHistory(ctx, "alice", "view-zero", "history_view", HistoryRequest{Market: "US", Code: "AAPL"})
	if err != nil {
		t.Fatal(err)
	}
	if _, err = s.RequestPause(ctx, "alice", run.ID); !errors.Is(err, ErrConflict) {
		t.Fatal("data-only pause accepted", err)
	}
	a := startTest(t, ctx, s)
	for _, kind := range []string{"model", "tool"} {
		if _, _, err = s.BeginOperation(ctx, a.ID, a.Token, "forbidden-"+kind, "physical-"+kind, kind, digest(kind)); !errors.Is(err, ErrInvalid) {
			t.Fatal(kind, err)
		}
	}
	after, err := s.Get(ctx, "alice", run.ID)
	if err != nil || after.ModelBudgetUsed != 0 {
		t.Fatal(after, err)
	}
	if _, _, err = s.BeginOperation(ctx, a.ID, a.Token, "source", "physical-source", "data", digest("source")); err != nil {
		t.Fatal(err)
	}
}

func TestPostgresHistoryMigrationPreservesV6Row(t *testing.T) {
	dsn := os.Getenv("FINRUN_TEST_DSN")
	if dsn == "" {
		t.Skip("FINRUN_TEST_DSN is not configured; real PostgreSQL migration not run")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 35*time.Second)
	defer cancel()
	admin, err := pgxpool.New(ctx, dsn)
	if err != nil {
		t.Fatal(err)
	}
	defer admin.Close()
	id, err := newID("history_v7_")
	if err != nil {
		t.Fatal(err)
	}
	if _, err = admin.Exec(ctx, "CREATE DATABASE "+pgx.Identifier{id}.Sanitize()); err != nil {
		t.Fatal("isolated migration database", err)
	}
	defer func() {
		cleanup, cc := context.WithTimeout(context.Background(), 5*time.Second)
		defer cc()
		if _, err := admin.Exec(cleanup, "DROP DATABASE "+pgx.Identifier{id}.Sanitize()+" WITH (FORCE)"); err != nil {
			t.Error("owned migration database cleanup", err)
		}
	}()
	config, err := pgxpool.ParseConfig(dsn)
	if err != nil {
		t.Fatal(err)
	}
	config.ConnConfig.Database = id
	pool, err := pgxpool.NewWithConfig(ctx, config)
	if err != nil {
		t.Fatal(err)
	}
	defer pool.Close()
	if _, err = pool.Exec(ctx, schemaSQL); err != nil {
		t.Fatal("create real v6 schema", err)
	}
	if _, err = pool.Exec(ctx, `INSERT INTO app.runtime_meta(deployment) VALUES('legacy-upgrade'); INSERT INTO app.runs(id,deployment,owner_id,request_key,input_hash,company_code,source_mode,status,active_elapsed_us,model_budget_used,snapshot_ref) VALUES('old-run','legacy-upgrade','alice','old-key','old-hash','600519','online','paused',123456,2,'old-frozen-hash')`); err != nil {
		t.Fatal(err)
	}
	var before string
	if err = pool.QueryRow(ctx, `SELECT to_jsonb(r)::text FROM app.runs r WHERE id='old-run'`).Scan(&before); err != nil {
		t.Fatal(err)
	}
	s, err := New(pool, "legacy-upgrade")
	if err != nil {
		t.Fatal(err)
	}
	if err = s.Migrate(ctx); err != nil {
		t.Fatal("v6 to v7", err)
	}
	if err = s.Migrate(ctx); err != nil {
		t.Fatal("repeated v7 migration", err)
	}
	var equal bool
	err = pool.QueryRow(ctx, `SELECT (to_jsonb(r)-ARRAY['input_contract','pipeline_kind','market','security_id','history_request','history_receipt_ref','analysis_ref','generation_rule_baselines','control_requested_at','forced_stop_at'])=$1::jsonb FROM app.runs r WHERE id='old-run'`, before).Scan(&equal)
	if err != nil || !equal {
		t.Fatal("old row changed during upgrade", err)
	}
	old, err := s.Get(ctx, "alice", "old-run")
	if err != nil || old.Status != "paused" || old.ActiveElapsedUS != 123456 || old.ModelBudgetUsed != 2 || old.SnapshotRef != "old-frozen-hash" || old.InputContract != "legacy" {
		t.Fatal(fmt.Sprintf("old semantics changed: %+v", old), err)
	}
}

func TestPostgresQuickView(t *testing.T) {
	ctx, s := dbStore(t)
	run, _, err := s.SubmitHistory(ctx, "alice", "view-quick", "history_view", HistoryRequest{Market: "US", Code: "AAPL", Quick: true})
	if err != nil || run.ModelBudgetLimit != 0 || !run.Quick() {
		t.Fatal(run.ID, err)
	}
	a, err := s.Claim(ctx)
	if err != nil {
		t.Fatal(err)
	}
	image := "sha256:" + strings.Repeat("a", 64)
	pins := VersionPins{WorkerImage: image, ToolImage: image, InputContract: HistoryContract, WorkflowVersion: "history-check.1.0", RuntimeVersion: "finrun-quick.1", AnalysisVersion: "history-analysis.1.0", RulesVersion: "history-demo.1.0", MappingVersion: history.MappingSetVersion}
	if err = s.PinVersions(ctx, a.ID, a.Token, pins); err != nil {
		t.Fatal(err)
	}
	if err = s.PrepareWorker(ctx, a.ID, a.Token, "finrun-"+a.ID, image); err != nil {
		t.Fatal(err)
	}
	if err = s.ConfirmWorker(ctx, a.ID, a.Token, "container-"+a.ID); err != nil {
		t.Fatal(err)
	}
	if err = s.StartAttempt(ctx, a.ID, a.Token, time.Now().Add(-time.Millisecond)); err != nil {
		t.Fatal(err)
	}
	for _, kind := range []string{"model", "tool"} {
		if _, _, err = s.BeginOperation(ctx, a.ID, a.Token, "forbidden-"+kind, "physical-"+kind, kind, digest(kind)); !errors.Is(err, ErrInvalid) {
			t.Fatal(kind, err)
		}
	}
	if _, _, err = s.BeginOperation(ctx, a.ID, a.Token, "history_observation", "physical-observe", "tool", digest("metrics")); err != nil {
		t.Fatal(err)
	}
}
