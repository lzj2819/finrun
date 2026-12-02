-- v11 adds the business-signal fingerprint beside effective_hash. Version
-- dedup moves to (signal_hash, state); the data fingerprint stays for audit.
-- Existing rows backfill to '' and keep deduping by effective_hash until the
-- first observation carrying a signal reuses them.
ALTER TABLE app.history_monitor_versions ADD COLUMN signal_hash text NOT NULL DEFAULT '';
CREATE INDEX IF NOT EXISTS history_monitor_versions_signal ON app.history_monitor_versions(monitor_id, signal_hash);
INSERT INTO app.schema_versions(version) VALUES(11);
