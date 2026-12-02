-- v7: additive history contract; legacy financial inputs/baselines are untouched.
ALTER TABLE app.runs ADD COLUMN input_contract text NOT NULL DEFAULT 'legacy'
  CHECK(input_contract IN ('legacy','history.1'));
ALTER TABLE app.runs ADD COLUMN pipeline_kind text NOT NULL DEFAULT 'legacy_research'
  CHECK(pipeline_kind IN ('legacy_research','history_view','history_research'));
ALTER TABLE app.runs ADD COLUMN market text NOT NULL DEFAULT 'CN' CHECK(market IN ('CN','HK','US'));
ALTER TABLE app.runs ADD COLUMN security_id text NOT NULL DEFAULT '';
ALTER TABLE app.runs ADD COLUMN history_request jsonb NOT NULL DEFAULT '{}' CHECK(jsonb_typeof(history_request)='object');
ALTER TABLE app.runs ADD COLUMN history_receipt_ref text NOT NULL DEFAULT '';
ALTER TABLE app.runs ADD COLUMN analysis_ref text NOT NULL DEFAULT '';
ALTER TABLE app.runs DROP CONSTRAINT runs_company_code_check;
ALTER TABLE app.runs ADD CONSTRAINT runs_company_code_check CHECK(
  (input_contract='legacy' AND market='CN' AND pipeline_kind='legacy_research' AND company_code ~ '^[0-9]{6}$') OR
  (input_contract='history.1' AND pipeline_kind IN ('history_view','history_research') AND source_mode='online' AND (
    (market='CN' AND company_code ~ '^[0-9]{6}$') OR
    (market='HK' AND company_code ~ '^[0-9]{5}$') OR
    (market='US' AND company_code ~ '^[A-Z][A-Z0-9.-]{0,14}$'))));
ALTER TABLE app.runs DROP CONSTRAINT runs_exchange_hint_check;
ALTER TABLE app.runs ADD CONSTRAINT runs_exchange_hint_check CHECK(
  (market='CN' AND exchange_hint IN ('','SH','SZ')) OR (input_contract='history.1' AND market IN ('HK','US') AND exchange_hint=''));
ALTER TABLE app.runs DROP CONSTRAINT runs_deployment_owner_id_request_key_key;
ALTER TABLE app.runs ADD CONSTRAINT runs_request_contract_unique UNIQUE(deployment,owner_id,input_contract,request_key);

CREATE TABLE app.history_inputs (
  run_id text PRIMARY KEY REFERENCES app.runs(id),
  security_id text NOT NULL, market text NOT NULL CHECK(market IN ('CN','HK','US')),
  code text NOT NULL, exchange text NOT NULL, input_hash text NOT NULL CHECK(input_hash ~ '^[0-9a-f]{64}$'),
  observed_at timestamptz NOT NULL, mapping_version text NOT NULL,
  receipt_ref text NOT NULL CHECK(receipt_ref ~ '^[0-9a-f]{64}$'), receipt_size integer NOT NULL CHECK(receipt_size BETWEEN 1 AND 33554432),
  envelope_ref text NOT NULL CHECK(envelope_ref ~ '^[0-9a-f]{64}$'), envelope_size integer NOT NULL CHECK(envelope_size BETWEEN 1 AND 25165824),
  cache_state text NOT NULL CHECK(cache_state IN ('network','hit','explicit_version')),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX history_inputs_security ON app.history_inputs(market,security_id,observed_at DESC,run_id);

CREATE TABLE app.history_monitors (
  id text PRIMARY KEY, deployment text NOT NULL REFERENCES app.runtime_meta(deployment), owner_id text NOT NULL,
  market text NOT NULL CHECK(market IN ('CN','HK','US')), code text NOT NULL, exchange text NOT NULL,
  security_id text NOT NULL CHECK(security_id<>''), source_mode text NOT NULL DEFAULT 'online' CHECK(source_mode='online'),
  config jsonb NOT NULL CHECK(jsonb_typeof(config)='object'), config_hash text NOT NULL CHECK(config_hash ~ '^[0-9a-f]{64}$'),
  enabled boolean NOT NULL DEFAULT true, removed_at timestamptz,
  latest_discovered_version_id text NOT NULL DEFAULT '', latest_successful_version_id text NOT NULL DEFAULT '',
  last_checked_at timestamptz, last_success_at timestamptz,
  last_check_state text NOT NULL DEFAULT '', last_check_version_id text NOT NULL DEFAULT '',
  last_error_code text NOT NULL DEFAULT '', last_error_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE UNIQUE INDEX history_monitor_identity ON app.history_monitors(deployment,owner_id,market,security_id,config_hash) WHERE removed_at IS NULL;
CREATE TABLE app.history_monitor_submissions (
  deployment text NOT NULL REFERENCES app.runtime_meta(deployment), owner_id text NOT NULL, request_key text NOT NULL,
  input_hash text NOT NULL, monitor_id text NOT NULL REFERENCES app.history_monitors(id),
  PRIMARY KEY(deployment,owner_id,request_key)
);
CREATE TABLE app.history_monitor_checks (
  id text PRIMARY KEY, monitor_id text NOT NULL REFERENCES app.history_monitors(id),
  trigger text NOT NULL CHECK(trigger IN ('create','manual','startup','scheduled')),
  status text NOT NULL DEFAULT 'running' CHECK(status IN ('running','succeeded','failed')),
  started_at timestamptz NOT NULL DEFAULT clock_timestamp(),finished_at timestamptz,
  data_operation_id text NOT NULL, data_service_instance text NOT NULL DEFAULT '',
  result_ref text NOT NULL DEFAULT '',result_size integer NOT NULL DEFAULT 0 CHECK(result_size BETWEEN 0 AND 33554432),
  execution_exited boolean NOT NULL DEFAULT false,acked boolean NOT NULL DEFAULT false,service_exited boolean NOT NULL DEFAULT false,not_dispatched boolean NOT NULL DEFAULT false,
  version_id text NOT NULL DEFAULT '',error_code text NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX history_monitor_open_check ON app.history_monitor_checks(monitor_id) WHERE finished_at IS NULL;
CREATE TABLE app.history_monitor_versions (
  id text PRIMARY KEY,monitor_id text NOT NULL REFERENCES app.history_monitors(id),
  period_end date NOT NULL, period_seq integer NOT NULL CHECK(period_seq>0),
  observation_hash text NOT NULL CHECK(observation_hash ~ '^[0-9a-f]{64}$'),
  frozen_input_ref text NOT NULL CHECK(frozen_input_ref ~ '^[0-9a-f]{64}$'),frozen_input_size integer NOT NULL CHECK(frozen_input_size BETWEEN 1 AND 33554432),
  state text NOT NULL CHECK(state IN ('ready','waiting_data','eligibility_unconfirmed','financial_display_only')),
  discovered_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE(monitor_id,observation_hash),UNIQUE(monitor_id,period_end,period_seq)
);
CREATE TABLE app.history_monitor_analysis_slots (
  monitor_id text NOT NULL REFERENCES app.history_monitors(id),version_id text NOT NULL REFERENCES app.history_monitor_versions(id),
  config_hash text NOT NULL,active_run_id text NOT NULL DEFAULT '',successful_report_id text NOT NULL DEFAULT '',last_check_id text NOT NULL DEFAULT '',
  PRIMARY KEY(monitor_id,version_id,config_hash)
);
CREATE TABLE app.history_monitor_events (
  id bigserial PRIMARY KEY,monitor_id text NOT NULL REFERENCES app.history_monitors(id),event_key text NOT NULL,
  kind text NOT NULL,version_id text NOT NULL DEFAULT '',run_id text NOT NULL DEFAULT '',rule_id text NOT NULL DEFAULT '',
  payload jsonb NOT NULL DEFAULT '{}' CHECK(jsonb_typeof(payload)='object'),created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  UNIQUE(monitor_id,event_key)
);
CREATE TABLE app.history_rule_baselines (
  monitor_id text NOT NULL REFERENCES app.history_monitors(id),rule_id text NOT NULL CHECK(rule_id IN ('R-01','R-02','R-03','R-04')),
  comparison_scope text NOT NULL,rules_version text NOT NULL,version_id text NOT NULL REFERENCES app.history_monitor_versions(id),
  run_id text NOT NULL REFERENCES app.runs(id),period_end date NOT NULL,period_seq integer NOT NULL CHECK(period_seq>0),
  state text NOT NULL CHECK(state IN ('triggered','not_triggered')),evidence_hash text NOT NULL CHECK(evidence_hash ~ '^[0-9a-f]{64}$'),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),PRIMARY KEY(monitor_id,rule_id,comparison_scope,rules_version)
);
ALTER TABLE app.runs ADD COLUMN generation_rule_baselines jsonb NOT NULL DEFAULT '{}' CHECK(jsonb_typeof(generation_rule_baselines)='object');
ALTER TABLE app.reports ADD COLUMN history_rule_projection jsonb NOT NULL DEFAULT '{}' CHECK(jsonb_typeof(history_rule_projection)='object');
ALTER TABLE app.report_candidates ADD COLUMN history_rule_projection jsonb NOT NULL DEFAULT '{}' CHECK(jsonb_typeof(history_rule_projection)='object');
INSERT INTO app.schema_versions(version) VALUES(7);
