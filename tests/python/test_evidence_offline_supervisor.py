import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "python"))
from evidence_offline_supervisor import supervise
from finrun_agent.evidence_research_experimental import digest


class OfflineSupervisorTests(unittest.TestCase):
    def request(self, delay):
        facts = {"revenue": {"validated": True, "alignment": "unaligned", "value": "1", "periods": ["FY2025"]}}
        frozen = {"documents": ["doc1"], "document_periods": {"doc1": "FY2025"}, "parser_version": "p1",
                  "index_version": "i1", "index_hashes": ["hash"], "fact_snapshot_hash": digest(facts),
                  "prompt_version": "p1", "schema_version": "s1", "model_version": "mock"}
        return {"frozen": frozen, "facts": facts, "calculations": {}, "evidence": {}, "mock_delay_seconds": delay,
                "mock_reply": {"questions": []}}

    def test_real_slow_process_is_killed_and_reserved_send_kept(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as folder:
            folder = Path(folder); request_path = folder / "request.json"
            request_path.write_text(json.dumps(self.request(10)), encoding="utf-8")
            start = time.monotonic()
            result = supervise(request_path, folder / "out", 2)
            self.assertLess(time.monotonic() - start, 8)
            self.assertEqual(result["status"], "timeout")
            self.assertEqual(result["ledger"]["sends"], 1)
            self.assertTrue(result["ledger"]["unknown_reply"])
            self.assertIsNotNone(result["process_exit_code"])
            self.assertFalse(result["automatic_retry"])
            self.assertEqual(len(list((folder / "out").glob("*.entered.json"))), 1)
            self.assertEqual(len(list((folder / "out").glob("*.pending.json"))), 1)
            self.assertEqual(len(list((folder / "out").glob("*.outcome.json"))), 1)
            with self.assertRaises(FileExistsError):
                supervise(request_path, folder / "out", 2)

    def test_normal_one_step_and_invalid_deadline(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as folder:
            folder = Path(folder); request_path = folder / "request.json"
            request_path.write_text(json.dumps(self.request(0.2)), encoding="utf-8")
            result = supervise(request_path, folder / "out", 10)
            self.assertEqual(result["status"], "step_complete")
            self.assertEqual(result["checkpoint"]["ledger"]["sends"], 1)
            self.assertGreaterEqual(result["checkpoint"]["ledger"]["active_seconds"], 0.2)
            self.assertEqual(result["checkpoint"]["state"]["phase"], "analyst")
            with self.assertRaisesRegex(ValueError, "INVALID_DEADLINE"):
                supervise(request_path, folder / "other", 601)


if __name__ == "__main__": unittest.main()
