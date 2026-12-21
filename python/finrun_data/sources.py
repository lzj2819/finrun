"""Bounded async adaptation of public endpoints verified from pinned AKShare.

Endpoint parameters: AKShare MIT commit
fe10d1decb705e5f43cc8ca3339ca39e580fb8f4 stock_info_em.py,
stock_disclosure_cninfo.py and stock_three_report_em.py. This module owns
timeouts, lossless parsing, pagination/identity checks, evidence and fail-closed
selection; it does not import AKShare, write files or access model credentials.
"""
from __future__ import annotations

import asyncio
import base64
import datetime as dt
import hashlib
import json
import re
import uuid
from decimal import Decimal
from html.parser import HTMLParser

import httpx

from .errors import DataError
from .history_model import CN_INDUSTRY_POLICY
from .normalization import comparison_period, normalize_financials
from .selection import SHANGHAI, normalize_code, select_latest_announcement

DIRECTORY_URL = "https://www.cninfo.com.cn/new/data/szse_stock.json"
ANNOUNCEMENT_URL = "https://www.cninfo.com.cn/new/hisAnnouncement/query"
COMPANY_URL = "https://emweb.securities.eastmoney.com/PC_HSF10/CompanySurvey/PageAjax"
FINANCE_BASE = "https://emweb.securities.eastmoney.com/PC_HSF10/NewFinanceAnalysis/"
CATEGORIES = ("category_yjdbg_szsh", "category_bndbg_szsh", "category_sjdbg_szsh", "category_ndbg_szsh", "category_bcgz_szsh")
MAX_RESPONSE_BYTES = 1_048_576
MAX_RAW_TOTAL_BYTES = 8 * 1_048_576
# Explicit, versioned support mapping. Unknown classifications require review.
NONFINANCIAL_INDUSTRIES = frozenset((
    "白酒Ⅱ", "白酒", "电池", "储能设备", "集成电路", "半导体", "消费电子", "光学光电子", "其他电子", "电子元件", "电子化学品Ⅱ",
    "元件", "计算机设备", "软件开发", "IT服务Ⅱ", "通信设备", "通信服务", "互联网服务", "互联网电商",
    "电力", "电网设备", "光伏设备", "风电设备", "其他电源设备Ⅱ", "煤炭开采", "石油石化", "油气开采Ⅱ",
    "化学制药", "中药Ⅱ", "中药", "生物制品", "医疗器械", "医疗服务", "医药商业", "化学原料", "化学制品",
    "农化制品", "化学纤维", "塑料", "橡胶", "钢铁", "有色金属", "工业金属", "小金属", "贵金属",
    "建筑材料", "水泥", "水泥建材", "玻璃玻纤", "装修建材", "房屋建设Ⅱ", "基础建设", "专业工程",
    "建筑装饰", "房地产开发", "房地产服务", "专用设备", "通用设备", "工程机械", "自动化设备", "机械设备",
    "汽车整车", "汽车零部件", "汽车服务", "摩托车及其他", "商用车", "乘用车", "家用电器", "白色家电",
    "黑色家电", "小家电", "厨卫电器", "家电零部件Ⅱ", "食品加工", "饮料乳品", "调味发酵品Ⅱ",
    "休闲食品", "非白酒", "农林牧渔", "种植业", "养殖业", "饲料", "农产品加工", "林业Ⅱ", "渔业",
    "纺织制造", "服装家纺", "造纸", "包装印刷", "家居用品", "文娱用品", "商贸零售", "一般零售",
    "贸易Ⅱ", "专业连锁Ⅱ", "旅游及景区", "酒店餐饮", "教育", "专业服务", "物流", "铁路公路",
    "航运港口", "航空机场", "环保设备Ⅱ", "环境治理", "燃气Ⅱ", "水务及水治理", "军工电子Ⅱ",
    "航空装备Ⅱ", "航天装备Ⅱ", "地面兵装Ⅱ", "航海装备Ⅱ", "游戏Ⅱ", "影视院线", "广告营销", "出版", "电视广播Ⅱ",
))
FINANCIAL_WORDS = ("银行", "证券", "保险", "多元金融", "信托", "金融服务", "金融科技")
SECURITY_TYPES = {"上交所主板A股": ("SH", "上海证券交易所", "main"),
                  "上交所科创板A股": ("SH", "上海证券交易所", "star"),
                  "深交所主板A股": ("SZ", "深圳证券交易所", "main"),
                  "深交所创业板A股": ("SZ", "深圳证券交易所", "chinext")}


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


def parse_source_json(raw: bytes) -> dict:
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise DataError("SOURCE_FORMAT_CHANGED", "来源JSON存在重复键")
            result[key] = value
        return result

    def reject_constant(value):
        raise DataError("SOURCE_FORMAT_CHANGED", "来源JSON含非有限数值")

    try:
        value = json.loads(raw.decode("utf-8-sig"), parse_float=Decimal, parse_constant=reject_constant, object_pairs_hook=unique)
    except (ValueError, UnicodeError, RecursionError) as exc:
        if isinstance(exc, DataError):
            raise
        raise DataError("SOURCE_FORMAT_CHANGED", "来源没有返回合法UTF-8 JSON") from exc
    if not isinstance(value, dict):
        raise DataError("SOURCE_FORMAT_CHANGED", "来源JSON根必须为对象")
    return value


class _CompanyTypeParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = []
        self.security_codes = []
        self.market_codes = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if values.get("id") == "hidctype":
            self.values.append(values.get("value"))
        elif values.get("id") == "secuCode123":
            self.security_codes.append(values.get("value"))
        elif values.get("id") == "sCode123":
            self.market_codes.append(values.get("value"))


class _Session:
    def __init__(self, client: httpx.AsyncClient, max_requests: int, max_pages: int, timeout: float, as_of: dt.date):
        self.client, self.max_requests, self.max_pages, self.timeout, self.as_of = client, max_requests, max_pages, timeout, as_of
        self.raw_responses: list[dict] = []
        self.request_count, self.page_count, self.raw_bytes = 0, 0, 0

    async def request(self, provider: str, kind: str, url: str, *, params=None, form=None, json_response=True):
        method = "POST" if form is not None else "GET"
        params, form = params or {}, form
        for attempt in range(2):
            if self.request_count >= self.max_requests:
                raise DataError("SOURCE_BUDGET_EXCEEDED", "来源请求次数达到上限")
            self.request_count += 1
            started = utc_now()
            try:
                # httpx's phase timeouts alone are not a whole-request deadline.
                async with asyncio.timeout(self.timeout):
                    async with self.client.stream(method, url, params=params, data=form,
                                                  headers={"User-Agent": "FinRunData/0.2", "Accept": "application/json,text/html;q=0.9",
                                                           "Referer": "https://www.cninfo.com.cn/" if provider == "cninfo" else "https://emweb.securities.eastmoney.com/"},
                                                  timeout=self.timeout, follow_redirects=False) as response:
                        raw = bytearray()
                        async for chunk in response.aiter_bytes():
                            if len(raw) + len(chunk) > MAX_RESPONSE_BYTES or self.raw_bytes + len(raw) + len(chunk) > MAX_RAW_TOTAL_BYTES:
                                raise DataError("SOURCE_RESPONSE_TOO_LARGE", "来源响应超过单次或累计字节上限")
                            raw.extend(chunk)
                        body = bytes(raw)
                        self.raw_bytes += len(body)
                        record = {"id": f"raw.{len(self.raw_responses)+1:03d}", "provider": provider, "kind": kind,
                                  "request": {"method": method, "url": url, "params": params, "form": form},
                                  "started_at": started, "finished_at": utc_now(), "http_status": response.status_code,
                                  "content_type": response.headers.get("content-type", ""),
                                  "body_base64": base64.b64encode(body).decode("ascii"),
                                  "sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body)}
                        self.raw_responses.append(record)
                        if response.status_code == 429:
                            raise DataError("SOURCE_RATE_LIMITED", "来源限流，停止本次查询且不自动重试")
                        if response.status_code in (401, 403):
                            raise DataError("SOURCE_ACCESS_DENIED", "公开来源拒绝访问，停止且不绕过限制")
                        if not 200 <= response.status_code < 300:
                            raise DataError("SOURCE_HTTP_ERROR", "公开来源返回非成功状态", {"http_status": response.status_code})
                        if not body:
                            raise DataError("SOURCE_EMPTY_RESPONSE", "公开来源返回空响应")
                        return (parse_source_json(body) if json_response else body.decode("utf-8-sig")), record
            except (httpx.TransportError, TimeoutError) as exc:
                # One bounded retry only for read-only public requests. The
                # operation cancellation/deadline interrupts both send and wait.
                if attempt == 0 and self.request_count < self.max_requests:
                    await asyncio.sleep(0.15)
                    continue
                raise DataError("SOURCE_TRANSPORT_FAILED", "公开来源连接或读取超时", {"exception_type": type(exc).__name__}) from exc

    async def company(self, raw_code: str, *, allow_financial: bool = False, allow_unknown_industry: bool = False) -> dict:
        code, hinted_exchange = normalize_code(raw_code)
        directory, directory_record = await self.request("cninfo", "company_directory", DIRECTORY_URL)
        stocks = directory.get("stockList")
        if not isinstance(stocks, list) or not stocks:
            raise DataError("COMPANY_INFO_FAILED", "证券目录不可用，不能据此判断股票不存在")
        matches = [row for row in stocks if isinstance(row, dict) and row.get("code") == code]
        if not matches:
            raise DataError("STOCK_NOT_FOUND", "本次成功取得的证券目录中未找到该代码")
        if len(matches) != 1:
            raise DataError("COMPANY_INFO_FAILED", "证券目录身份不唯一")
        entry = matches[0]
        if entry.get("category") != "A股":
            raise DataError("UNSUPPORTED_SECURITY", "首版仅支持沪深A股上市公司")
        if not isinstance(entry.get("orgId"), str) or not re.fullmatch(r"[A-Za-z0-9]{1,64}", entry["orgId"]):
            raise DataError("COMPANY_INFO_FAILED", "证券目录缺少可核查机构身份")
        # Prefix chooses a routing hint only. Membership/category and the
        # response's code + industry and the finance page's independent
        # security/market identifiers + company type are mandatory.
        route_exchange = "SH" if code.startswith("6") else "SZ"
        info, info_record = await self.request("eastmoney_companysurvey", "company_info", COMPANY_URL,
                                              params={"code": route_exchange+code})
        basic = info.get("jbzl")
        if not isinstance(basic, list) or len(basic) != 1 or not isinstance(basic[0], dict):
            raise DataError("COMPANY_INFO_FAILED", "公司概况未返回唯一的结构化基本资料")
        data = basic[0]
        if data.get("SECURITY_CODE") != code:
            raise DataError("COMPANY_INFO_FAILED", "公司来源证券代码身份未确认")
        security_type = data.get("SECURITY_TYPE")
        if security_type not in SECURITY_TYPES:
            raise DataError("UNSUPPORTED_SECURITY", "公司概况证券类型不属于已确认的沪深A股板块")
        profile_exchange, trade_market, board = SECURITY_TYPES[security_type]
        if data.get("SECUCODE") != code+"."+profile_exchange or data.get("TRADE_MARKET") != trade_market:
            raise DataError("COMPANY_INFO_FAILED", "公司概况证券代码、市场与证券类型不一致")
        name, industry_raw = data.get("SECURITY_NAME_ABBR"), data.get("EM2016")
        if not isinstance(name, str) or not name.strip() or len(name) > 128 or (not allow_unknown_industry and (not isinstance(industry_raw, str) or not industry_raw)) or (industry_raw is not None and (not isinstance(industry_raw, str) or len(industry_raw) > 256)):
            raise DataError("COMPANY_INFO_FAILED", "公司简称或行业字段缺失")
        industry_raw = industry_raw or ''
        industry = industry_raw.split("-")[-1].strip()
        financial = any(word in industry_raw for word in FINANCIAL_WORDS)
        if financial and not allow_financial:
            raise DataError("UNSUPPORTED_FINANCIAL_COMPANY", "首版不支持金融行业")
        if not financial and industry not in NONFINANCIAL_INDUSTRIES and not allow_unknown_industry:
            raise DataError("INDUSTRY_UNCONFIRMED", "暂无法确认支持范围：来源行业不在当前版本映射中", {"industry": industry})
        page, type_record = await self.request("eastmoney_finance", "company_type", FINANCE_BASE + "Index",
                                              params={"type": "web", "code": (profile_exchange+code).lower()}, json_response=False)
        parser = _CompanyTypeParser()
        parser.feed(page)
        if len(parser.security_codes) != 1 or len(parser.market_codes) != 1 or not isinstance(parser.security_codes[0], str):
            raise DataError("COMPANY_INFO_FAILED", "报表页面未返回唯一的证券及交易所标识，不能从代码前缀猜测")
        security_match = re.fullmatch(r"([0-9]{6})\.(SH|SZ)", parser.security_codes[0])
        if not security_match or security_match[1] != code or parser.market_codes[0] != security_match[2]+code:
            raise DataError("COMPANY_INFO_FAILED", "报表页面证券代码与交易所标识冲突")
        exchange = security_match[2]
        if exchange != profile_exchange:
            raise DataError("COMPANY_INFO_FAILED", "公司概况与报表页面的交易所身份冲突")
        supported_prefixes = ("600", "601", "603", "605", "688", "689") if exchange == "SH" else ("000", "001", "002", "003", "300", "301")
        if not code.startswith(supported_prefixes) or (hinted_exchange and hinted_exchange != exchange):
            raise DataError("UNSUPPORTED_SECURITY", "交易所标记冲突或不属于首版沪深A股范围")
        financial_types = {'1': '证券', '2': '保险', '3': '银行'}
        ctype = parser.values[0] if len(parser.values) == 1 else None
        financial_template_ok = (allow_financial and ctype in financial_types and
                                 ((financial and financial_types[ctype] in industry_raw) or
                                  (allow_unknown_industry and not financial)))
        if ctype != '4' and not financial_template_ok:
            raise DataError("DATA_SCOPE_UNCONFIRMED", "来源公司类型不是已验证的非金融合并报表类型")
        return {"code": code, "exchange": exchange, "name": name, "directory_name": entry.get("zwjc"),
                "security_category": "A股", "org_id": entry["orgId"], "industry": industry, "company_type": ctype,
                "industry_raw": industry_raw, "industry_mapping_version": CN_INDUSTRY_POLICY if allow_unknown_industry else "eastmoney-em2016-leaf-nonfinancial.1",
                "source_security_type": security_type, "source_trade_market": trade_market, "board": board,
                "identity_mapping_version": "cninfo-companysurvey-finance-index.3", "verified_at": type_record["finished_at"],
                "source_security_code": parser.security_codes[0], "source_market_code": parser.market_codes[0],
                "source_response_ids": [directory_record["id"], info_record["id"], type_record["id"]]}

    async def discover(self, company: dict) -> dict:
        rows, seen = [], {}
        for category in CATEGORIES:
            received_count, expected_total = 0, None
            for page in range(1, self.max_pages + 1):
                if self.page_count >= self.max_pages:
                    raise DataError("ANNOUNCEMENT_FETCH_FAILED", "公告总分页预算耗尽，无法确认最新性")
                self.page_count += 1
                try:
                    obj, record = await self.request("cninfo", "periodic_announcements", ANNOUNCEMENT_URL, form={
                        "pageNum": str(page), "pageSize": "30", "column": "szse", "tabName": "fulltext", "plate": "",
                        "stock": f"{company['code']},{company['org_id']}", "searchkey": "", "secid": "", "category": category, "trade": "",
                        "seDate": f"{self.as_of.year-1}-01-01~{self.as_of.isoformat()}", "sortName": "", "sortType": "", "isHLtitle": "true"})
                except DataError as error:
                    raise DataError("ANNOUNCEMENT_FETCH_FAILED", "定期报告公告查询失败，无法确认最新性", {"source_error_code": error.code}) from error
                items = obj.get("announcements")
                total = obj.get("totalAnnouncement")
                if items is None and total == 0:
                    items = []
                if not isinstance(items, list) or not isinstance(total, int) or isinstance(total, bool) or total < 0:
                    raise DataError("ANNOUNCEMENT_FETCH_FAILED", "公告来源分页格式发生变化")
                if expected_total is not None and total != expected_total:
                    raise DataError("ANNOUNCEMENT_FETCH_FAILED", "公告查询期间记录总量发生变化")
                expected_total = total
                received_count += len(items)
                for row in items:
                    if not isinstance(row, dict):
                        raise DataError("ANNOUNCEMENT_FETCH_FAILED", "公告记录格式错误")
                    identity = row.get("announcementId")
                    if identity in seen:
                        if seen[identity] != row:
                            raise DataError("ANNOUNCEMENT_FETCH_FAILED", "跨页查询中同一公告内容发生变化")
                    else:
                        rows.append(row)
                        seen[identity] = row
                has_more = obj.get("hasMore")
                if not isinstance(has_more, bool):
                    raise DataError("ANNOUNCEMENT_FETCH_FAILED", "公告来源缺少分页完成证据")
                if not has_more:
                    if received_count != total:
                        raise DataError("ANNOUNCEMENT_FETCH_FAILED", "公告总量与分页完成标记冲突")
                    break
                if not items or page * 30 >= total:
                    raise DataError("ANNOUNCEMENT_FETCH_FAILED", "公告分页发生矛盾，停止最新性确认")
            else:
                raise DataError("ANNOUNCEMENT_FETCH_FAILED", "公告分页未完成，无法确认最新性")
        announcement = select_latest_announcement(rows, company["code"], company["org_id"], self.as_of, pagination_complete=True)
        announcement.update(queried_at=utc_now(), query_start=f"{self.as_of.year-1}-01-01", query_end=self.as_of.isoformat(),
                            queried_categories=list(CATEGORIES), pagination_complete=True,
                            source_response_ids=[record["id"] for record in self.raw_responses if record["kind"] == "periodic_announcements"])
        return announcement

    async def bundle(self, company: dict, announcement: dict, snapshot_id: str) -> dict:
        if announcement["is_revision"]:
            raise DataError("REVISION_DATA_UNCONFIRMED", "已发现最新期修订，无法证明结构化数据已经同步", {"announcement": announcement})
        dates = announcement["period"]["end"] + "," + comparison_period(announcement["period"])["end"]
        statements = {}
        for kind, endpoint in (("balance_sheet", "zcfzbAjaxNew"), ("income_statement", "lrbAjaxNew"), ("cash_flow", "xjllbAjaxNew")):
            obj, record = await self.request("eastmoney_finance", kind, FINANCE_BASE+endpoint,
                                             params={"companyType": company["company_type"], "reportDateType": "0", "reportType": "1",
                                                     "dates": dates, "code": company["exchange"]+company["code"]})
            rows = obj.get("data")
            if rows is None:
                rows = []
            if not isinstance(rows, list):
                raise DataError("SOURCE_FORMAT_CHANGED", "财务数据未返回对象列表")
            statements[kind] = rows, record
        return normalize_financials(company, announcement, statements, snapshot_id)


class FinanceProvider:
    """A provider can be reused sequentially; concurrent calls are rejected.

    Injected clients remain caller-owned. Cancellation is never caught as a
    source failure; async stream context exits before cancellation propagates.
    """
    def __init__(self, client: httpx.AsyncClient | None = None, *, as_of: dt.date | None = None,
                 max_requests: int = 32, max_pages: int = 8, request_timeout: float = 15.0):
        if not 1 <= max_requests <= 32 or not 1 <= max_pages <= 8 or not 0 < request_timeout <= 15:
            raise ValueError("Provider budgets exceed registered limits")
        self.client, self.as_of = client, as_of
        self.max_requests, self.max_pages, self.request_timeout = max_requests, max_pages, request_timeout
        self._active = False
        self._diagnostics: dict = {}

    def safe_diagnostics(self) -> dict:
        """Call after run has exited; only bounded public-source evidence."""
        return dict(self._diagnostics)

    async def run(self, kind: str, payload: dict) -> dict:
        if kind == 'history_identity':
            from .history_identity import identity
            return await identity(payload)
        if kind == 'history_analysis_bundle':
            from .history_analysis import analysis_bundle
            return await analysis_bundle(payload)
        if kind == 'history_bundle':
            from .history_cache import default_service
            return await default_service().run(payload)
        if kind not in ("company", "discover", "bundle", "check_version"):
            raise DataError("INVALID_OPERATION_KIND", "不支持的数据操作类型")
        if not isinstance(payload, dict) or set(payload) - {"code", "snapshot_id"}:
            raise DataError("INVALID_OPERATION_INPUT", "数据操作输入包含未知字段")
        code = payload.get("code")
        normalize_code(code)
        snapshot_id = payload.get("snapshot_id", "online."+uuid.uuid4().hex)
        if not isinstance(snapshot_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", snapshot_id):
            raise DataError("INVALID_OPERATION_INPUT", "快照身份格式错误")
        if self._active:
            raise DataError("PROVIDER_BUSY", "每个数据操作应使用独立的来源适配器")
        self._active, self._diagnostics = True, {}
        try:
            if self.client is not None:
                return await self._run(self.client, kind, payload, code, snapshot_id)
            async with httpx.AsyncClient(limits=httpx.Limits(max_connections=2, max_keepalive_connections=1), follow_redirects=False) as client:
                return await self._run(client, kind, payload, code, snapshot_id)
        finally:
            self._active = False

    async def _run(self, client, kind, payload, code, snapshot_id):
        session = _Session(client, self.max_requests, self.max_pages, self.request_timeout,
                           self.as_of or dt.datetime.now(SHANGHAI).date())
        try:
            company = await session.company(code)
            result = {"schema_version": "0.2.0", "company_metadata": company}
            if kind != "company":
                announcement = await session.discover(company)
                result["announcement"] = announcement
                if kind in ("bundle", "check_version"):
                    try:
                        result.update(await session.bundle(company, announcement, snapshot_id))
                    except DataError as error:
                        # These two states prove that discovery succeeded but
                        # cannot yet supply an analysable frozen input. They
                        # are not source failures and must never reuse an old
                        # period or invent a snapshot. Ordinary bundle keeps
                        # its existing fail-closed contract.
                        availability = {"LATEST_DATA_PENDING": "waiting_data",
                                        "REVISION_DATA_UNCONFIRMED": "revision_unconfirmed"}.get(error.code)
                        if kind != "check_version" or availability is None:
                            raise
                        return {"schema_version": "0.3.0", "availability": availability,
                                "error_code": error.code, "company_metadata": company,
                                "announcement": announcement, "raw_responses": session.raw_responses,
                                "request_count": session.request_count}
            result["raw_responses"] = session.raw_responses
            result["request_count"] = session.request_count
            if kind == "check_version":
                # Freeze this exact envelope before ACK. A later monitor run
                # consumes these bytes rather than asking for 'latest' again.
                return {"schema_version": "0.3.0", "availability": "ready", "envelope": result}
            return result
        except DataError as error:
            error.details.setdefault("raw_responses", session.raw_responses)
            error.details.setdefault("request_count", session.request_count)
            if "announcement" in locals():
                error.details.setdefault("announcement", announcement)
            raise
        finally:
            self._diagnostics = {"raw_responses": session.raw_responses, "request_count": session.request_count}
            if "announcement" in locals():
                self._diagnostics["announcement"] = announcement
