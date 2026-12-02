import hashlib
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python"))
from finrun_data.sec_evidence import parse_html
from finrun_data.sec_evidence_search import EvidenceLimitError, EvidenceSearch, content_hash


def corpus():
    raw = b'<html><body><h1>Item 7 Management Discussion</h1><p>Revenue increased due to sales.</p><p>Revenue was limited by exchange rates.</p><table><tr><th>2024</th></tr><tr><td>123</td></tr></table></body></html>'
    return parse_html(raw, hashlib.sha256(raw).hexdigest())


class SearchTests(unittest.TestCase):
    def test_rank_log_read_and_coverage(self):
        doc = corpus()
        engine = EvidenceSearch([doc], [content_hash(doc)])
        results = engine.search_evidence("revenue sales", section="Management Discussion")
        self.assertEqual(results[0]["type"], "paragraph")
        self.assertEqual(len(engine.log[0]["ranked_candidates"]), 2)
        found = engine.read_section(doc["document_sha256"], "Item 7 Management Discussion")
        self.assertEqual(len(found), len(doc["blocks"]))
        self.assertEqual(engine.coverage()["unread_blocks"], 0)
        table = next(b for b in found if b["type"] == "table")
        self.assertEqual(engine.get_table(doc["document_sha256"], table["block_id"])["table"], table)

    def test_no_truncation_and_search_budget(self):
        doc = corpus()
        engine = EvidenceSearch([doc], [content_hash(doc)])
        with self.assertRaisesRegex(EvidenceLimitError, "COVERAGE_INSUFFICIENT"):
            engine.read_section(doc["document_sha256"], "Item 7 Management Discussion", max_bytes=1)
        self.assertEqual(engine.log[-1]["status"], "coverage_insufficient")
        self.assertEqual(engine.coverage()["read_blocks"], 0)
        for _ in range(8):
            engine.search_evidence("revenue")
        with self.assertRaisesRegex(EvidenceLimitError, "TOOL_BUDGET_EXCEEDED"):
            engine.search_evidence("revenue")

    def test_duplicate_headings_require_exact_locator(self):
        raw = b'<h1>Item 7</h1><p>First</p><h1>Item 7</h1><p>Second</p>'
        doc = parse_html(raw, hashlib.sha256(raw).hexdigest())
        engine = EvidenceSearch([doc], [content_hash(doc)])
        with self.assertRaisesRegex(ValueError, "SECTION_AMBIGUOUS"):
            engine.read_section(doc["document_sha256"], "Item 7")
        chosen = doc["sections"][1]["locator"]
        selected = engine.read_section(doc["document_sha256"], chosen)
        self.assertEqual([b["source_text"] for b in selected], ["Item 7", "Second"])

    def test_index_tamper_and_context(self):
        doc = corpus()
        expected = content_hash(doc)
        altered = corpus()
        altered["blocks"][1]["source_text"] = "altered"
        with self.assertRaisesRegex(ValueError, "INDEX_HASH_MISMATCH"):
            EvidenceSearch([altered], [expected])
        engine = EvidenceSearch([doc], [expected])
        block = doc["blocks"][1]
        read = engine.read_context(doc["document_sha256"], block["block_id"])
        self.assertEqual(len(read), 3)
        self.assertEqual(engine.coverage()["reads"], 1)
        self.assertTrue(engine.coverage()["unread_tables"])

    def test_heading_read_does_not_imply_whole_section_read(self):
        doc = corpus()
        engine = EvidenceSearch([doc], [content_hash(doc)])
        heading = doc["sections"][0]["locator"]
        engine.read_context(doc["document_sha256"], heading)
        status = engine.coverage()["sections"][0]
        self.assertEqual(status["status"], "partial")
        self.assertLess(status["read_blocks"], status["total_blocks"])
        engine.read_section(doc["document_sha256"], heading)
        self.assertEqual(engine.coverage()["sections"][0]["status"], "fully_read")

    def test_table_keeps_external_unit_and_candidate_footnote(self):
        raw = b'<h1>Item 7</h1><p>In millions</p><table><tr><td>2024</td><td>123</td></tr></table><p>(1) Adjustment</p>'
        doc = parse_html(raw, hashlib.sha256(raw).hexdigest())
        engine = EvidenceSearch([doc], [content_hash(doc)])
        table = next(b for b in doc["blocks"] if b["type"] == "table")
        bundle = engine.get_table(doc["document_sha256"], table["block_id"])
        self.assertEqual([b["source_text"] for b in bundle["context"]], ["In millions", "(1) Adjustment"])
        self.assertEqual(bundle["unit_association"], "unverified")
        self.assertEqual(bundle["footnote_association"], "unverified")
        with self.assertRaisesRegex(EvidenceLimitError, "COVERAGE_INSUFFICIENT"):
            engine.get_table(doc["document_sha256"], table["block_id"], max_bytes=1)


if __name__ == "__main__":
    unittest.main()
