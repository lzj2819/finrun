import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class ComparisonTests(unittest.TestCase):
    def run_case(self, questions, results):
        with tempfile.TemporaryDirectory(dir=ROOT) as folder:
            folder = Path(folder)
            (folder / "q.json").write_text(json.dumps({"items": questions}), encoding="utf-8")
            (folder / "r.json").write_text(json.dumps({"items": results}), encoding="utf-8")
            subprocess.run([sys.executable, str(ROOT / "scripts/prepare_evidence_comparison.py"),
                            str(folder / "q.json"), str(folder / "r.json"), str(folder / "out.json")], check=True)
            return json.loads((folder / "out.json").read_text(encoding="utf-8"))

    def test_pending_is_not_scored(self):
        q = [{"id": "q1", "annotation_status": "pending", "review_status": "pending"}]
        self.assertEqual(self.run_case(q, [])["status"], "not_evaluated")

    def test_reviewed_paired_recall_and_mismatch(self):
        q = [{"id": "q1", "annotation_status": "complete", "review_status": "complete", "annotation_origin": "human_reviewed", "human_review": "approved", "required_evidence_sets": [["a", "b"]]}]
        common = {"question_id": "q1", "human_review_status": "complete", "status": "complete",
                  "document_set_hash": "d", "fact_snapshot_hash": "f", "model_version": "m",
                  "output_contract": "v", "send_limit": 6, "token_limit": 100}
        b = {**common, "scheme": "B", "ranked_evidence_refs": ["a"]}
        c = {**common, "scheme": "C", "ranked_evidence_refs": ["a", "b"]}
        result = self.run_case(q, [b, c])
        self.assertEqual(result["scores"]["B"]["macro_required_block_recall_at_5"], 0.5)
        self.assertEqual(result["scores"]["B"]["complete_set_hits"], 0)
        self.assertEqual(result["scores"]["C"]["complete_set_hits"], 1)
        c["model_version"] = "different"
        self.assertEqual(self.run_case(q, [b, c])["status"], "not_evaluated")
        c["model_version"] = "m"; q[0]["annotation_origin"] = "agent_candidate"
        self.assertEqual(self.run_case(q, [b, c])["status"], "not_evaluated")

    def test_candidate_shape_cannot_become_gold_by_status_edits(self):
        q = [{"question_id": "q1", "annotation_status": "complete", "review_status": "complete", "human_review": "approved",
              "annotation_origin": "agent_candidate", "required_evidence_sets": [["e1"]]}]
        r = [{"question_id": "q1", "scheme": "B"}]
        self.assertEqual(self.run_case(q, r)["status"], "not_evaluated")


if __name__ == "__main__":
    unittest.main()
