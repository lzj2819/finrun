-- v12 hardens budget accounting, pipeline budget profiles, control timing
-- and forced-stop escalation.
CREATE EXTENSION IF NOT EXISTS btree_gist;
CREATE TABLE IF NOT EXISTS app.attempt_usage (
  attempt_id text NOT NULL REFERENCES app.attempts(id),
  seq bigint NOT NULL,
  from_ts timestamptz NOT NULL,
  to_ts timestamptz NOT NULL,
  microseconds bigint NOT NULL CHECK (microseconds > 0),
  reason text NOT NULL,
  PRIMARY KEY (attempt_id, seq),
  CHECK (from_ts < to_ts)
);
ALTER TABLE app.attempt_usage ADD CONSTRAINT attempt_usage_no_overlap
  EXCLUDE USING gist (attempt_id WITH =, tstzrange(from_ts, to_ts) WITH &&);

ALTER TABLE app.runs DROP CONSTRAINT runs_active_budget_us_check;
ALTER TABLE app.runs ADD CONSTRAINT runs_active_budget_us_check
  CHECK (active_budget_us BETWEEN 60000000 AND 3600000000);
ALTER TABLE app.runs DROP CONSTRAINT runs_model_budget_limit_check;
ALTER TABLE app.runs ADD CONSTRAINT runs_model_budget_limit_check
  CHECK (model_budget_limit BETWEEN 0 AND 12);

ALTER TABLE app.runs ADD COLUMN IF NOT EXISTS control_requested_at timestamptz;
ALTER TABLE app.runs ADD COLUMN IF NOT EXISTS forced_stop_at timestamptz;
INSERT INTO app.schema_versions(version) VALUES(12);
