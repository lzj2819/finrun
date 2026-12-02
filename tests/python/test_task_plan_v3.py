import hashlib
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))
from finrun_agent.evidence_research_experimental import Ledger
from finrun_data.cross_document_evidence import EvidenceSession
from finrun_data.sec_evidence import parse_html
from finrun_data.sec_evidence_search import content_hash
from finrun_data.task_evidence_v3 import TaskEvidence
from finrun_data.task_plan_v3 import validate_task_plan, parse_operation


class TaskPlanTests(unittest.TestCase):
    def fixture(self):
        docs, rows = [], []
        for year in (2024, 2025):
            raw = f'<h1>Item 7 Discussion</h1><p>Revenue increased in {year}.</p><p>Costs increased in {year}.</p>'.encode()
            h = hashlib.sha256(raw).hexdigest(); docs.append(parse_html(raw, h))
            rows.append({"cik": "0000000001", "raw_sha256": h, "report_period": f"{year}-12-31"})
        return docs, rows

    def test_planner_parameters_drive_actual_search(self):
        docs, rows = self.fixture(); periods = {r["raw_sha256"]: r["report_period"] for r in rows}
        logged = []
        for query in ("revenue increased", "costs increased"):
            plan = validate_task_plan({"questions": [], "search_requests": [{"query": query, "document_sha256": rows[0]["raw_sha256"], "section": "Item 7"}]}, {}, periods)
            task = TaskEvidence(EvidenceSession(docs, [content_hash(d) for d in docs], rows, Ledger()))
            self.assertFalse(task.execute_plan(plan["search_requests"]))
            logged.append(task.log[0]["query"])
        self.assertEqual(logged, ["revenue increased", "costs increased"])

    def test_invalid_source_extra_key_duplicate_json_and_limits(self):
        docs, rows = self.fixture(); periods = {r["raw_sha256"]: r["report_period"] for r in rows}
        valid = {"query": "revenue", "document_sha256": rows[0]["raw_sha256"], "section": "Item 7"}
        for operation in ({**valid, "document_sha256": "foreign"}, {**valid, "document_sha256": []},
                          {**valid, "section": {}}, {**valid, "secret": "unexpected"},
                          {**valid, "query": "revenue; execute"}, {**valid, "query": "   "}):
            with self.assertRaises(ValueError): validate_task_plan({"questions": [], "search_requests": [operation]}, {}, periods)
        with self.assertRaises(ValueError): validate_task_plan({"questions": [], "search_requests": [valid] * 7}, {}, periods)
        with self.assertRaisesRegex(ValueError, "DUPLICATE_OPERATION_KEY"):
            parse_operation('{"query":"a","query":"b"}', periods)
        with self.assertRaisesRegex(ValueError, "INVALID_OPERATION"):
            parse_operation(" " * 257, periods)


if __name__ == "__main__": unittest.main()
