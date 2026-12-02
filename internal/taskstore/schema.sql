CREATE SCHEMA IF NOT EXISTS app;
CREATE TABLE IF NOT EXISTS app.schema_versions (
  version integer PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE IF NOT EXISTS app.runtime_meta (
  deployment text PRIMARY KEY, active_attempt_id text,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE IF NOT EXISTS app.runs (
  id text PRIMARY KEY, deployment text NOT NULL REFERENCES app.runtime_meta(deployment),
  owner_id text NOT NULL, request_key text NOT NULL, input_hash text NOT NULL,
  company_code text NOT NULL CHECK (company_code ~ '^[0-9]{6}$'),
  exchange_hint text NOT NULL DEFAULT '' CHECK (exchange_hint IN ('','SH','SZ')),
  source_mode text NOT NULL CHECK (source_mode IN ('online','sample')),
  status text NOT NULL CHECK (status IN ('queued','starting','running','paused','checkpoint_ready','succeeded','failed','interrupted','cancelled')),
  control_intent text NOT NULL DEFAULT '' CHECK(control_intent IN ('','pause','cancel')),
  version_pins jsonb NOT NULL DEFAULT '{}' CHECK(jsonb_typeof(version_pins)='object'),
  recovery_block_reason text NOT NULL DEFAULT '',
  queued_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(), updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  epoch bigint NOT NULL DEFAULT 0, event_seq bigint NOT NULL DEFAULT 0,
  snapshot_ref text NOT NULL DEFAULT '', candidate_ref text NOT NULL DEFAULT '',
  report_ref text NOT NULL DEFAULT '', report_quality text NOT NULL DEFAULT '' CHECK(report_quality IN ('','complete','partial')),
  active_elapsed_us bigint NOT NULL DEFAULT 0 CHECK (active_elapsed_us >= 0),
  active_budget_us bigint NOT NULL DEFAULT 600000000 CHECK (active_budget_us=600000000),
  model_budget_used integer NOT NULL DEFAULT 0 CHECK (model_budget_used BETWEEN 0 AND 12),
  model_budget_limit integer NOT NULL DEFAULT 6 CHECK (model_budget_limit BETWEEN 0 AND 12),
  UNIQUE(deployment, owner_id, request_key)
);
CREATE INDEX IF NOT EXISTS runs_queue ON app.runs(deployment,queued_at,id) WHERE status='queued';
CREATE INDEX IF NOT EXISTS runs_owner ON app.runs(deployment,owner_id,created_at DESC,id);
ALTER TABLE app.runs ADD COLUMN IF NOT EXISTS exchange_hint text NOT NULL DEFAULT '' CHECK (exchange_hint IN ('','SH','SZ'));
ALTER TABLE app.runs ADD COLUMN IF NOT EXISTS report_ref text NOT NULL DEFAULT '';
ALTER TABLE app.runs ADD COLUMN IF NOT EXISTS report_quality text NOT NULL DEFAULT '' CHECK(report_quality IN ('','complete','partial'));
ALTER TABLE app.runs ADD COLUMN IF NOT EXISTS control_intent text NOT NULL DEFAULT '' CHECK(control_intent IN ('','pause','cancel'));
ALTER TABLE app.runs ADD COLUMN IF NOT EXISTS version_pins jsonb NOT NULL DEFAULT '{}' CHECK(jsonb_typeof(version_pins)='object');
ALTER TABLE app.runs ADD COLUMN IF NOT EXISTS recovery_block_reason text NOT NULL DEFAULT '';
ALTER TABLE app.runs ADD COLUMN IF NOT EXISTS origin text NOT NULL DEFAULT 'manual' CHECK(origin IN ('manual','monitor'));
ALTER TABLE app.runs ADD COLUMN IF NOT EXISTS monitor_id text NOT NULL DEFAULT '';
ALTER TABLE app.runs ADD COLUMN IF NOT EXISTS monitor_version_id text NOT NULL DEFAULT '';
ALTER TABLE app.runs ADD COLUMN IF NOT EXISTS frozen_input_ref text NOT NULL DEFAULT '';
ALTER TABLE app.runs ADD COLUMN IF NOT EXISTS frozen_input_size integer NOT NULL DEFAULT 0 CHECK(frozen_input_size BETWEEN 0 AND 33554432);
ALTER TABLE app.runs ADD COLUMN IF NOT EXISTS comparison_baseline_report_id text NOT NULL DEFAULT '';
ALTER TABLE app.runs DROP CONSTRAINT IF EXISTS runs_status_check;
ALTER TABLE app.runs ADD CONSTRAINT runs_status_check CHECK (status IN ('queued','starting','running','paused','checkpoint_ready','succeeded','failed','interrupted','cancelled'));
CREATE TABLE IF NOT EXISTS app.attempts (
  id text PRIMARY KEY, run_id text NOT NULL REFERENCES app.runs(id), epoch bigint NOT NULL,
  token_hash text NOT NULL, status text NOT NULL CHECK(status IN ('starting','running','exited')),
  worker_name text NOT NULL DEFAULT '', worker_image text NOT NULL DEFAULT '', worker_id text NOT NULL DEFAULT '',
  create_intent_at timestamptz, created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  started_at timestamptz, accounted_through timestamptz, exited_at timestamptz,
  exit_proof jsonb, UNIQUE(run_id,epoch)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_live_attempt_per_run ON app.attempts(run_id) WHERE status<>'exited';
CREATE TABLE IF NOT EXISTS app.run_events (
  run_id text NOT NULL REFERENCES app.runs(id), seq bigint NOT NULL,
  kind text NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  payload jsonb NOT NULL DEFAULT '{}', PRIMARY KEY(run_id,seq)
);
CREATE TABLE IF NOT EXISTS app.operations (
  id text PRIMARY KEY, run_id text NOT NULL REFERENCES app.runs(id),
  attempt_id text NOT NULL REFERENCES app.attempts(id), logical_key text NOT NULL,
  physical_id text NOT NULL, kind text NOT NULL CHECK(kind IN ('data','tool','model')),
  input_hash text NOT NULL, status text NOT NULL CHECK(status IN ('running','completed','failed','unknown')),
  result_ref text NOT NULL DEFAULT '', service_instance_id text NOT NULL DEFAULT '',
  execution_exited boolean NOT NULL DEFAULT false, created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  completed_at timestamptz, recovery_block_reason text NOT NULL DEFAULT '', UNIQUE(run_id,logical_key), UNIQUE(physical_id)
);
ALTER TABLE app.operations ADD COLUMN IF NOT EXISTS recovery_block_reason text NOT NULL DEFAULT '';
CREATE TABLE IF NOT EXISTS app.operation_history (
  physical_id text PRIMARY KEY, operation_id text NOT NULL, run_id text NOT NULL REFERENCES app.runs(id),
  attempt_id text NOT NULL, execution jsonb NOT NULL,
  archived_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE IF NOT EXISTS app.artifacts (
  run_id text NOT NULL REFERENCES app.runs(id), sha256 text NOT NULL CHECK(sha256 ~ '^[0-9a-f]{64}$'),
  size_bytes bigint NOT NULL CHECK(size_bytes>=0 AND size_bytes<=33554432),
  kind text NOT NULL, attempt_id text NOT NULL REFERENCES app.attempts(id),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(), PRIMARY KEY(run_id,sha256)
);
CREATE TABLE IF NOT EXISTS app.steps (
  run_id text NOT NULL REFERENCES app.runs(id), step_id text NOT NULL,
  input_hash text NOT NULL CHECK(input_hash ~ '^[0-9a-f]{64}$'),
  attempt_id text NOT NULL REFERENCES app.attempts(id), epoch bigint NOT NULL,
  token_hash text NOT NULL CHECK(token_hash ~ '^[0-9a-f]{64}$'),
  status text NOT NULL DEFAULT 'granted' CHECK(status IN ('granted','completed')),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY(run_id,step_id)
);
CREATE TABLE IF NOT EXISTS app.report_candidates (
  run_id text PRIMARY KEY REFERENCES app.runs(id), attempt_id text NOT NULL REFERENCES app.attempts(id),
  epoch bigint NOT NULL, json_ref text NOT NULL, markdown_ref text NOT NULL,
  snapshot_ref text NOT NULL, quality text NOT NULL CHECK(quality IN ('complete','partial')),
  model_ref text NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  FOREIGN KEY(run_id,json_ref) REFERENCES app.artifacts(run_id,sha256),
  FOREIGN KEY(run_id,markdown_ref) REFERENCES app.artifacts(run_id,sha256),
  FOREIGN KEY(run_id,snapshot_ref) REFERENCES app.artifacts(run_id,sha256),
  FOREIGN KEY(run_id,model_ref) REFERENCES app.artifacts(run_id,sha256)
);
CREATE TABLE IF NOT EXISTS app.reports (
  run_id text PRIMARY KEY REFERENCES app.runs(id), attempt_id text NOT NULL REFERENCES app.attempts(id),
  epoch bigint NOT NULL, json_ref text NOT NULL, markdown_ref text NOT NULL,
  snapshot_ref text NOT NULL, quality text NOT NULL CHECK(quality IN ('complete','partial')),
  model_ref text NOT NULL, published_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  FOREIGN KEY(run_id,json_ref) REFERENCES app.artifacts(run_id,sha256),
  FOREIGN KEY(run_id,markdown_ref) REFERENCES app.artifacts(run_id,sha256),
  FOREIGN KEY(run_id,snapshot_ref) REFERENCES app.artifacts(run_id,sha256),
  FOREIGN KEY(run_id,model_ref) REFERENCES app.artifacts(run_id,sha256)
);
ALTER TABLE app.report_candidates ADD COLUMN IF NOT EXISTS rule_states jsonb NOT NULL DEFAULT '{}' CHECK(jsonb_typeof(rule_states)='object');
ALTER TABLE app.report_candidates ADD COLUMN IF NOT EXISTS comparison_scope text NOT NULL DEFAULT '';
ALTER TABLE app.report_candidates ADD COLUMN IF NOT EXISTS comparison_baseline_report_id text NOT NULL DEFAULT '';
ALTER TABLE app.reports ADD COLUMN IF NOT EXISTS rule_states jsonb NOT NULL DEFAULT '{}' CHECK(jsonb_typeof(rule_states)='object');
ALTER TABLE app.reports ADD COLUMN IF NOT EXISTS comparison_scope text NOT NULL DEFAULT '';
ALTER TABLE app.reports ADD COLUMN IF NOT EXISTS comparison_baseline_report_id text NOT NULL DEFAULT '';
CREATE TABLE IF NOT EXISTS app.monitors (
  id text PRIMARY KEY, deployment text NOT NULL REFERENCES app.runtime_meta(deployment),
  owner_id text NOT NULL, company_code text NOT NULL CHECK(company_code ~ '^[0-9]{6}$'),
  exchange_hint text NOT NULL DEFAULT '' CHECK(exchange_hint IN ('','SH','SZ')),
  source_mode text NOT NULL CHECK(source_mode IN ('online','sample')),
  enabled boolean NOT NULL DEFAULT true, removed_at timestamptz,
  workflow_version text NOT NULL, rules_version text NOT NULL, analysis_version text NOT NULL,
  latest_discovered_version_id text NOT NULL DEFAULT '', latest_successful_version_id text NOT NULL DEFAULT '',
  baseline_report_id text NOT NULL DEFAULT '', baseline_version_id text NOT NULL DEFAULT '',
  last_checked_at timestamptz, last_success_at timestamptz,
  last_check_state text NOT NULL DEFAULT '', last_check_version_id text NOT NULL DEFAULT '', last_error_code text NOT NULL DEFAULT '', last_error_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(), updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE UNIQUE INDEX IF NOT EXISTS one_current_monitor ON app.monitors(deployment,owner_id,company_code,source_mode) WHERE removed_at IS NULL;
CREATE TABLE IF NOT EXISTS app.monitor_submissions (
  deployment text NOT NULL REFERENCES app.runtime_meta(deployment), owner_id text NOT NULL,
  request_key text NOT NULL, input_hash text NOT NULL, monitor_id text NOT NULL REFERENCES app.monitors(id),
  PRIMARY KEY(deployment,owner_id,request_key)
);
CREATE TABLE IF NOT EXISTS app.monitor_checks (
  id text PRIMARY KEY, monitor_id text NOT NULL REFERENCES app.monitors(id),
  trigger text NOT NULL CHECK(trigger IN ('create','manual','startup','scheduled')),
  status text NOT NULL DEFAULT 'running' CHECK(status IN ('running','succeeded','failed')),
  started_at timestamptz NOT NULL DEFAULT clock_timestamp(), finished_at timestamptz,
  data_operation_id text NOT NULL DEFAULT '', data_service_instance_id text NOT NULL DEFAULT '',
  result_ref text NOT NULL DEFAULT '', result_size integer NOT NULL DEFAULT 0 CHECK(result_size BETWEEN 0 AND 33554432), execution_exited boolean NOT NULL DEFAULT false,
  acked boolean NOT NULL DEFAULT false, service_exited boolean NOT NULL DEFAULT false, not_dispatched boolean NOT NULL DEFAULT false,
  version_id text NOT NULL DEFAULT '', error_code text NOT NULL DEFAULT '', result_hash text NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_monitor_check ON app.monitor_checks(monitor_id) WHERE finished_at IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS unique_monitor_data_operation ON app.monitor_checks(data_operation_id) WHERE data_operation_id<>'';
CREATE TABLE IF NOT EXISTS app.monitor_versions (
  id text PRIMARY KEY, monitor_id text NOT NULL REFERENCES app.monitors(id), period_end date NOT NULL,
  announcement_identity text NOT NULL, announcement_revision text NOT NULL DEFAULT '',
  effective_hash text NOT NULL DEFAULT '', frozen_input_ref text NOT NULL DEFAULT '',
  frozen_input_size integer NOT NULL DEFAULT 0 CHECK(frozen_input_size BETWEEN 0 AND 33554432),
  state text NOT NULL CHECK(state IN ('ready','waiting_data','revision_unconfirmed')),
  period_seq bigint NOT NULL DEFAULT 0 CHECK(period_seq>=0),
  discovered_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  CHECK((state='ready' AND effective_hash ~ '^[0-9a-f]{64}$' AND period_seq>0) OR (state<>'ready' AND effective_hash='' AND period_seq=0))
);
CREATE UNIQUE INDEX IF NOT EXISTS monitor_canonical_ready_version ON app.monitor_versions(monitor_id,period_end,effective_hash) WHERE state='ready';
CREATE UNIQUE INDEX IF NOT EXISTS monitor_waiting_identity ON app.monitor_versions(monitor_id,period_end,announcement_identity,announcement_revision,state) WHERE state<>'ready';
CREATE TABLE IF NOT EXISTS app.monitor_analysis_slots (
  monitor_id text NOT NULL REFERENCES app.monitors(id), version_id text NOT NULL REFERENCES app.monitor_versions(id),
  config_hash text NOT NULL, active_run_id text NOT NULL DEFAULT '', successful_report_id text NOT NULL DEFAULT '', last_check_id text NOT NULL DEFAULT '',
  PRIMARY KEY(monitor_id,version_id,config_hash)
);
CREATE TABLE IF NOT EXISTS app.monitor_events (
  id bigserial PRIMARY KEY, monitor_id text NOT NULL REFERENCES app.monitors(id),
  event_key text NOT NULL, kind text NOT NULL, version_id text NOT NULL DEFAULT '', run_id text NOT NULL DEFAULT '',
  baseline_report_id text NOT NULL DEFAULT '', rule_id text NOT NULL DEFAULT '',
  payload jsonb NOT NULL DEFAULT '{}', created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE(monitor_id,event_key)
);
INSERT INTO app.schema_versions(version) VALUES(1) ON CONFLICT DO NOTHING;
INSERT INTO app.schema_versions(version) VALUES(2) ON CONFLICT DO NOTHING;
INSERT INTO app.schema_versions(version) VALUES(3) ON CONFLICT DO NOTHING;
INSERT INTO app.schema_versions(version) VALUES(4) ON CONFLICT DO NOTHING;
INSERT INTO app.schema_versions(version) VALUES(5) ON CONFLICT DO NOTHING;

ALTER TABLE app.runs ADD COLUMN IF NOT EXISTS retry_of text NOT NULL DEFAULT '';
CREATE INDEX IF NOT EXISTS runs_retry_parent ON app.runs(deployment,owner_id,retry_of) WHERE retry_of<>'';
INSERT INTO app.schema_versions(version) VALUES(6) ON CONFLICT DO NOTHING;
