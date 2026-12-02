import json
import io
import contextlib
from email.message import Message
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python"))
from finrun_data.sec_documents import AcquisitionError, SECClient, acquire, select_filings, main


def index():
    return {"cik": 320193, "name": "Example", "filings": {"recent": {
        "form": ["10-K", "10-K"], "accessionNumber": ["0000320193-24-000001", "0000320193-23-000001"],
        "primaryDocument": ["report24.htm", "report23.htm"], "reportDate": ["2024-09-28", "2023-09-30"],
        "filingDate": ["2024-11-01", "2023-11-03"]}}}


PERIODS = ["2024-09-28", "2023-09-30"]


class FakeClient:
    def __init__(self):
        self.urls = []

    def get(self, url, limit):
        self.urls.append(url)
        return (json.dumps(index()).encode(), "application/json") if "submissions" in url else (b"<html>source</html>", "text/html")


class SecDocumentsTests(unittest.TestCase):
    def test_selection_is_index_bound(self):
        selected = select_filings(index(), "320193", PERIODS)
        self.assertEqual(selected[0]["url"], "https://www.sec.gov/Archives/edgar/data/320193/000032019324000001/report24.htm")
        for mutation, code in ((lambda d: d.update(cik=7), "CIK_MISMATCH"),
                               (lambda d: d["filings"]["recent"]["primaryDocument"].__setitem__(0, "../../bad.htm"), "INVALID_DOCUMENT_METADATA"),
                               (lambda d: d["filings"]["recent"]["form"].__setitem__(0, "10-K/A"), "AMENDMENT_OR_VERSION_AMBIGUITY")):
            data = index()
            mutation(data)
            with self.assertRaisesRegex(AcquisitionError, code):
                select_filings(data, "320193", PERIODS)
        with self.assertRaisesRegex(AcquisitionError, "PERIOD_NOT_IN_RECENT_INDEX"):
            select_filings(index(), "320193", ["2020-01-01", PERIODS[1]])

    def test_cache_replay_and_tamper(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[2]) as folder:
            client = FakeClient()
            first = acquire("320193", PERIODS, Path(folder), "test contact", client)
            self.assertEqual(len(client.urls), 3)
            second = FakeClient()
            self.assertEqual(first, acquire("320193", PERIODS, Path(folder), "test contact", second))
            self.assertEqual(len(second.urls), 1)
            (Path(folder) / first[0]["raw_file"]).write_bytes(b"tampered")
            with self.assertRaisesRegex(AcquisitionError, "CACHE_INVALID"):
                acquire("320193", PERIODS, Path(folder), "test contact", FakeClient())

    def test_url_allowlist_and_targets(self):
        client = SECClient("test contact")
        for url in ("https://example.com/submissions/CIK0000320193.json", "https://www.sec.gov/Archives/../x.htm", "http://www.sec.gov/Archives/edgar/data/1/123456789012345678/x.htm"):
            with self.assertRaisesRegex(AcquisitionError, "UNEXPECTED_URL"):
                client.get(url, 10)
        with self.assertRaisesRegex(AcquisitionError, "INVALID_TARGET"):
            acquire("320193", PERIODS + ["2022-01-01"], Path("unused"), "test", FakeClient())

    def test_http_denial_and_request_budget_are_terminal(self):
        url = "https://data.sec.gov/submissions/CIK0000320193.json"
        class Denied:
            def open(self, request, timeout):
                raise urllib.error.HTTPError(url, 429, "denied", {}, None)
        client = SECClient("test contact")
        client.opener = Denied()
        with self.assertRaisesRegex(AcquisitionError, "SOURCE_RATE_LIMITED"):
            client.get(url, 1024)
        self.assertEqual(client.requests_log[0]["http_status"], 429)
        self.assertEqual(client.requests, 1)
        with self.assertRaisesRegex(AcquisitionError, "SOURCE_ACCESS_STOPPED"):
            client.get(url, 1024)
        client = SECClient("test contact")
        client.requests = 12
        with self.assertRaisesRegex(AcquisitionError, "SOURCE_BUDGET_EXCEEDED"):
            client.get(url, 1024)
        self.assertEqual(len(client.requests_log), 0)

    def test_supervisor_records_hard_timeout(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[2]) as folder:
            args = ["sec_documents", "--cik", "320193", "--period", PERIODS[0], "--period", PERIODS[1], "--output", folder]
            with patch.object(sys, "argv", args), patch("finrun_data.sec_documents.subprocess.run", side_effect=subprocess.TimeoutExpired("worker", 120)) as run, contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(), 1)
            self.assertEqual(run.call_args.kwargs["timeout"], 120)
            attempts = list(Path(folder).glob("attempt-*.json"))
            self.assertEqual(len(attempts), 1)
            self.assertEqual(json.loads(attempts[0].read_text())["request_log_status"], "worker_terminated")

    def test_stream_size_and_partial_bytes_are_accounted(self):
        class Socket:
            def settimeout(self, value):
                self.value = value
        class Response:
            status = 200
            def __init__(self):
                self.headers = Message()
                self.headers["Content-Type"] = "text/html"
                self.fp = type("FP", (), {"raw": type("Raw", (), {"_sock": Socket()})()})()
                self.body = io.BytesIO(b"123456")
            def __enter__(self): return self
            def __exit__(self, *args): return None
            def read(self, size): return self.body.read(size)
        class Opener:
            def open(self, request, timeout): return Response()
        client = SECClient("test contact")
        client.opener = Opener()
        url = "https://www.sec.gov/Archives/edgar/data/320193/000032019324000001/report.htm"
        with self.assertRaisesRegex(AcquisitionError, "SOURCE_RESPONSE_TOO_LARGE"):
            client.get(url, 5)
        self.assertEqual(client.total, 6)
        self.assertEqual(client.requests_log[0]["bytes_received"], 6)

    def test_manifest_draft_contract(self):
        try:
            import jsonschema
        except ImportError:
            self.skipTest("jsonschema unavailable")
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[2]) as folder:
            manifest = acquire("320193", PERIODS, Path(folder), "test contact", FakeClient())[0]
            schema_path = Path(__file__).resolve().parents[2] / "contracts/schemas/evidence-research-document-manifest.draft.schema.json"
            schema = json.loads(schema_path.read_text(encoding="utf-8"))
            jsonschema.validate(manifest, schema)
            manifest["raw_sha256"] = "bad"
            with self.assertRaises(jsonschema.ValidationError):
                jsonschema.validate(manifest, schema)

    def test_urllib_closes_completed_response_after_last_chunk(self):
        class Socket:
            def settimeout(self, value): pass
        class Response:
            status = 200
            def __init__(self):
                self.headers = Message()
                self.headers["Content-Type"] = "application/json"
                self.fp = type("FP", (), {"raw": type("Raw", (), {"_sock": Socket()})()})()
            def __enter__(self): return self
            def __exit__(self, *args): return None
            def read(self, size):
                self.fp = None
                return b"{}"
            def isclosed(self): return self.fp is None
        class Opener:
            def open(self, request, timeout): return Response()
        client = SECClient("test contact")
        client.opener = Opener()
        body, _ = client.get("https://data.sec.gov/submissions/CIK0000320193.json", 1024)
        self.assertEqual(body, b"{}")


if __name__ == "__main__":
    unittest.main()
