import sys
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))
sys.path.insert(0, str(ROOT / "scripts"))
from finrun_data.candidate_locator import locate_source_block
from diagnose_candidate_retrieval_v2 import complete_set_status


class CandidateLocatorTests(unittest.TestCase):
    def test_short_value_binds_correct_document_and_table(self):
        blocks = {}
        for doc, number, value in (("a", 1, "123"), ("a", 2, "123"), ("b", 2, "123")):
            path = f"/html[1]/body[1]/table[{number}]"
            blocks[(doc, path)] = {"dom_locator": path, "source_text": "Heading " + value}
        evidence = {"evidence_id": "e1", "raw_sha256": "a", "dom_xpath": "/html/body/table[2]/tr/td", "source_text_exact": "123"}
        self.assertEqual(locate_source_block(evidence, blocks, set())["status"], "unresolved_source_not_verified")
        result = locate_source_block(evidence, blocks, {"e1"})
        self.assertEqual((result["document_sha256"], result["block_id"]), ("a", "/html[1]/body[1]/table[2]"))
        evidence["source_text_exact"] = "12,3"
        self.assertEqual(locate_source_block(evidence, blocks, {"e1"})["status"], "unresolved_text_mismatch")

    def test_only_whitespace_difference_allowed(self):
        path = "/html[1]/body[1]/table[1]"
        blocks = {("a", path): {"dom_locator": path, "source_text": "Total $ 123  (45)"}}
        evidence = {"evidence_id": "e1", "raw_sha256": "a", "dom_xpath": "/html/body/table/tr", "source_text_exact": "Total$123(45)"}
        self.assertEqual(locate_source_block(evidence, blocks, {"e1"})["status"], "mapped_dom_and_text")
        evidence["source_text_exact"] = "Total$12345"
        self.assertEqual(locate_source_block(evidence, blocks, {"e1"})["status"], "unresolved_text_mismatch")

    def test_missing_limiting_evidence_is_not_complete(self):
        mapping = {"support": {"status": "mapped_dom_and_text", "document_sha256": "a", "block_id": "x"},
                   "counter": {"status": "mapped_dom_and_text", "document_sha256": "a", "block_id": "y"}}
        self.assertEqual(complete_set_status([["support", "counter"]], mapping, {("a", "x")}), ["incomplete"])
        mapping["counter"] = {"status": "unresolved_text_mismatch"}
        self.assertEqual(complete_set_status([["support", "counter"]], mapping, {("a", "x")}), ["unresolved"])

    def test_cli_rejects_forged_source_locator_before_mapping(self):
        source = ROOT / "artifacts/validation/financial-evidence-candidates-20261028-r7/candidates.json"
        indices = ROOT / "artifacts/validation/financial-evidence-parser-20261028-r5"
        from archive_support import require_archive
        require_archive(source.parent)
        require_archive(indices)
        with tempfile.TemporaryDirectory(dir=ROOT, ignore_cleanup_errors=True) as folder:
            folder = Path(folder)
            bundle = json.loads(source.read_text(encoding="utf8"))
            bundle["items"][0]["evidence"][0]["dom_xpath"] = "/html/body/div[999999]/table/tr/td"
            fake = folder / "forged.json"; fake.write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf8")
            out = folder / "diagnostic.json"
            result = subprocess.run([sys.executable, str(ROOT / "scripts/diagnose_candidate_retrieval_v3.py"), str(fake), str(indices), str(out)], capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b"CANDIDATE_SOURCE_VALIDATION_FAILED", result.stderr)
            self.assertFalse(out.exists())


if __name__ == "__main__": unittest.main()
