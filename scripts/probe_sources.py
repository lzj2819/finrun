"""Bounded, read-only source availability probes; not a production data adapter.

Request parameters are checked against AKShare MIT source at commit
fe10d1decb705e5f43cc8ca3339ca39e580fb8f4. No AKShare installation,
model credentials, browser cookies, full-history financial downloads or retry
loops are used. Public responses are preserved before JSON parsing.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import hashlib
import json
import os
import pathlib
import platform
import re
import shutil
import subprocess
import time
import urllib.parse
import uuid
from html.parser import HTMLParser


SOURCE_COMMIT = "fe10d1decb705e5f43cc8ca3339ca39e580fb8f4"
COMPANIES = {"600519": "SH600519", "000858": "SZ000858", "300750": "SZ300750"}
FINANCE_BASE = "https://emweb.securities.eastmoney.com/PC_HSF10/NewFinanceAnalysis/"
MAX_BYTES = 1_048_576
TRANSPORT_ERRORS = {5: "proxy_resolution", 6: "dns", 7: "connection", 28: "timeout", 35: "tls", 52: "empty_reply", 60: "tls_certificate"}


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


class CompanyTypeParser(HTMLParser):
    company_type: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if values.get("id") == "hidctype":
            self.company_type = values.get("value")


class Probe:
    def __init__(self, out: pathlib.Path, max_requests: int, time_budget: float):
        self.out = out
        self.records: list[dict] = []
        self.max_requests = max_requests
        self.deadline = time.monotonic() + time_budget
        self.request_count = 0
        self.blocked_hosts: dict[str, str] = {}
        self.environment_block: str | None = None
        self.curl = shutil.which("curl.exe") or shutil.which("curl")

    def skipped(self, provider: str, kind: str, code: str | None, reason: str) -> dict:
        record = {"id": f"{len(self.records) + 1:02d}-{kind}-{code or 'all'}", "provider": provider,
                  "kind": kind, "company_code": code, "started_at": utc_now(), "finished_at": utc_now(),
                  "status": "blocked", "category": "prerequisite_unverified", "reason": reason,
                  "request_sent": False, "raw_response_sha256": None}
        self.records.append(record)
        return record

    def request(self, provider: str, kind: str, code: str | None, url: str, params: dict[str, str] | None = None,
                form: dict[str, str] | None = None) -> tuple[dict, bytes | None]:
        params = params or {}
        host = urllib.parse.urlsplit(url).hostname or ""
        if not self.curl:
            return self.skipped(provider, kind, code, "curl executable unavailable"), None
        if self.environment_block or host in self.blocked_hosts:
            return self.skipped(provider, kind, code, self.environment_block or self.blocked_hosts[host]), None
        if self.request_count >= self.max_requests or time.monotonic() >= self.deadline:
            return self.skipped(provider, kind, code, "bounded probe request/time budget exhausted"), None
        if params:
            url += "?" + urllib.parse.urlencode(params)
        record_id = f"{len(self.records) + 1:02d}-{kind}-{code or 'all'}"
        body_path = self.out / f"{record_id}.body"
        method = "POST" if form is not None else "GET"
        timeout = min(15.0, max(0.1, self.deadline - time.monotonic()))
        argv = [self.curl, "-q", "--silent", "--show-error", "--proto", "=https", "--max-redirs", "0",
                "--max-time", str(timeout), "--connect-timeout", str(min(8.0, timeout)), "--retry", "0",
                "--max-filesize", str(MAX_BYTES), "--output", str(body_path),
                "--write-out", "%{http_code}|%{content_type}|%{size_download}",
                "--header", "User-Agent: FinRunSourceProbe/0.1", "--header", "Accept: application/json,text/html;q=0.9"]
        if "cninfo.com.cn" in host:
            argv += ["--header", "Referer: https://www.cninfo.com.cn/"]
        if form is not None:
            argv += ["--header", "Content-Type: application/x-www-form-urlencoded", "--data", urllib.parse.urlencode(form)]
        argv.append(url)
        record = {"id": record_id, "provider": provider, "kind": kind, "company_code": code,
                  "started_at": utc_now(), "request_sent": True, "request": {"method": method, "url": url, "form": form},
                  "status": "fail", "category": "unclassified", "semantic_latest_confirmed": False}
        self.request_count += 1
        started = time.monotonic()
        try:
            result = subprocess.run(argv, capture_output=True, timeout=timeout + 3, check=False)
            parts = result.stdout.decode("utf-8", "replace").strip().split("|", 2)
            record.update(curl_exit_code=result.returncode, http_status=parts[0] if parts else "000",
                          content_type=parts[1] if len(parts) > 1 else "", error=result.stderr.decode("utf-8", "replace")[:500])
        except subprocess.TimeoutExpired:
            record.update(curl_exit_code=28, http_status="000", content_type="", error="curl process exceeded bounded deadline")
        record.update(finished_at=utc_now(), elapsed_seconds=round(time.monotonic() - started, 3))
        raw = body_path.read_bytes() if body_path.exists() else b""
        record.update(raw_response_path=str(body_path.relative_to(self.out)), raw_response_bytes=len(raw),
                      raw_response_sha256=sha256(raw) if body_path.exists() else None, response_complete=record["curl_exit_code"] == 0)
        exit_code, status = record["curl_exit_code"], record["http_status"]
        if exit_code:
            record.update(status="blocked" if exit_code in TRANSPORT_ERRORS else "fail",
                          category=f"transport_{TRANSPORT_ERRORS.get(exit_code, 'curl_error')}")
            if exit_code in {5, 6, 7, 28, 35, 52, 60}:
                self.blocked_hosts[host] = f"same host already returned {record['category']}; no automatic repeat"
            if exit_code == 5:
                self.environment_block = "proxy resolution failed; further public requests suppressed"
        elif status in {"401", "403", "429"}:
            record.update(status="blocked", category="provider_rate_limit" if status == "429" else "provider_access")
            self.blocked_hosts[host] = f"same host returned HTTP {status}; no bypass or repeat"
        elif not status.startswith("2"):
            record.update(status="fail", category="provider_http_error")
        elif not raw:
            record.update(status="fail", category="provider_empty_body")
        else:
            record.update(status="pass", category="transport_response_received")
        self.records.append(record)
        print(f"{record_id}: {record['status']} {record['category']} HTTP={status} seconds={record['elapsed_seconds']}", flush=True)
        return record, raw if record["status"] == "pass" else None

    @staticmethod
    def json_response(record: dict, raw: bytes | None) -> dict | None:
        if raw is None:
            return None
        try:
            obj = json.loads(raw)
            if not isinstance(obj, dict):
                raise ValueError("JSON root is not an object")
            return obj
        except (ValueError, UnicodeError) as error:
            record.update(status="fail", category="provider_format", reason=str(error))
            return None


def run_probe(probe: Probe, codes: list[str], as_of: dt.date) -> None:
    # HTTPS is a deliberate transport variant of the same public endpoints;
    # the pinned AKShare cninfo source uses HTTP. It is not assumed equivalent.
    mapping_record, raw = probe.request("cninfo", "company_directory", None, "https://www.cninfo.com.cn/new/data/szse_stock.json")
    mapping_json = probe.json_response(mapping_record, raw)
    stock_list = mapping_json.get("stockList") if mapping_json else None
    stock_map = {item["code"]: item for item in stock_list if isinstance(item, dict) and "code" in item} if isinstance(stock_list, list) else {}
    if mapping_record["status"] == "pass":
        mapping_record.update(status="pass" if stock_map else "fail", category="directory_received" if stock_map else "provider_empty_data",
                              observed={code: {key: stock_map.get(code, {}).get(key) for key in ("code", "orgId", "zwjc")} for code in codes})
    cninfo_failed = not stock_map
    for code in codes:
        record, raw = probe.request("eastmoney_push2", "company_info", code, "https://push2.eastmoney.com/api/qt/stock/get",
                                    {"fltt": "2", "invt": "2", "fields": "f57,f58,f127", "secid": f"{1 if code.startswith('6') else 0}.{code}"})
        data = probe.json_response(record, raw)
        info = data.get("data") if data else None
        if record["status"] == "pass":
            valid = isinstance(info, dict) and info.get("f57") == code and bool(info.get("f58")) and bool(info.get("f127"))
            record.update(status="pass" if valid else "fail", category="identity_fields_received" if valid else "provider_identity_incomplete",
                          observed={key: info.get(key) for key in ("f57", "f58", "f127")} if isinstance(info, dict) else None,
                          support_universe_verified=False)

    for code in codes:
        org_id = stock_map.get(code, {}).get("orgId")
        if not org_id:
            probe.skipped("cninfo", "periodic_announcements", code, "source orgId was not received; this does not establish stock nonexistence")
            cninfo_failed = True
            continue
        record, raw = probe.request("cninfo", "periodic_announcements", code, "https://www.cninfo.com.cn/new/hisAnnouncement/query", form={
            "pageNum": "1", "pageSize": "30", "column": "szse", "tabName": "fulltext", "plate": "",
            "stock": f"{code},{org_id}", "searchkey": "", "secid": "", "category": "category_bndbg_szsh", "trade": "",
            "seDate": f"{as_of.year - 1}-01-01~{as_of.isoformat()}", "sortName": "", "sortType": "", "isHLtitle": "true"})
        obj = probe.json_response(record, raw)
        rows = obj.get("announcements") if obj else None
        if record["status"] == "pass":
            valid = isinstance(rows, list) and bool(rows) and all(row.get("secCode") == code for row in rows if isinstance(row, dict))
            record.update(status="pass" if valid else "fail", category="announcement_candidates_received" if valid else "provider_empty_or_mismatched_data",
                          observed={"total_announcement": obj.get("totalAnnouncement"), "received_count": len(rows) if isinstance(rows, list) else 0,
                                    "examples": [{key: row.get(key) for key in ("secCode", "announcementId", "announcementTitle", "announcementTime", "adjunctUrl")} for row in (rows or [])[:4]]},
                          pagination_complete=False, periodic_latest_selection_verified=False)
        cninfo_failed = cninfo_failed or record["status"] != "pass"

    # A single fallback request for the whole probe, explicitly a new provider.
    if cninfo_failed and not probe.environment_block:
        code = codes[0]
        record, raw = probe.request("eastmoney_notice", "announcement_fallback", code, "https://np-anotice-stock.eastmoney.com/api/security/ann",
                                    {"sr": "-1", "page_size": "30", "page_index": "1", "ann_type": "A", "client_source": "web",
                                     "f_node": "1", "s_node": "0", "stock_list": code})
        obj = probe.json_response(record, raw)
        data = obj.get("data") if obj else None
        rows = data.get("list") if isinstance(data, dict) else None
        if record["status"] == "pass":
            valid = isinstance(rows, list) and bool(rows) and all(any(item.get("stock_code") == code for item in row.get("codes", [])) for row in rows)
            record.update(status="pass" if valid else "fail", category="fallback_candidates_received" if valid else "provider_empty_or_mismatched_data",
                          observed={"received_count": len(rows) if isinstance(rows, list) else 0, "total_hits": data.get("total_hits") if isinstance(data, dict) else None,
                                    "examples": [{key: row.get(key) for key in ("art_code", "title", "notice_date")} for row in (rows or [])[:4]]},
                          pagination_complete=False, periodic_latest_selection_verified=False)

    for code in codes:
        market_code = COMPANIES[code]
        record, raw = probe.request("eastmoney_finance", "company_type", code, FINANCE_BASE + "Index", {"type": "web", "code": market_code.lower()})
        parser = CompanyTypeParser()
        if raw:
            parser.feed(raw.decode("utf-8", "replace"))
        company_type = parser.company_type
        if record["status"] == "pass":
            record.update(status="pass" if company_type else "fail", category="company_type_received" if company_type else "provider_html_protocol_changed", observed={"company_type": company_type})
        if not company_type:
            for name in ("report_dates", "balance_sheet", "income_statement", "cash_flow"):
                probe.skipped("eastmoney_finance", name, code, "companyType not verified; no guessed value or full-history request")
            continue
        record, raw = probe.request("eastmoney_finance", "report_dates", code, FINANCE_BASE + "zcfzbDateAjaxNew",
                                    {"companyType": company_type, "reportDateType": "0", "code": market_code})
        obj = probe.json_response(record, raw)
        rows = obj.get("data") if obj else None
        dates = sorted({str(row.get("REPORT_DATE", ""))[:10] for row in (rows or []) if isinstance(row, dict) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(row.get("REPORT_DATE", ""))[:10]) and str(row["REPORT_DATE"])[:10] <= as_of.isoformat()}, reverse=True) if isinstance(rows, list) else []
        if record["status"] == "pass":
            record.update(status="pass" if dates else "fail", category="provider_periods_received" if dates else "provider_empty_periods", observed={"recent_available_periods": dates[:4]})
        if not dates:
            for name in ("balance_sheet", "income_statement", "cash_flow"):
                probe.skipped("eastmoney_finance", name, code, "no verified available source period")
            continue
        selected = dates[0]
        prior = f"{int(selected[:4]) - 1}{selected[4:]}"
        requested_dates = [selected] + ([prior] if prior in dates else [])
        for name, endpoint in (("balance_sheet", "zcfzbAjaxNew"), ("income_statement", "lrbAjaxNew"), ("cash_flow", "xjllbAjaxNew")):
            record, raw = probe.request("eastmoney_finance", name, code, FINANCE_BASE + endpoint,
                                        {"companyType": company_type, "reportDateType": "0", "reportType": "1", "dates": ",".join(requested_dates), "code": market_code})
            obj = probe.json_response(record, raw)
            rows = obj.get("data") if obj else None
            received = {str(row.get("REPORT_DATE", ""))[:10] for row in (rows or []) if isinstance(row, dict)} if isinstance(rows, list) else set()
            valid = bool(rows) and set(requested_dates).issubset(received) and all(str(row.get("SECURITY_CODE", code)) == code for row in rows) if isinstance(rows, list) else False
            if record["status"] == "pass":
                record.update(status="pass" if valid else "fail", category="requested_period_rows_received" if valid else "provider_empty_or_mismatched_period",
                              observed={"requested_periods": requested_dates, "received_periods": sorted(received), "row_count": len(rows) if isinstance(rows, list) else 0,
                                        "first_row_field_count": len(rows[0]) if rows else 0, "first_row_fields": sorted(rows[0])[:30] if rows else []},
                              announcement_period_binding_verified=False, units_currency_consolidation_verified=False)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--companies", nargs="+", choices=tuple(COMPANIES), default=list(COMPANIES))
    parser.add_argument("--as-of", type=dt.date.fromisoformat, default=dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date())
    parser.add_argument("--max-requests", type=int, default=24)
    parser.add_argument("--time-budget", type=float, default=240)
    parser.add_argument("--label", choices=("sandbox", "host", "manual"), default="manual", help="execution context only; not a permission override")
    args = parser.parse_args()
    if not 1 <= args.max_requests <= 24 or not 1 <= args.time_budget <= 360:
        parser.error("request budget must be 1..24 and wall-clock budget 1..360 seconds")
    workspace = pathlib.Path(__file__).resolve().parents[1]
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = workspace / "artifacts" / "validation" / f"source-probe-{stamp}-{args.label}-{uuid.uuid4().hex[:6]}"
    out.mkdir(parents=True, exist_ok=False)
    probe = Probe(out, args.max_requests, args.time_budget)
    manifest = {"schema_version": "source-probe.v1", "started_at": utc_now(), "execution_label": args.label,
                "source_commit": SOURCE_COMMIT, "companies": args.companies, "as_of": args.as_of.isoformat(),
                "limits": {"per_request_seconds": 15, "max_requests": args.max_requests, "whole_probe_seconds": args.time_budget, "max_response_bytes": MAX_BYTES, "retry_count": 0, "fallback_count_max": 1},
                "environment": {"python": platform.python_version(), "platform": platform.system(), "curl_executable": probe.curl,
                                "proxy_env_keys_present": [key for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY") if os.environ.get(key)]},
                "scope": "transport/schema hints only; not latest report, normalized snapshot, financial correctness or S2 completion"}
    try:
        run_probe(probe, args.companies, args.as_of)
    finally:
        manifest.update(finished_at=utc_now(), request_count=probe.request_count, status_counts=dict(collections.Counter(row["status"] for row in probe.records)), records=probe.records)
        (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"evidence": str(out / "manifest.json"), "request_count": probe.request_count, "status_counts": manifest["status_counts"]}, ensure_ascii=False), flush=True)
    return 0 if all(row["status"] == "pass" for row in probe.records) else 2


if __name__ == "__main__":
    raise SystemExit(main())
