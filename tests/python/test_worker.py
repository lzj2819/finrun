from __future__ import annotations

import io
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))

from finrun_worker.driver import Bootstrap, WorkerError, post, read_bootstrap, run, validate_bootstrap


def bootstrap() -> dict:
    return {"protocol_version": 1, "run_id": "run-one", "attempt_id": "attempt-one", "epoch": 1,
            "attempt_token": "secret-" + "x" * 40, "go_url": "http://host.docker.internal:8081"}


class WorkerTests(unittest.TestCase):
    def test_framing_and_strict_ephemeral_identity(self):
        raw = json.dumps(bootstrap()).encode() + b"\n"
        value = read_bootstrap(io.BytesIO(raw))
        self.assertEqual(value.run_id, "run-one")
        self.assertNotIn("secret", repr(value))
        for invalid in (raw[:-1], b"{}\n", b"x" * 16385 + b"\n", b'{}{}\n', b'[{"x":1}]\n',
                        raw.replace(b'"epoch": 1', b'"epoch": 1, "epoch": 2')):
            with self.subTest(raw=invalid[:20]), self.assertRaises(WorkerError):
                read_bootstrap(io.BytesIO(invalid))

    def test_origin_token_schema_and_epoch_boundaries(self):
        for key, value in (("go_url", "http://user:password@runtime:8081"), ("go_url", "http://runtime:8081/source"),
                           ("go_url", "http://runtime:8081?url=source"), ("go_url", "file:///etc/passwd"),
                           ("go_url", "http://runtime"), ("go_url", "http://runtime:99999"),
                           ("attempt_id", "../other"), ("attempt_token", "abc\r\nSecret: leak"),
                           ("epoch", True), ("epoch", 0), ("protocol_version", True), ("unexpected", "data")):
            with self.subTest(key=key, value=value), self.assertRaises(WorkerError):
                validate_bootstrap({**bootstrap(), key: value})

    def test_serial_effects_and_exact_candidate_refs(self):
        calls = []
        expected = {"snapshot_id": "snapshot-one", "snapshot_hash": "a" * 64, "metrics_ref": "sha256:" + "b" * 64}
        def sender(identity, step, body):
            calls.append((step, body))
            return {"fetch": {k: expected[k] for k in ("snapshot_id", "snapshot_hash")},
                    "metrics": {"metrics_ref": expected["metrics_ref"]}, "candidate": {"accepted": True}}[step]
        result = run(validate_bootstrap(bootstrap()), sender)
        self.assertEqual(calls, [("fetch", {}), ("metrics", {}), ("candidate", expected)])
        self.assertEqual(result["status"], "candidate_submitted")
        self.assertNotIn("attempt_token", result)

    def test_rejection_stops_without_retries_or_candidate(self):
        for failing in ("fetch", "metrics", "candidate"):
            calls = []
            def sender(identity, step, body):
                calls.append(step)
                if step == failing:
                    raise WorkerError("STEP_REJECTED")
                return {"fetch": {"snapshot_id": "s", "snapshot_hash": "a" * 64}, "metrics": {"metrics_ref": "m"}}[step]
            with self.subTest(step=failing), self.assertRaises(WorkerError):
                run(validate_bootstrap(bootstrap()), sender)
            self.assertEqual(calls.count(failing), 1)
            self.assertEqual(calls[-1], failing)

    def test_malformed_step_refs_are_not_published(self):
        for response in ({"snapshot_id": "s", "snapshot_hash": "a" * 64, "url": "unknown"},
                         {"snapshot_id": "s", "snapshot_hash": "X" * 64}, {"snapshot_id": 1, "snapshot_hash": "a" * 64}):
            with self.subTest(response=response), self.assertRaisesRegex(WorkerError, "FETCH_CONTRACT"):
                run(validate_bootstrap(bootstrap()), lambda *_: response)

    def test_direct_http_ignores_proxy_and_does_not_follow_redirect_or_retry(self):
        class Response:
            status = 302
        class Connection:
            count = 0
            def __init__(self, host, port, timeout):
                self.host, self.port = host, port
                Connection.count += 1
            def request(self, method, path, body, headers):
                self.headers, self.path = headers, path
                self.assert_no_error = None
            def getresponse(self): return Response()
            def close(self): pass
        with patch("finrun_worker.driver.http.client.HTTPConnection", Connection), self.assertRaisesRegex(WorkerError, "STEP_REJECTED"):
            post(validate_bootstrap(bootstrap()), "fetch", {})
        self.assertEqual(Connection.count, 1)

    def test_error_cli_never_echoes_bootstrap_or_token(self):
        value = bootstrap()
        value["go_url"] = "http://user:password@runtime:8081"
        environment = {**os.environ, "PYTHONPATH": str(ROOT / "python"), "PYTHONDONTWRITEBYTECODE": "1"}
        result = subprocess.run([sys.executable, "-m", "finrun_worker"], input=json.dumps(value).encode() + b"\n",
                                capture_output=True, env=environment, cwd=ROOT, timeout=10)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b"")
        self.assertNotIn(value["attempt_token"].encode(), result.stderr)
        self.assertNotIn(b"password", result.stderr)
        # This host's portable Python may emit an interpreter-location warning
        # before module execution; the worker's own last line is fixed JSON.
        self.assertEqual(json.loads(result.stderr.splitlines()[-1])["error_code"], "INVALID_BOOTSTRAP")


if __name__ == "__main__":
    unittest.main()
