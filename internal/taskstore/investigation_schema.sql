-- v14 冻结证据 canary：仅内部带不可变输入引用的研究可使用 sample。
ALTER TABLE app.runs DROP CONSTRAINT runs_company_code_check;
ALTER TABLE app.runs ADD CONSTRAINT runs_company_code_check CHECK(
 (input_contract='legacy' AND market='CN' AND pipeline_kind='legacy_research' AND company_code ~ '^[0-9]{6}$') OR
 (input_contract='history.1' AND pipeline_kind IN ('history_view','history_research','history_check') AND source_mode='online' AND (
  (market='CN' AND company_code ~ '^[0-9]{6}$') OR (market='HK' AND company_code ~ '^[0-9]{5}$') OR (market='US' AND company_code ~ '^[A-Z][A-Z0-9.-]{0,14}$'))) OR
 (input_contract='history.1' AND pipeline_kind='history_research' AND source_mode='sample'
  AND jsonb_typeof(history_request->'investigation_input_ref')='object'
  AND ((market='CN' AND company_code ~ '^[0-9]{6}$') OR (market='HK' AND company_code ~ '^[0-9]{5}$') OR (market='US' AND company_code ~ '^[A-Z][A-Z0-9.-]{0,14}$'))));
INSERT INTO app.schema_versions(version) VALUES(14);
