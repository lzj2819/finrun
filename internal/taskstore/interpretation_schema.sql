-- v13 (ADR-0033): the interpreter role raises the research send ceiling from
-- 6 to 7. Widen the used-check to the same 0..12 band the limit already uses;
-- the per-run ceiling stays enforced by BudgetFor + the watermarked counter.
ALTER TABLE app.runs DROP CONSTRAINT runs_model_budget_used_check;
ALTER TABLE app.runs ADD CONSTRAINT runs_model_budget_used_check
  CHECK (model_budget_used BETWEEN 0 AND 12);
ALTER TABLE app.history_live_validation_budget DROP CONSTRAINT history_live_validation_budget_max_sends_check;
ALTER TABLE app.history_live_validation_budget ADD CONSTRAINT history_live_validation_budget_max_sends_check
  CHECK (max_sends BETWEEN 18 AND 21);
ALTER TABLE app.history_live_validation_budget DROP CONSTRAINT history_live_validation_budget_sends_reserved_check;
ALTER TABLE app.history_live_validation_budget ADD CONSTRAINT history_live_validation_budget_sends_reserved_check
  CHECK (sends_reserved BETWEEN 0 AND 21);
INSERT INTO app.schema_versions(version) VALUES(13);
