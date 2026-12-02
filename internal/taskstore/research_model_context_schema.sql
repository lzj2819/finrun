-- Additive upgrade for existing schema 9 databases; do not replay base DDL.
CREATE TABLE IF NOT EXISTS app.research_model_contexts (
  run_id text NOT NULL REFERENCES app.runs(id), model_step text NOT NULL,
  input_hash text NOT NULL CHECK(input_hash ~ '^[0-9a-f]{64}$'),
  context_ref text NOT NULL CHECK(context_ref ~ '^[0-9a-f]{64}$'),
  created_by_attempt text NOT NULL REFERENCES app.attempts(id),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY(run_id,model_step),
  FOREIGN KEY(run_id,context_ref) REFERENCES app.artifacts(run_id,sha256)
);
INSERT INTO app.schema_versions(version) VALUES(10) ON CONFLICT DO NOTHING;
