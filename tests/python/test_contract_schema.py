"""Optional development checks for public JSON Schema, never tool dependencies."""

from __future__ import annotations

import json
from pathlib import Path
import unittest

try:
    from jsonschema import Draft202012Validator
    from referencing import Registry, Resource
except ImportError:
    Draft202012Validator = None

from test_financial_metrics import ROOT, invoke, sample


@unittest.skipIf(Draft202012Validator is None, "Optional development package jsonschema is not installed")
class SharedSchemaTests(unittest.TestCase):
    def setUp(self) -> None:
        self.schemas = {path.name: json.loads(path.read_text(encoding="utf-8")) for path in (ROOT / "contracts/schemas").glob("*.json")}
        self.registry = Registry().with_resources((schema["$id"], Resource.from_contents(schema)) for schema in self.schemas.values() if "$id" in schema)

    def test_schema_documents_and_sample_request_conform(self) -> None:
        for name, schema in self.schemas.items():
            with self.subTest(schema=name):
                Draft202012Validator.check_schema(schema)
        Draft202012Validator(self.schemas["tool-request.schema.json"], registry=self.registry).validate(sample())

    def test_brief_comparison_is_optional_but_requires_both_periods(self) -> None:
        validator = Draft202012Validator(self.schemas["financial-brief.schema.json"])
        brief = {
            "Version": "finrun-brief.1", "SourceHash": "a" * 64, "Digest": "b" * 64,
            "Title": "测试", "Company": "样例公司", "Period": "2025-06-30", "Provenance": "样例",
            "Findings": [], "Notices": [], "Questions": [], "Rows": [], "Sources": [],
        }
        validator.validate(brief)
        row = {
            "Label": "营业收入", "Prior": "1 CNY", "Current": "2 CNY", "Change": "增加 1 CNY",
            "Anchors": ["same_stage_revenue_2025-06-30", "same_stage_revenue_2024-06-30"],
        }
        brief["Comparison"] = {
            "Stage": "上半年", "Current": "2025-01-01 至 2025-06-30", "Prior": "2024-01-01 至 2024-06-30",
            "Currency": "CNY", "Highlights": 0, "Rows": [row],
        }
        validator.validate(brief)
        row["Anchors"][1] = row["Anchors"][0]
        self.assertFalse(validator.is_valid(brief))
        row["Anchors"].pop()
        self.assertFalse(validator.is_valid(brief))

    def test_actual_cli_success_and_failure_match_response_schema(self) -> None:
        validator = Draft202012Validator(self.schemas["tool-response.schema.json"], registry=self.registry)
        for raw in ((ROOT / "contracts/fixtures/tool_metrics_sample.json").read_bytes(), b"{}\n"):
            with self.subTest(success=raw != b"{}\n"):
                _, response = invoke(raw)
                validator.validate(response)

    def test_history_calculation_and_registered_tool_contracts(self) -> None:
        for schema_name, fixture_name in (("history-analysis.schema.json", "history-analysis-plan-controlled.json"), ("history-tool-request.schema.json", "history-tool-request-controlled.json")):
            validator = Draft202012Validator(self.schemas[schema_name], registry=self.registry)
            value = json.loads((ROOT / "contracts/fixtures" / fixture_name).read_text(encoding="utf-8"))
            validator.validate(value)
            if "analysis_input" in value:
                value["report_input"] = {}
                self.assertFalse(validator.is_valid(value), "ordinary calculation accepted report-only arguments")


if __name__ == "__main__":
    unittest.main()
