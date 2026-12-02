import copy
import hashlib
import json
import subprocess
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))
from finrun_data.candidate_annotations import validate_candidates, assert_gold_eligible, validate_review_form


class CandidateTests(unittest.TestCase):
    def setUp(self):
        try:
            import lxml  # noqa: F401
        except ImportError:
            self.skipTest("lxml unavailable")
        self.temp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.docs = []
        for year in (2024, 2025):
            raw = b"<html><body><p>Net revenue 123</p></body></html>"
            manifest = json.dumps({"year": year}).encode()
            (self.root / f"{year}.html").write_bytes(raw)
            (self.root / f"{year}.json").write_bytes(manifest)
            self.docs.append({"cik": "0000000001", "accession": str(year), "report_period": f"{year}-12-31",
                              "raw_path": f"{year}.html", "manifest_path": f"{year}.json", "raw_sha256": hashlib.sha256(raw).hexdigest(),
                              "manifest_sha256": hashlib.sha256(manifest).hexdigest(), "official_url": "https://www.sec.gov/Archives/example"})
        text = "Net revenue 123"; text_hash = hashlib.sha256(text.encode()).hexdigest(); path = "/html/body/p"
        eid = "ev-" + hashlib.sha256(("2025|" + path + "|" + text_hash).encode()).hexdigest()
        ev = {"evidence_id": eid, "accession": "2025", "raw_sha256": self.docs[1]["raw_sha256"], "manifest_sha256": self.docs[1]["manifest_sha256"],
              "official_url": self.docs[1]["official_url"], "dom_xpath": path, "source_text_exact": text, "source_text_sha256": text_hash,
              "periods": ["2025-12-31"], "roles": ["support"], "table_context": None, "inline_context": None}
        self.card = {"question_id": "q1", "cik": "0000000001", "periods": ["2024-12-31", "2025-12-31"],
                     "candidate_answer_zh": "收入有变化", "scope": "合并", "limitations": ["待核实"], "prohibited_inferences": ["不猜因果"],
                     "annotation_origin": "agent_candidate", "human_review": "pending", "evidence": [ev], "support_refs": [eid],
                     "limiting_refs": [], "required_evidence_sets": [[eid]]}

    def check(self, card):
        return validate_candidates({"items": [card]}, {"items": self.docs}, self.root, ["q1"])

    def test_exact_source_and_pending_gold(self):
        self.assertEqual(self.check(self.card), [])
        with self.assertRaisesRegex(ValueError, "HUMAN_GOLD_REQUIRED"):
            assert_gold_eligible([self.card])

    def test_wrong_period_version_and_quote_are_rejected(self):
        card = copy.deepcopy(self.card); card["evidence"][0]["periods"] = ["2026-12-31"]
        self.assertTrue(any("period_mismatch" in x for x in self.check(card)))
        card = copy.deepcopy(self.card); card["evidence"][0]["accession"] = "2024"
        self.assertTrue(any("wrong_document" in x or "period_mismatch" in x for x in self.check(card)))
        card = copy.deepcopy(self.card); card["evidence"][0]["source_text_exact"] = "not source"
        self.assertTrue(any("quote_or_locator_mismatch" in x for x in self.check(card)))
        card = copy.deepcopy(self.card); card["evidence"][0]["dom_xpath"] = "/html/body/p[999]"
        self.assertTrue(any("quote_or_locator_mismatch" in x for x in self.check(card)))

    def test_partial_required_set_is_rejected(self):
        card = copy.deepcopy(self.card); card["required_evidence_sets"] = [[]]
        self.assertTrue(any("incomplete_required_set" in x for x in self.check(card)))

    def test_review_form_requires_bound_file_and_real_decision_fields(self):
        candidate = json.dumps({"items": [self.card]}).encode(); corpus = b"corpus"; schema = b"schema"
        form = {"candidate_bundle_sha256": hashlib.sha256(candidate).hexdigest(), "corpus_sha256": hashlib.sha256(corpus).hexdigest(),
                "schema_sha256": hashlib.sha256(schema).hexdigest(), "items": [{"question_id": "q1", "decision": "accept",
                "reviewer": "Reviewer", "reviewed_at": "2026-10-28T12:00:00+08:00"}]}
        self.assertEqual(validate_review_form(form, candidate, corpus, schema), [])
        self.assertTrue(any("binding_mismatch" in e for e in validate_review_form(form, candidate + b" ", corpus, schema)))
        form["items"][0]["decision"] = "edit"
        self.assertTrue(any("edit_details_required" in e for e in validate_review_form(form, candidate, corpus, schema)))
        form["items"][0]["decision"] = "reject"
        self.assertTrue(any("reject_reason_required" in e for e in validate_review_form(form, candidate, corpus, schema)))
        form["items"].append(copy.deepcopy(form["items"][0]))
        self.assertIn("question_set_mismatch", validate_review_form(form, candidate, corpus, schema))

    def test_generator_rejects_existing_output_before_writes(self):
        existing = self.root / "existing"; existing.mkdir()
        marker = existing / "keep.txt"; marker.write_text("unchanged", encoding="utf8")
        run = subprocess.run([sys.executable, str(ROOT / "scripts/build_evidence_candidate_cards.py"), str(existing)], capture_output=True)
        self.assertNotEqual(run.returncode, 0)
        self.assertEqual(marker.read_text(encoding="utf8"), "unchanged")
        self.assertEqual([p.name for p in existing.iterdir()], ["keep.txt"])


if __name__ == "__main__": unittest.main()
