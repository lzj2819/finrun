package taskstore

import (
	"context"
	"os"
	"testing"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"
)

func TestPostgresResearch27UpgradesExistingVersion9AndPreservesRows(t *testing.T) {
	dsn := os.Getenv("FINRUN_TEST_DSN")
	if dsn == "" {
		t.Skip("FINRUN_TEST_DSN is not configured")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 35*time.Second)
	defer cancel()
	admin, err := pgxpool.New(ctx, dsn)
	if err != nil {
		t.Fatal(err)
	}
	defer admin.Close()
	id, err := newID("research_v10_")
	if err != nil {
		t.Fatal(err)
	}
	if _, err = admin.Exec(ctx, "CREATE DATABASE "+pgx.Identifier{id}.Sanitize()); err != nil {
		t.Fatal(err)
	}
	defer func() {
		clean, stop := context.WithTimeout(context.Background(), 5*time.Second)
		defer stop()
		if _, err := admin.Exec(clean, "DROP DATABASE "+pgx.Identifier{id}.Sanitize()+" WITH (FORCE)"); err != nil {
			t.Error("owned upgrade database cleanup failed")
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
	for _, ddl := range []string{schemaSQL, historySchemaSQL, historyExecutionSchemaSQL, historyPrimarySchemaSQL} {
		if _, err = pool.Exec(ctx, ddl); err != nil {
			t.Fatal("create schema 9", err)
		}
	}
	var missing bool
	var version int
	if err = pool.QueryRow(ctx, `SELECT to_regclass('app.research_model_contexts') IS NULL,(SELECT max(version) FROM app.schema_versions)`).Scan(&missing, &version); err != nil || !missing || version != 9 {
		t.Fatal("fixture must be actual version 9 without new table", err)
	}
	s, err := New(pool, "research-upgrade")
	if err != nil {
		t.Fatal(err)
	}
	if _, err = pool.Exec(ctx, `INSERT INTO app.runtime_meta(deployment) VALUES('research-upgrade')`); err != nil {
		t.Fatal(err)
	}
	// An old run must exist BEFORE the upgrade to prove preservation; insert it
	// raw because store reads reference post-v12 columns.
	if _, err = pool.Exec(ctx, `INSERT INTO app.runs(id,deployment,owner_id,request_key,input_hash,company_code,source_mode,status,input_contract,pipeline_kind,market,history_request) VALUES('old-history-row','research-upgrade','alice','old-history-row','612f...','600519','online','succeeded','history.1','history_view','CN','{}'::jsonb)`); err != nil {
		t.Fatal("create old run", err)
	}
	var before, after string
	if err = pool.QueryRow(ctx, `SELECT (to_jsonb(r)-ARRAY['control_requested_at','forced_stop_at'])::text FROM app.runs r WHERE id='old-history-row'`).Scan(&before); err != nil {
		t.Fatal(err)
	}
	for i := 0; i < 2; i++ {
		if err = s.Migrate(ctx); err != nil {
			t.Fatal("upgrade/repeat migration", err)
		}
	}
	if err = pool.QueryRow(ctx, `SELECT (to_jsonb(r)-ARRAY['control_requested_at','forced_stop_at'])::text FROM app.runs r WHERE id='old-history-row'`).Scan(&after); err != nil || before != after {
		t.Fatal("upgrade changed original run", err)
	}
	if err = pool.QueryRow(ctx, `SELECT to_regclass('app.research_model_contexts') IS NULL,(SELECT max(version) FROM app.schema_versions)`).Scan(&missing, &version); err != nil || missing || version != 14 {
		t.Fatal("missing schema 10-13 upgrade", err)
	}
	var columns int
	if err = pool.QueryRow(ctx, `SELECT count(*) FROM information_schema.columns WHERE table_schema='app' AND table_name='research_model_contexts'`).Scan(&columns); err != nil || columns != 6 {
		t.Fatal("wrong context schema", err)
	}
}
