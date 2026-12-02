-- v8 keeps source-check execution in the shared durable queue/worker ledger.
ALTER TABLE app.runs DROP CONSTRAINT runs_pipeline_kind_check;
ALTER TABLE app.runs ADD CONSTRAINT runs_pipeline_kind_check CHECK(pipeline_kind IN ('legacy_research','history_view','history_research','history_check'));
ALTER TABLE app.runs DROP CONSTRAINT runs_company_code_check;
ALTER TABLE app.runs ADD CONSTRAINT runs_company_code_check CHECK(
 (input_contract='legacy' AND market='CN' AND pipeline_kind='legacy_research' AND company_code ~ '^[0-9]{6}$') OR
 (input_contract='history.1' AND pipeline_kind IN ('history_view','history_research','history_check') AND source_mode='online' AND (
 (market='CN' AND company_code ~ '^[0-9]{6}$') OR (market='HK' AND company_code ~ '^[0-9]{5}$') OR (market='US' AND company_code ~ '^[A-Z][A-Z0-9.-]{0,14}$'))));
ALTER TABLE app.history_monitor_checks ADD COLUMN check_run_id text NOT NULL DEFAULT '';
ALTER TABLE app.history_monitors ADD COLUMN pending_trigger text NOT NULL DEFAULT '' CHECK(pending_trigger IN ('','create','startup','scheduled'));
ALTER TABLE app.history_monitor_versions ADD COLUMN effective_hash text NOT NULL DEFAULT '';
ALTER TABLE app.history_monitor_versions ADD COLUMN rule_projection jsonb NOT NULL DEFAULT '{}' CHECK(jsonb_typeof(rule_projection)='object');
CREATE TABLE app.history_live_validation_budget (
 scope text PRIMARY KEY, max_runs integer NOT NULL CHECK(max_runs=3),max_sends integer NOT NULL CHECK(max_sends BETWEEN 18 AND 21),
 sends_reserved integer NOT NULL DEFAULT 0 CHECK(sends_reserved BETWEEN 0 AND 21),
 approval_ref text NOT NULL,created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE app.history_live_validation_runs (
 run_id text PRIMARY KEY REFERENCES app.runs(id),scope text NOT NULL REFERENCES app.history_live_validation_budget(scope),
 market text NOT NULL CHECK(market IN ('CN','HK','US')),created_at timestamptz NOT NULL DEFAULT clock_timestamp(),UNIQUE(scope,market)
);
INSERT INTO app.schema_versions(version) VALUES(8);
