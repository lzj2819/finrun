import hashlib
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"python"))
from finrun_data.sec_evidence_v4 import parse_document
from finrun_data.sec_retrieval_v4 import RetrievalSession
from finrun_agent.evidence_research_experimental import digest
from finrun_data.sec_evidence_search import EvidenceLimitError


def inputs():
    docs = []
    for year in (2024, 2025):
        raw = (f'<html><body><h1>Item 7 Discussion</h1><p>Revenue increased {year}.</p>'
               '<h1>Item 7A Market Risk</h1><p>Revenue revenue market risk.</p>'
               '<h1>Item 8 Financial Statements</h1><p>Amounts in millions USD.</p>'
               f'<table><tr><th rowspan="2" scope="row">Revenue</th><th id="yr" scope="col" colspan="2">{year}</th></tr>'
               '<tr><td headers="yr">10</td><td headers="yr">20<a href="#footnote">(1)</a></td></tr></table>'
               '<p id="footnote">(1) Excludes a discontinued operation.</p></body></html>').encode()
        docs.append(parse_document(raw, hashlib.sha256(raw).hexdigest()))
    return docs, {doc["document_sha256"]: f"{year}-09-28" for year, doc in zip((2024, 2025), docs)}


class StructureRetrievalTests(unittest.TestCase):
    def test_cell_geometry_unit_candidate_and_explicit_footnote(self):
        docs, periods = inputs(); doc = docs[0]
        table = next(block for block in doc["blocks"] if block["type"] == "table")
        structure = table["table_structure"]
        self.assertEqual(structure["row_count"], 2)
        self.assertEqual(structure["column_count"], 3)
        self.assertEqual(structure["grid"][0][0], structure["grid"][1][0])
        self.assertEqual(structure["grid"][0][1], structure["grid"][0][2])
        self.assertTrue(any(unit["association"] == "adjacent_candidate" for unit in table["unit_context"]))
        self.assertEqual(table["source_links"][0]["status"], "resolved")
        self.assertIn("Excludes", table["source_links"][0]["target_text"])
        self.assertEqual(table["period_context"]["status"], "source_mentions_only_not_actual_financial_periods")
        self.assertEqual(doc["source_offset_unit"], "decoded_unicode_characters")

    def test_oversized_span_preserves_source_and_unknown(self):
        raw = b'<table><tr><td colspan="999999">Original content must survive</td></tr></table>'
        doc = parse_document(raw, hashlib.sha256(raw).hexdigest())
        table = doc["blocks"][0]
        self.assertIn("Original content must survive", table["source_text"])
        self.assertEqual(table["table_structure"]["status"], "partial_geometry")
        self.assertEqual(table["table_structure"]["cells"][0]["status"], "unknown")
        with self.assertRaisesRegex(ValueError, "DOCUMENT_HASH_MISMATCH"): parse_document(raw, "wrong")

    def test_exact_item_filter_complete_table_context_and_restore(self):
        docs, periods = inputs(); hashes = [digest(doc) for doc in docs]
        session = RetrievalSession(docs, hashes, periods)
        sha = docs[0]["document_sha256"]
        candidates = session.search_evidence("revenue", sha, "Item 7")
        self.assertTrue(candidates)
        self.assertTrue(all(not any("7A" in name for name in row["section_path"]) for row in candidates))
        table = next(block for block in docs[0]["blocks"] if block["type"] == "table")
        result = session.get_table(sha, table["block_id"])
        self.assertTrue(any("Excludes" in block["source_text"] for block in result["blocks"]))
        saved = session.snapshot()
        restored = RetrievalSession(docs, hashes, periods, saved=saved, minimum_counts=saved["counts"])
        restored.get_table(sha, table["block_id"])
        self.assertEqual(restored.counts["reads"], session.counts["reads"])
        self.assertEqual(restored.counts["tools"], session.counts["tools"]+1)
        self.assertEqual(restored.catalog(), session.catalog())
        with self.assertRaisesRegex(ValueError, "LEDGER_ROLLBACK"):
            RetrievalSession(docs, hashes, periods, saved=saved, minimum_counts={**saved["counts"], "tools": saved["counts"]["tools"]+1})
        with self.assertRaises(EvidenceLimitError): restored.get_table(sha, table["block_id"], max_bytes=1)
        self.assertIn("coverage_insufficient", [row["status"] for row in restored.log])

    def test_cache_lookup_cannot_bypass_total_tool_budget(self):
        docs, periods = inputs(); session = RetrievalSession(docs, [digest(doc) for doc in docs], periods)
        sha = docs[0]["document_sha256"]
        for _ in range(32): session.search_evidence("revenue", sha, "Item 7")
        self.assertEqual(session.counts["searches"], 1)
        self.assertEqual(session.counts["tools"], 32)
        with self.assertRaises(EvidenceLimitError): session.search_evidence("revenue", sha, "Item 7")

    def test_filing_year_does_not_become_explanation_period(self):
        docs, periods, fiscal = [], {}, {}
        for year in (2024, 2025):
            raw = f'<h1>Item 7</h1><p>Sales increased during 2024 compared to 2023. Filing {year}.</p>'.encode()
            sha = hashlib.sha256(raw).hexdigest(); docs.append(parse_document(raw, sha))
            periods[sha] = f"{year}-09-28"; fiscal[sha] = year
        session = RetrievalSession(docs, [digest(doc) for doc in docs], periods, fiscal_years=fiscal)
        sha = docs[1]["document_sha256"]
        block = next(block for block in docs[1]["blocks"] if block["type"] == "paragraph")
        session.read_context(sha, block["block_id"])
        entry = session.catalog()[sha+":"+block["block_id"]]
        self.assertEqual(entry["filing_period"], "2025-09-28")
        self.assertEqual(entry["supported_periods"], ["2024-09-28"])


if __name__ == "__main__": unittest.main()
