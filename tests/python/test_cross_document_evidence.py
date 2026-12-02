import hashlib
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))
from finrun_agent.evidence_research_experimental import Ledger
from finrun_data.cross_document_evidence import EvidenceSession, investigate, read_full_sections
from finrun_data.sec_evidence import parse_html
from finrun_data.sec_evidence_search import content_hash


def fixture():
    docs, records = [], []
    for year in (2024, 2025):
        raw = f'<h1>Item 7 Discussion</h1><p>Revenue sales increased {year}.</p><h1>Item 8 Financial Statements</h1><table><tr><th>Revenue</th><td>{year}</td></tr></table>'.encode()
        digest = hashlib.sha256(raw).hexdigest()
        docs.append(parse_html(raw, digest))
        records.append({"cik": "0000000001", "raw_sha256": digest, "report_period": f"{year}-12-31"})
    return docs, records


class CrossDocumentTests(unittest.TestCase):
    def test_no_oracle_input_and_versions(self):
        docs, records = fixture(); ledger = Ledger()
        session = EvidenceSession(docs, [content_hash(d) for d in docs], records, ledger)
        q = {"question_id": "0000000001-Q01", "question_zh": "收入变化", "periods": ["2024-12-31", "2025-12-31"]}
        with self.assertRaisesRegex(ValueError, "QUESTION_ONLY_CONTRACT"):
            investigate({**q, "answer": "oracle", "expected_dom": "/secret"}, session)
        with self.assertRaisesRegex(ValueError, "QUESTION_COMPANY_MISMATCH"):
            investigate({**q, "question_id": "0000000002-Q01"}, session)
        with self.assertRaisesRegex(ValueError, "QUESTION_PERIOD_MISMATCH"):
            investigate({**q, "periods": ["2023-12-31", "2025-12-31"]}, session)
        bad = [dict(r) for r in records]; bad[0]["cik"] = "0000000002"
        with self.assertRaisesRegex(ValueError, "DOCUMENT_IDENTITY_MISMATCH"):
            EvidenceSession(docs, [content_hash(d) for d in docs], bad, Ledger())
        out = investigate(q, session)
        self.assertIsNone(out["token_count"])
        self.assertTrue(all(x["document_sha256"] in {r["raw_sha256"] for r in records} for x in out["read_block_refs"]))

    def test_one_session_preserves_quotas_across_questions(self):
        docs, records = fixture(); ledger = Ledger()
        session = EvidenceSession(docs, [content_hash(d) for d in docs], records, ledger)
        base = {"question_zh": "收入", "periods": ["2024-12-31", "2025-12-31"]}
        outcomes = []
        for n in range(1, 5):
            result = investigate({**base, "question_id": f"0000000001-Q{n:02}"}, session)
            outcomes.append(result)
            if result["stopped_budget_exhausted"]:
                break
        self.assertTrue(outcomes[-1]["stopped_budget_exhausted"])
        self.assertLessEqual(session.engine.searches, 8)
        self.assertLessEqual(session.engine.reads, 12)
        self.assertLessEqual(ledger.tools, 32)
        self.assertGreater(ledger.tools, 0)

    def test_whole_section_baseline_enforces_same_contract_and_reports_failure(self):
        docs, records = fixture()
        session = EvidenceSession(docs, [content_hash(d) for d in docs], records, Ledger())
        q = {"question_id": "0000000001-Q01", "question_zh": "收入", "periods": ["2024-12-31", "2025-12-31"]}
        for invalid in ({**q, "question_id": "0000000001-Q11"}, {**q, "question_zh": " "}, {**q, "periods": []}):
            with self.assertRaises(ValueError): read_full_sections(invalid, session)
        out = read_full_sections(q, session)
        self.assertIn("coverage", out)
        self.assertIn("read_payload_bytes", out)
        self.assertIsNone(out["token_count"])
        self.assertLessEqual(out["ledger"]["tools"], 32)


if __name__ == "__main__": unittest.main()
