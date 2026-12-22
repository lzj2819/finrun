from archive_support import require_archive
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"python"))
from finrun_data.evidence_comparability_v4 import compare_filings


class ComparabilityTests(unittest.TestCase):
    def inputs(self):
        require_archive(ROOT / 'artifacts/validation/financial-evidence-parser-20261028-r5')
        corpus = json.loads((ROOT/"docs/evaluation/financial-evidence-20261028/document-corpus.v1.json").read_text(encoding="utf8"))
        alignment = json.loads((ROOT/"artifacts/validation/financial-evidence-parser-20261028-r5/aapl-alignment-v3.json").read_text(encoding="utf8"))
        return alignment, [row for row in corpus["items"] if row["ticker"] == "AAPL"]

    def test_actual_three_overlapping_fields_not_whole_filing_claim(self):
        alignment, docs = self.inputs(); result = compare_filings(alignment, docs)
        self.assertEqual(sum(row["state"] == "matched" for row in result["items"]), 3)
        self.assertFalse(result["changed_comparative"])
        self.assertIn("does not prove", result["scope"])

    def test_late_disclosure_version_and_changed_comparative(self):
        alignment, docs = self.inputs()
        changed = copy.deepcopy(alignment)
        target = next(row for row in changed["filings"][-1]["results"] if row["status"] == "aligned" and row["period_end"] == "2024-09-28")
        target["value_decimal"] = str(int(target["value_decimal"])+1)
        self.assertTrue(compare_filings(changed, docs)["changed_comparative"])
        for mode in ("late", "version"):
            changed = copy.deepcopy(alignment)
            row = next(row for row in changed["filings"][0]["results"] if row["status"] == "aligned")
            if mode == "late": row["source_row"]["filed"] = "2099-01-01"
            else: row["document_sha256"] = "foreign"
            with self.assertRaisesRegex(ValueError, "FACT_NOT_BOUND"): compare_filings(changed, docs)


if __name__ == "__main__": unittest.main()
