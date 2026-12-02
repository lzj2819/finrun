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


def setup():
    docs, metadata = [], []
    for year in (2024, 2025):
        raw = f'<h1>Item 7 Management Discussion</h1><p>Revenue sales increased {year}.</p><p>Costs offset changes.</p>'.encode()
        digest = hashlib.sha256(raw).hexdigest()
        docs.append(parse_html(raw, digest)); metadata.append({"cik": "0000000001", "raw_sha256": digest, "report_period": f"{year}-12-31"})
    ledger = Ledger()
    return TaskEvidence(EvidenceSession(docs, [content_hash(x) for x in docs], metadata, ledger)), metadata


class TaskEvidenceTests(unittest.TestCase):
    def test_neighbor_read_reuses_original_bundle(self):
        task, docs = setup(); doc = docs[0]["raw_sha256"]
        first = task.search("revenue sales", doc, "Item 7")
        task.read(doc, first[0]["block_id"])
        other = task.search("costs", doc, "Item 7")
        prior = task.session.ledger.tools
        task.read(doc, other[0]["block_id"])
        self.assertEqual(task.session.ledger.tools, prior)
        self.assertEqual(task.log[-1]["scope"], "original_read_bundle_not_recentered")
        self.assertEqual(task.duplicate_reads_avoided, 1)

    def test_unread_budget_reserve_and_unexecuted_requests_recorded(self):
        task, docs = setup(); doc = docs[0]["raw_sha256"]
        task.session.engine.reads = 10
        requests = [{"query": "revenue sales", "document_sha256": doc, "section": "Item 7"}]
        failures = task.execute_plan(requests)
        self.assertEqual(failures[0]["code"], "READ_DEFERRED_BUDGET_RESERVE")
        self.assertTrue(failures[0]["unread_candidate_ids"])
        task, docs = setup(); task.session.ledger.tools = 32
        requests = [{"query": "revenue sales", "document_sha256": docs[0]["raw_sha256"], "section": "Item 7"},
                    {"query": "cost changes", "document_sha256": docs[1]["raw_sha256"], "section": "Item 7"}]
        self.assertEqual([e["code"] for e in task.execute_plan(requests)], ["BUDGET_EXHAUSTED", "NOT_EXECUTED_BUDGET"])


if __name__ == "__main__": unittest.main()
