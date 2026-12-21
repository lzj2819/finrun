"""Bounded native-async source requests with controlled upstream responses."""
import asyncio
import base64
import datetime as dt
import hashlib
import json
from pathlib import Path
import sys
import unittest

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python"))
from finrun_data.errors import DataError
from finrun_data.history_model import CN_INDUSTRY_POLICY
from finrun_data.sources import (ANNOUNCEMENT_URL, CATEGORIES, COMPANY_URL, DIRECTORY_URL,
                                 FINANCE_BASE, MAX_RESPONSE_BYTES, FinanceProvider)
from test_data_selection import announcement


def response(body, status=200):
    return httpx.Response(status, content=json.dumps(body, ensure_ascii=False).encode("utf-8"), headers={"content-type": "application/json"})


class Upstream:
    def __init__(self):
        self.calls = []
        self.industry = "白酒Ⅱ"
        self.category = "A股"
        self.market = 1
        self.security_type = "上交所主板A股"
        self.company_type = "4"
        self.revision = False
        self.pending = False
        self.missing_cash = False
        self.extra_page = False
        self.pagination_limit = False
        self.inconsistent_total = False

    def handle(self, request):
        from urllib.parse import parse_qs
        self.calls.append(request)
        url = str(request.url).split("?")[0]
        if url == DIRECTORY_URL:
            return response({"stockList": [{"code": "600519", "category": self.category, "orgId": "gssh0600519", "zwjc": "受控测试公司"}]})
        if url == COMPANY_URL:
            return response({"jbzl": [{"SECURITY_CODE": "600519", "SECUCODE": "600519.SH", "SECURITY_NAME_ABBR": "受控测试公司",
                                       "SECURITY_TYPE": self.security_type, "TRADE_MARKET": "上海证券交易所", "EM2016": self.industry}]})
        if url == FINANCE_BASE + "Index":
            exchange = "SH" if self.market == 1 and not isinstance(self.market, bool) else "SZ" if self.market == 0 and not isinstance(self.market, bool) else "invalid"
            return httpx.Response(200, text=f'<input id="hidctype" value="{self.company_type}"><input id="secuCode123" value="600519.{exchange}"><input id="sCode123" value="{exchange}600519">')
        if url == ANNOUNCEMENT_URL:
            form = parse_qs(request.content.decode())
            category, page = form["category"][0], int(form["pageNum"][0])
            rows = [announcement("2026年半年度报告")]
            if self.revision:
                rows.append(announcement("关于2026年半年度报告及摘要的更正公告", "101", "2026-09-01"))
            if self.extra_page and category == CATEGORIES[0] and page == 1:
                items = [announcement("其他公告", str(1000+i)) for i in range(30)]
                return response({"announcements": items, "totalAnnouncement": 31, "hasMore": True})
            if self.pagination_limit:
                items = [announcement("其他公告", str(1000+page*100+i)) for i in range(30)]
                return response({"announcements": items, "totalAnnouncement": 1000, "hasMore": True})
            total = len(rows) + (30 if self.extra_page and category == CATEGORIES[0] else 0)
            if self.inconsistent_total: total += 1
            return response({"announcements": rows, "totalAnnouncement": total, "hasMore": False})
        rows = []
        for year in (2026, 2025):
            row = {"SECURITY_CODE": "600519", "SECUCODE": "600519.SH", "REPORT_DATE": f"{year}-06-30 00:00:00",
                   "REPORT_TYPE": "中报", "CURRENCY": "CNY", "UPDATE_DATE": "2026-08-15 00:00:00"}
            if url.endswith("lrbAjaxNew"):
                row.update(OPERATE_INCOME="9007199254740993.0100", PARENT_NETPROFIT="80.10", NETPROFIT="100.25")
                if self.pending and year == 2026: continue
            elif url.endswith("xjllbAjaxNew"):
                if self.missing_cash: continue
                row["NETCASH_OPERATE"] = "-20"
            elif url.endswith("zcfzbAjaxNew"):
                row.update(TOTAL_ASSETS="1000", TOTAL_LIABILITIES="700")
            else:
                raise AssertionError(f"Unexpected request: {url}")
            rows.append(row)
        return response({"data": rows})


class WaitingStream(httpx.AsyncByteStream):
    def __init__(self, started, closed):
        self.started, self.closed = started, closed

    async def __aiter__(self):
        self.started.set()
        await asyncio.Future()
        yield b"unreachable"

    async def aclose(self):
        self.closed.set()


class SourceTests(unittest.IsolatedAsyncioTestCase):
    async def run_upstream(self, upstream, kind="bundle", **budgets):
        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream.handle)) as client:
            return await FinanceProvider(client, as_of=dt.date(2026, 10, 15), **budgets).run(kind, {"code": "600519", "snapshot_id": "online.controlled"})

    async def test_history_allows_unknown_industry_but_keeps_identity_and_template_checks(self):
        from finrun_data.history_provider import HistorySession
        for industry in ('未来新增分类', None, ''):
            upstream = Upstream()
            upstream.industry = industry
            async with httpx.AsyncClient(transport=httpx.MockTransport(upstream.handle)) as client:
                session = HistorySession(client, dt.date(2026, 10, 15))
                company = await session.company('600519', allow_financial=True, allow_unknown_industry=True)
                self.assertEqual(company['industry_mapping_version'], CN_INDUSTRY_POLICY)
        upstream = Upstream()
        upstream.industry, upstream.company_type = None, '3'
        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream.handle)) as client:
            company = await HistorySession(client, dt.date(2026, 10, 15)).company('600519', allow_financial=True, allow_unknown_industry=True)
            self.assertEqual(company['company_type'], '3')
        upstream = Upstream()
        upstream.industry, upstream.company_type = '银行', '1'
        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream.handle)) as client:
            with self.assertRaises(DataError) as caught:
                await HistorySession(client, dt.date(2026, 10, 15)).company('600519', allow_financial=True, allow_unknown_industry=True)
        self.assertEqual(caught.exception.code, 'DATA_SCOPE_UNCONFIRMED')
        upstream = Upstream()
        upstream.industry, upstream.company_type = '未来新增分类', '9'
        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream.handle)) as client:
            with self.assertRaises(DataError) as caught:
                await HistorySession(client, dt.date(2026, 10, 15)).company('600519', allow_financial=True, allow_unknown_industry=True)
        self.assertEqual(caught.exception.code, 'DATA_SCOPE_UNCONFIRMED')

    async def test_all_categories_snapshot_raw_hashes_and_unchanged_decimal(self):
        upstream = Upstream()
        result = await self.run_upstream(upstream)
        self.assertEqual(result["request_count"], 11)
        self.assertEqual(result["quality"], "complete")
        self.assertEqual(result["snapshot"]["current"]["fields"]["revenue"]["value_decimal"], "9007199254740993.01")
        self.assertEqual(result["announcement"]["queried_categories"], list(CATEGORIES))
        for raw in result["raw_responses"]:
            body = base64.b64decode(raw["body_base64"], validate=True)
            self.assertEqual(len(body), raw["bytes"])
            self.assertEqual(hashlib.sha256(body).hexdigest(), raw["sha256"])
        shas = {raw["sha256"] for raw in result["raw_responses"]}
        self.assertTrue(all(e["raw_response_sha256"] in shas for e in result["evidence"]))
        self.assertFalse(any("zcfzbDate" in str(call.url) for call in upstream.calls))

    async def test_second_announcement_page_needed_for_latest(self):
        upstream = Upstream()
        upstream.extra_page = True
        result = await self.run_upstream(upstream)
        self.assertEqual(result["request_count"], 12)
        self.assertEqual(result["announcement"]["period"]["type"], "H1")

    async def test_financial_unknown_industry_category_and_exchange_refused(self):
        for key, value, error in (("industry", "银行", "UNSUPPORTED_FINANCIAL_COMPANY"),
                                  ("industry", "未来新增分类", "INDUSTRY_UNCONFIRMED"),
                                  ("category", "基金", "UNSUPPORTED_SECURITY"),
                                  ("market", False, "COMPANY_INFO_FAILED"),
                                  ("market", 0, "COMPANY_INFO_FAILED"),
                                  ("security_type", "上交所B股", "UNSUPPORTED_SECURITY"),
                                  ("company_type", "1", "DATA_SCOPE_UNCONFIRMED")):
            upstream = Upstream()
            setattr(upstream, key, value)
            with self.assertRaises(DataError) as caught: await self.run_upstream(upstream)
            self.assertEqual(caught.exception.code, error)
            self.assertIn("raw_responses", caught.exception.details)
            self.assertFalse(any(str(call.url).split("?")[0] == ANNOUNCEMENT_URL for call in upstream.calls))

    async def test_revision_stops_before_financial_request_and_keeps_notice(self):
        upstream = Upstream()
        upstream.revision = True
        with self.assertRaises(DataError) as caught: await self.run_upstream(upstream)
        self.assertEqual(caught.exception.code, "REVISION_DATA_UNCONFIRMED")
        self.assertTrue(caught.exception.details["announcement"]["is_revision"])
        self.assertEqual(len(upstream.calls), 8)

    async def test_latest_missing_does_not_use_prior_and_noncore_missing_partial(self):
        upstream = Upstream()
        upstream.pending = True
        with self.assertRaises(DataError) as caught: await self.run_upstream(upstream)
        self.assertEqual(caught.exception.code, "LATEST_DATA_PENDING")
        upstream = Upstream()
        upstream.missing_cash = True
        result = await self.run_upstream(upstream)
        self.assertEqual(result["quality"], "partial")
        self.assertIsNone(result["snapshot"]["current"]["fields"]["operating_cash_flow"]["value_decimal"])

    async def test_unfinished_and_contradictory_pagination_never_confirms_latest(self):
        for key in ("pagination_limit", "inconsistent_total"):
            upstream = Upstream()
            setattr(upstream, key, True)
            with self.assertRaises(DataError) as caught: await self.run_upstream(upstream)
            self.assertEqual(caught.exception.code, "ANNOUNCEMENT_FETCH_FAILED")
            self.assertLessEqual(len(upstream.calls), 11)

    async def test_rate_limit_not_retried_and_raw_preserved(self):
        calls = []
        def limited(request):
            calls.append(request)
            return response({"error": "limited"}, 429)
        async with httpx.AsyncClient(transport=httpx.MockTransport(limited)) as client:
            with self.assertRaises(DataError) as caught: await FinanceProvider(client).run("bundle", {"code": "600519"})
        self.assertEqual(caught.exception.code, "SOURCE_RATE_LIMITED")
        self.assertEqual(len(calls), 1)
        self.assertEqual(caught.exception.details["raw_responses"][0]["http_status"], 429)

    async def test_transport_retry_once_within_request_budget(self):
        calls = []
        def broken(request):
            calls.append(request)
            raise httpx.ConnectError("controlled no endpoint", request=request)
        async with httpx.AsyncClient(transport=httpx.MockTransport(broken)) as client:
            with self.assertRaises(DataError) as caught: await FinanceProvider(client).run("company", {"code": "600519"})
        self.assertEqual(caught.exception.code, "SOURCE_TRANSPORT_FAILED")
        self.assertEqual(len(calls), 2)
        async with httpx.AsyncClient(transport=httpx.MockTransport(broken)) as client:
            with self.assertRaises(DataError): await FinanceProvider(client, max_requests=1).run("company", {"code": "600519"})
        self.assertEqual(len(calls), 3)

    async def test_oversized_response_has_no_snapshot_or_sample_fallback(self):
        def large(request): return httpx.Response(200, content=b"x"*(MAX_RESPONSE_BYTES+1))
        async with httpx.AsyncClient(transport=httpx.MockTransport(large)) as client:
            with self.assertRaises(DataError) as caught: await FinanceProvider(client).run("bundle", {"code": "600519"})
        self.assertEqual(caught.exception.code, "SOURCE_RESPONSE_TOO_LARGE")
        self.assertEqual(caught.exception.details["request_count"], 1)

    async def test_cancel_closes_actual_async_stream_before_propagating(self):
        started, closed = asyncio.Event(), asyncio.Event()
        def wait(request): return httpx.Response(200, stream=WaitingStream(started, closed))
        async with httpx.AsyncClient(transport=httpx.MockTransport(wait)) as client:
            task = asyncio.create_task(FinanceProvider(client).run("company", {"code": "600519"}))
            await asyncio.wait_for(started.wait(), 1)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError): await task
            self.assertTrue(closed.is_set())
            self.assertFalse(client.is_closed)

    async def test_cancel_preserves_completed_public_response_diagnostics(self):
        started, closed = asyncio.Event(), asyncio.Event()
        upstream = Upstream()
        def wait_after_directory(request):
            if str(request.url).split("?")[0] == DIRECTORY_URL:
                return upstream.handle(request)
            return httpx.Response(200, stream=WaitingStream(started, closed))
        async with httpx.AsyncClient(transport=httpx.MockTransport(wait_after_directory)) as client:
            provider = FinanceProvider(client)
            task = asyncio.create_task(provider.run("bundle", {"code": "600519"}))
            await asyncio.wait_for(started.wait(), 1)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError): await task
            diagnostics = provider.safe_diagnostics()
            self.assertTrue(closed.is_set())
            self.assertEqual(diagnostics["request_count"], 2)
            self.assertEqual(len(diagnostics["raw_responses"]), 1)
            self.assertEqual(diagnostics["raw_responses"][0]["kind"], "company_directory")

    async def test_whole_request_deadline_closes_slow_body(self):
        started, closed = asyncio.Event(), asyncio.Event()
        calls = []
        def wait(request):
            calls.append(request)
            return httpx.Response(200, stream=WaitingStream(started, closed))
        async with httpx.AsyncClient(transport=httpx.MockTransport(wait)) as client:
            with self.assertRaises(DataError) as caught:
                await FinanceProvider(client, request_timeout=0.02).run("company", {"code": "600519"})
        self.assertEqual(caught.exception.code, "SOURCE_TRANSPORT_FAILED")
        self.assertEqual(len(calls), 2)
        self.assertTrue(closed.is_set())

    async def test_input_cannot_select_old_period_or_arbitrary_url(self):
        upstream = Upstream()
        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream.handle)) as client:
            for payload in ({"code": "600519", "report_period": "2025-06-30"}, {"code": "600519", "url": "https://example.com"}):
                with self.assertRaises(DataError): await FinanceProvider(client).run("bundle", payload)
        self.assertEqual(upstream.calls, [])

    async def test_finance_page_market_identity_required_and_matches_profile(self):
        upstream = Upstream()
        result = await self.run_upstream(upstream, "company")
        self.assertEqual(result["company_metadata"]["exchange"], "SH")
        self.assertEqual(result["company_metadata"]["source_security_code"], "600519.SH")
        # CompanySurvey supplies typed market identity; the two finance HTML
        # identifiers must independently agree with that profile.
        for page in ('<input id="hidctype" value="4">',
                     '<input id="hidctype" value="4"><input id="secuCode123" value="600519.SH"><input id="sCode123" value="SZ600519">',
                     '<input id="hidctype" value="4"><input id="secuCode123" value="000858.SZ"><input id="sCode123" value="SZ000858">',
                     '<input id="hidctype" value="4"><input id="secuCode123" value="600519.SH"><input id="secuCode123" value="600519.SH"><input id="sCode123" value="SH600519">'):
            def handler(request):
                if str(request.url).split("?")[0] == FINANCE_BASE + "Index":
                    return httpx.Response(200, text=page)
                return upstream.handle(request)
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                with self.assertRaises(DataError) as caught:
                    await FinanceProvider(client).run("company", {"code": "600519"})
            self.assertEqual(caught.exception.code, "COMPANY_INFO_FAILED")

    async def test_observed_main_chinext_and_star_profiles_and_industry_paths(self):
        # Minimal factual extracts of four actual 2026-10-15 PageAjax bodies;
        # full source bodies and SHA256 are in the implementation record.
        samples = (
            ("600519", "SH", "贵州茅台", "上交所主板A股", "食品饮料-饮料-白酒", "main", "白酒"),
            ("000858", "SZ", "五粮液", "深交所主板A股", "食品饮料-饮料-白酒", "main", "白酒"),
            ("300750", "SZ", "宁德时代", "深交所创业板A股", "电气设备-电源设备-储能设备", "chinext", "储能设备"),
            ("688981", "SH", "中芯国际", "上交所科创板A股", "电子设备-半导体-集成电路", "star", "集成电路"),
        )
        for code, exchange, name, security_type, industry, board, leaf in samples:
            def observed(request):
                url = str(request.url).split("?")[0]
                if url == DIRECTORY_URL:
                    return response({"stockList": [{"code": code, "category": "A股", "orgId": "observed"+code, "zwjc": name}]})
                if url == COMPANY_URL:
                    self.assertEqual(request.url.params["code"], exchange+code)
                    return response({"jbzl": [{"SECURITY_CODE": code, "SECUCODE": code+"."+exchange, "SECURITY_NAME_ABBR": name,
                                               "SECURITY_TYPE": security_type, "TRADE_MARKET": "上海证券交易所" if exchange == "SH" else "深圳证券交易所", "EM2016": industry}]})
                if url == FINANCE_BASE + "Index":
                    return httpx.Response(200, text=f'<input id="hidctype" value="4"><input id="secuCode123" value="{code}.{exchange}"><input id="sCode123" value="{exchange}{code}">')
                raise AssertionError("No legacy push2 or arbitrary URL is permitted")
            async with httpx.AsyncClient(transport=httpx.MockTransport(observed)) as client:
                result = await FinanceProvider(client).run("company", {"code": code})
            metadata = result["company_metadata"]
            self.assertEqual((metadata["exchange"], metadata["board"], metadata["industry"]), (exchange, board, leaf))
            self.assertEqual(metadata["industry_raw"], industry)
            self.assertEqual(result["raw_responses"][1]["provider"], "eastmoney_companysurvey")


if __name__ == "__main__": unittest.main()
