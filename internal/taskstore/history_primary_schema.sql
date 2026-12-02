-- v9: explicit, restart-safe migration; no legacy financial contents are copied.
CREATE TABLE app.history_monitor_migrations (
 legacy_monitor_id text PRIMARY KEY REFERENCES app.monitors(id),
 deployment text NOT NULL REFERENCES app.runtime_meta(deployment), owner_id text NOT NULL,
 was_enabled boolean NOT NULL,
 query_run_id text NOT NULL DEFAULT '', monitor_id text NOT NULL DEFAULT '',
 check_id text NOT NULL DEFAULT '', version_id text NOT NULL DEFAULT '', research_run_id text NOT NULL DEFAULT '',
 status text NOT NULL DEFAULT 'pending' CHECK(status IN
 ('pending','querying','checking','baseline_pending','awaiting_model_approval','researching','completed','display_only','failed','cancelled')),
 error_code text NOT NULL DEFAULT '', created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX history_monitor_migration_target ON app.history_monitor_migrations(deployment,monitor_id,status);
INSERT INTO app.schema_versions(version) VALUES(9);
