"""Independent, bounded SEC filing acquisition; never used by the legacy SDK.

Only the current submissions index is consulted. Historical index pages and
ambiguous amended filings deliberately require manual resolution.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

MIB = 1024 * 1024
MAX_DOCUMENT = 20 * MIB
MAX_TOTAL = 40 * MIB
MAX_REQUESTS = 12
MAX_SECONDS = 120
INDEX_LIMIT = 4 * MIB
PARSER_VERSION = "unparsed.1"


class AcquisitionError(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _date(value: str) -> bool:
    try:
        return dt.date.fromisoformat(value).isoformat() == value
    except (ValueError, TypeError):
        return False


def select_filings(index: dict, cik: str, periods: list[str]) -> list[dict]:
    if not re.fullmatch(r"\d{1,10}", cik) or int(cik) == 0 or len(periods) != 2 or len(set(periods)) != 2 or not all(_date(p) for p in periods):
        raise AcquisitionError("INVALID_TARGET")
    if not isinstance(index, dict):
        raise AcquisitionError("INVALID_INDEX")
    if str(index.get("cik", "")).lstrip("0") != cik.lstrip("0"):
        raise AcquisitionError("CIK_MISMATCH")
    try:
        recent = index["filings"]["recent"]
        names = ("form", "accessionNumber", "primaryDocument", "reportDate", "filingDate")
        arrays = [recent[k] for k in names]
        if not all(isinstance(a, list) for a in arrays) or len({len(a) for a in arrays}) != 1:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise AcquisitionError("INVALID_INDEX") from None
    output = []
    for period in periods:
        matches = [dict(zip(names, row)) for row in zip(*arrays) if row[0] in ("10-K", "10-K/A") and row[3] == period]
        if not matches:
            raise AcquisitionError("PERIOD_NOT_IN_RECENT_INDEX")
        if len(matches) != 1 or matches[0]["form"] != "10-K":
            raise AcquisitionError("AMENDMENT_OR_VERSION_AMBIGUITY")
        item = matches[0]
        accession, document = item["accessionNumber"], item["primaryDocument"]
        if not isinstance(accession, str) or not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession):
            raise AcquisitionError("INVALID_ACCESSION")
        if not isinstance(document, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*\.html?", document, re.I) or not _date(item["filingDate"]):
            raise AcquisitionError("INVALID_DOCUMENT_METADATA")
        item["url"] = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/{document}"
        output.append(item)
    if output[0]["accessionNumber"] == output[1]["accessionNumber"]:
        raise AcquisitionError("DUPLICATE_ACCESSION")
    return output


class SECClient:
    def __init__(self, user_agent: str):
        if not user_agent or len(user_agent) > 256 or "\n" in user_agent or "\r" in user_agent:
            raise AcquisitionError("INVALID_USER_AGENT")
        self.user_agent = user_agent
        self.opener = urllib.request.build_opener(NoRedirect())
        self.started = time.monotonic()
        self.last = 0.0
        self.requests = 0
        self.total = 0
        self.requests_log = []
        self.blocked = False

    def get(self, url: str, limit: int) -> tuple[bytes, str]:
        if self.blocked:
            raise AcquisitionError("SOURCE_ACCESS_STOPPED")
        if not (re.fullmatch(r"https://data\.sec\.gov/submissions/CIK\d{10}\.json", url) or
                re.fullmatch(r"https://www\.sec\.gov/Archives/edgar/data/\d+/\d{18}/[A-Za-z0-9][A-Za-z0-9._-]*\.html?", url, re.I)):
            raise AcquisitionError("UNEXPECTED_URL")
        remaining = MAX_SECONDS - (time.monotonic() - self.started)
        if self.requests >= MAX_REQUESTS or remaining <= 0:
            raise AcquisitionError("SOURCE_BUDGET_EXCEEDED")
        delay = 0.25 - (time.monotonic() - self.last)
        if delay > 0:
            if delay >= remaining:
                raise AcquisitionError("SOURCE_BUDGET_EXCEEDED")
            time.sleep(delay)
        self.requests += 1
        self.last = time.monotonic()
        record = {"url": url, "bytes_received": 0, "status": "started", "started_at": dt.datetime.now(dt.timezone.utc).isoformat()}
        self.requests_log.append(record)
        req = urllib.request.Request(url, headers={"User-Agent": self.user_agent, "Accept-Encoding": "identity"})
        try:
            with self.opener.open(req, timeout=min(15, MAX_SECONDS - (time.monotonic() - self.started))) as response:
                record["http_status"] = response.status
                content_type = response.headers.get_content_type()
                if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                    raise AcquisitionError("UNSUPPORTED_CONTENT_ENCODING")
                content_length = response.headers.get("Content-Length")
                if content_length is not None and (not content_length.isdecimal() or int(content_length) > limit):
                    raise AcquisitionError("SOURCE_RESPONSE_TOO_LARGE")
                chunks = []
                size = 0
                while True:
                    remaining = MAX_SECONDS - (time.monotonic() - self.started)
                    if remaining <= 0:
                        raise AcquisitionError("SOURCE_BUDGET_EXCEEDED")
                    # urllib's socket timeout otherwise restarts on every read.
                    try:
                        response.fp.raw._sock.settimeout(min(15, remaining))
                    except (AttributeError, OSError):
                        raise AcquisitionError("DEADLINE_UNAVAILABLE") from None
                    chunk = response.read(min(65536, limit + 1 - size))
                    if not chunk:
                        break
                    size += len(chunk)
                    self.total += len(chunk)
                    record["bytes_received"] = size
                    if size > limit or self.total > MAX_TOTAL + INDEX_LIMIT:
                        raise AcquisitionError("SOURCE_RESPONSE_TOO_LARGE")
                    chunks.append(chunk)
                    if content_length is not None and size == int(content_length):
                        break
                    # HTTPResponse closes fp after consuming a complete chunked
                    # or length-delimited body, even when this read returned data.
                    if response.isclosed():
                        break
                if content_length is not None and size != int(content_length):
                    raise AcquisitionError("SOURCE_INCOMPLETE_RESPONSE")
                record["status"] = "ok"
                return b"".join(chunks), content_type
        except urllib.error.HTTPError as exc:
            record.update(http_status=exc.code, status="http_error")
            if exc.code in (403, 429):
                self.blocked = True
            raise AcquisitionError("SOURCE_ACCESS_DENIED" if exc.code == 403 else "SOURCE_RATE_LIMITED" if exc.code == 429 else "SOURCE_HTTP_ERROR") from None
        except (OSError, ValueError, TimeoutError):
            record["status"] = "network_error"
            raise AcquisitionError("SOURCE_NETWORK_ERROR") from None
        except AcquisitionError as exc:
            record["status"] = exc.code
            raise
        finally:
            record["finished_at"] = dt.datetime.now(dt.timezone.utc).isoformat()


def acquire(cik: str, periods: list[str], output: Path, user_agent: str, client=None) -> list[dict]:
    if not re.fullmatch(r"\d{1,10}", cik) or int(cik) == 0 or len(periods) != 2 or len(set(periods)) != 2 or not all(_date(p) for p in periods):
        raise AcquisitionError("INVALID_TARGET")
    client = client or SECClient(user_agent)
    index_body, index_type = client.get(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json", INDEX_LIMIT)
    if index_type not in ("application/json", "text/json"):
        raise AcquisitionError("INVALID_INDEX_CONTENT_TYPE")
    try:
        index = json.loads(index_body)
    except (ValueError, UnicodeDecodeError):
        raise AcquisitionError("INVALID_INDEX") from None
    output.mkdir(parents=True, exist_ok=True)
    index_hash = hashlib.sha256(index_body).hexdigest()
    index_path = output / ("submissions-" + index_hash + ".json")
    if index_path.exists():
        if index_path.stat().st_size > INDEX_LIMIT or hashlib.sha256(index_path.read_bytes()).hexdigest() != index_hash:
            raise AcquisitionError("INDEX_CACHE_INVALID")
    else:
        try:
            with index_path.open("xb") as f:
                f.write(index_body)
        except OSError:
            raise AcquisitionError("CACHE_WRITE_FAILED") from None
    selected = select_filings(index, cik, periods)
    manifests = []
    total = 0
    for filing in selected:
        # Cache is addressed by accession and must have a separately verified manifest.
        base = output / filing["accessionNumber"]
        raw_path, manifest_path = base.with_suffix(".html"), base.with_suffix(".json")
        if raw_path.exists() or manifest_path.exists():
            if not raw_path.is_file() or not manifest_path.is_file():
                raise AcquisitionError("CACHE_INCOMPLETE")
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                if raw_path.stat().st_size > MAX_DOCUMENT:
                    raise AcquisitionError("CACHE_INVALID")
                raw = raw_path.read_bytes()
            except (OSError, ValueError):
                raise AcquisitionError("CACHE_INVALID") from None
            prior_hash = manifest.get("index_sha256")
            if not isinstance(prior_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", prior_hash):
                raise AcquisitionError("CACHE_INVALID")
            try:
                prior_path = output / ("submissions-" + prior_hash + ".json")
                if prior_path.stat().st_size > INDEX_LIMIT:
                    raise AcquisitionError("CACHE_INVALID")
                prior_index = prior_path.read_bytes()
            except OSError:
                raise AcquisitionError("CACHE_INVALID") from None
            if len(prior_index) > INDEX_LIMIT or hashlib.sha256(prior_index).hexdigest() != prior_hash:
                raise AcquisitionError("CACHE_INVALID")
            try:
                prior_object = json.loads(prior_index)
                prior_matches = select_filings(prior_object, cik, periods)
            except (AcquisitionError, ValueError, UnicodeDecodeError):
                raise AcquisitionError("CACHE_INVALID") from None
            if not any(item == filing for item in prior_matches):
                raise AcquisitionError("CACHE_INVALID")
            if (not raw or len(raw) > MAX_DOCUMENT or manifest.get("version") != "document-manifest.draft.1" or
                    manifest.get("company") != str(prior_object.get("name", "")) or
                    manifest.get("content_type") not in ("text/html", "application/xhtml+xml") or
                    manifest.get("parser_version") != PARSER_VERSION or manifest.get("amendment_relation") is not None or
                    manifest.get("accession") != filing["accessionNumber"] or manifest.get("form") != "10-K" or
                    manifest.get("filed_at") != filing["filingDate"] or manifest.get("raw_file") != raw_path.name or
                    manifest.get("raw_sha256") != hashlib.sha256(raw).hexdigest() or
                    manifest.get("bytes") != len(raw) or manifest.get("official_url") != filing["url"] or
                    manifest.get("report_period") != filing["reportDate"] or manifest.get("cik") != f"{int(cik):010d}"):
                raise AcquisitionError("CACHE_INVALID")
        else:
            raw, content_type = client.get(filing["url"], MAX_DOCUMENT)
            if content_type not in ("text/html", "application/xhtml+xml"):
                raise AcquisitionError("INVALID_DOCUMENT_CONTENT_TYPE")
            if not raw:
                raise AcquisitionError("EMPTY_DOCUMENT")
            manifest = {"version": "document-manifest.draft.1", "company": str(index.get("name", "")), "cik": f"{int(cik):010d}",
                        "accession": filing["accessionNumber"], "form": filing["form"], "report_period": filing["reportDate"],
                        "filed_at": filing["filingDate"], "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                        "official_url": filing["url"], "raw_sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw),
                        "content_type": content_type, "parser_version": PARSER_VERSION, "amendment_relation": None,
                        "raw_file": raw_path.name, "index_sha256": index_hash}
            try:
                with raw_path.open("xb") as f:
                    f.write(raw)
                with manifest_path.open("x", encoding="utf-8", newline="\n") as f:
                    json.dump(manifest, f, ensure_ascii=False, indent=2)
            except OSError:
                raise AcquisitionError("CACHE_WRITE_FAILED") from None
        total += len(raw)
        if total > MAX_TOTAL:
            raise AcquisitionError("SOURCE_RESPONSE_TOO_LARGE")
        manifests.append(manifest)
    return manifests


def main() -> int:
    parser = argparse.ArgumentParser(description="Acquire two selected SEC 10-K HTML filings")
    parser.add_argument("--cik", required=True)
    parser.add_argument("--period", action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    if not args.worker:
        command = [sys.executable, "-m", "finrun_data.sec_documents", "--worker", "--cik", args.cik, "--output", str(args.output)]
        for period in args.period:
            command.extend(["--period", period])
        try:
            completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=MAX_SECONDS, check=False)
            if completed.stdout:
                sys.stdout.buffer.write(completed.stdout)
                return completed.returncode
            result = {"status": "error", "code": "WORKER_FAILED", "requests": [], "worker_exit_code": completed.returncode}
        except subprocess.TimeoutExpired:
            result = {"status": "error", "code": "SOURCE_BUDGET_EXCEEDED", "requests": [], "request_log_status": "worker_terminated"}
        name = "attempt-" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + ".json"
        with (args.output / name).open("x", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        print(json.dumps(result))
        return 1
    client = None
    try:
        from finrun_data.history_provider import sec_user_agent
        from finrun_data.errors import DataError
        client = SECClient(sec_user_agent())
        result = {"status": "ok", "manifests": acquire(args.cik, args.period, args.output, "", client)}
    except DataError:
        result = {"status": "error", "code": "SEC_CONFIG_INVALID"}
    except AcquisitionError as exc:
        result = {"status": "error", "code": exc.code}
    result["requests"] = client.requests_log if client else []
    # Exclusive creation preserves earlier successes and failures.
    name = "attempt-" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + ".json"
    with (args.output / name).open("x", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
