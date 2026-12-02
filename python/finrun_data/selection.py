"""Pure CNInfo periodic-report selection. Titles are data, never instructions."""
from __future__ import annotations

import datetime as dt
import html
import re
from urllib.parse import urlencode

from .errors import DataError

SHANGHAI = dt.timezone(dt.timedelta(hours=8))
PERIOD_TYPES = {"Q1": "03-31", "H1": "06-30", "Q3": "09-30", "FY": "12-31"}


def normalize_code(value: str) -> tuple[str, str | None]:
    if not isinstance(value, str):
        raise DataError("INVALID_STOCK_CODE", "股票代码必须为六位数字或带SH/SZ交易所标记")
    text = value.strip().upper()
    match = re.fullmatch(r"(?:(SH|SZ))?([0-9]{6})(?:\.(SH|SZ))?", text)
    if not match or (match[1] and match[3] and match[1] != match[3]):
        raise DataError("INVALID_STOCK_CODE", "股票代码格式不支持")
    return match[2], match[1] or match[3]


def period_from_title(title: str) -> dict | None:
    title = re.sub(r"\s+", "", html.unescape(re.sub(r"<[^>]*>", "", title)))
    revision_notice = any(word in title for word in ("更正公告", "修订公告", "补充公告", "会计差错"))
    if ("摘要" in title and not revision_notice) or any(word in title for word in ("英文", "English", "取消", "更新前", "作废", "业绩快报", "业绩预告")):
        return None
    # A filing mentioning a subsidiary's report is not the issuer's periodic report.
    match = re.search(r"(20[0-9]{2})年?(第一季度|一季度|第三季度|三季度|半年度|年度)报告", title)
    if not match:
        return None
    report_type = {"第一季度": "Q1", "一季度": "Q1", "第三季度": "Q3", "三季度": "Q3", "半年度": "H1", "年度": "FY"}[match[2]]
    year = match[1]
    return {"start": year + "-01-01", "end": year + "-" + PERIOD_TYPES[report_type], "type": report_type}


def select_latest_announcement(rows: list[dict], code: str, org_id: str, as_of: dt.date,
                               *, pagination_complete: bool) -> dict:
    if not pagination_complete:
        raise DataError("ANNOUNCEMENT_FETCH_FAILED", "公告查询分页未完成，无法确认最新财报")
    candidates: list[dict] = []
    unbound_revisions: dict[str, str] = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("secCode") != code or row.get("orgId") != org_id:
            raise DataError("ANNOUNCEMENT_FETCH_FAILED", "公告证券身份与查询不一致")
        title = row.get("announcementTitle")
        if not isinstance(title, str) or len(title) > 1024:
            raise DataError("ANNOUNCEMENT_FETCH_FAILED", "公告标题格式发生变化")
        period = period_from_title(title)
        timestamp = row.get("announcementTime")
        if isinstance(timestamp, bool) or not isinstance(timestamp, int):
            raise DataError("ANNOUNCEMENT_FETCH_FAILED", "公告披露时间缺失或格式错误")
        try:
            disclosed = dt.datetime.fromtimestamp(timestamp / 1000, SHANGHAI)
        except (ValueError, OSError, OverflowError) as exc:
            raise DataError("ANNOUNCEMENT_FETCH_FAILED", "公告披露时间超出范围") from exc
        if disclosed.date() > as_of:
            continue
        announcement_id = row.get("announcementId")
        if not isinstance(announcement_id, str) or not re.fullmatch(r"[0-9]{1,32}", announcement_id):
            raise DataError("ANNOUNCEMENT_FETCH_FAILED", "公告缺少可核查的版本身份")
        if not period:
            financial_subject = any(word in title for word in ("会计差错", "追溯调整", "财务报表", "财务信息", "财务数据", "定期报告", "年度报告", "季度报告"))
            correction = any(word in title for word in ("更正", "修订", "追溯调整", "补充"))
            if financial_subject and correction:
                unbound_revisions[announcement_id] = disclosed.date().isoformat()
            continue
        if period["end"] > as_of.isoformat() or disclosed.date().isoformat() < period["end"]:
            raise DataError("ANNOUNCEMENT_FETCH_FAILED", "公告报告期和披露时间冲突")
        detail_url = "https://www.cninfo.com.cn/new/disclosure/detail?" + urlencode({
            "stockCode": code, "announcementId": announcement_id, "orgId": org_id,
            "announcementTime": disclosed.date().isoformat()})
        path = row.get("adjunctUrl", "")
        pdf_url = ("https://static.cninfo.com.cn/" + path) if isinstance(path, str) and re.fullmatch(r"finalpage/[0-9-]+/[A-Za-z0-9_.-]+\.[Pp][Dd][Ff]", path) else None
        revision = any(word in title for word in ("更正", "修订", "更新后", "更新版", "补充"))
        # A notice ABOUT a report is a revision signal, not a full report to analyze.
        cleaned_title = re.sub(r"\s+", "", html.unescape(re.sub(r"<[^>]*>", "", title)))
        full_report = bool(re.search(r"20[0-9]{2}年?(?:第一季度|一季度|第三季度|三季度|半年度|年度)报告(?:全文)?(?:[（(][^()（）]{1,64}[）)])?$", cleaned_title))
        full_report = full_report and not any(word in title for word in ("关于", "的公告", "更正公告", "修订公告", "补充公告", "提示性公告", "披露提示", "会计差错"))
        if not full_report and not revision:
            if any(word in title for word in ("关于", "的公告", "评价", "意见", "审议", "审核", "鉴证", "审计", "督导", "说明", "提示")):
                continue
            raise DataError("ANNOUNCEMENT_FETCH_FAILED", "已识别报告期但全文标题格式尚未确认，不能回退到更旧报告")
        candidates.append({"provider": "cninfo", "announcement_id": announcement_id,
                           "title": html.unescape(re.sub(r"<[^>]*>", "", title)), "period": period,
                           "disclosed_at": disclosed.isoformat(timespec="milliseconds"),
                           "disclosure_precision": "millisecond", "source_url": detail_url, "document_url": pdf_url,
                           "is_revision": revision, "is_full_report": full_report,
                           "latest_status": "source_confirmed_latest", "_time": timestamp})
    if not candidates:
        if unbound_revisions:
            raise DataError("REVISION_DATA_UNCONFIRMED", "已发现无法绑定报告期的财务修订公告", {"announcement": {
                "provider": "cninfo", "latest_status": "revision_data_unconfirmed", "revision_scope": "report_period_unconfirmed",
                "revision_announcement_ids": sorted(set(unbound_revisions))}})
        raise DataError("ANNOUNCEMENT_NOT_FOUND", "所查时间窗内未发现可确认的定期财报")
    latest_period = max(row["period"]["end"] for row in candidates)
    # A correction published before this period ended cannot revise its
    # not-yet-completed report. Keep it as provenance, without blocking every
    # future filing. Notices on/after period end remain conservatively pending.
    historical_unbound = {identity for identity, date in unbound_revisions.items() if date < latest_period}
    relevant_unbound = set(unbound_revisions) - historical_unbound
    period_rows = [row for row in candidates if row["period"]["end"] == latest_period]
    full_rows = [row for row in period_rows if row["is_full_report"]]
    if not full_rows:
        raise DataError("REVISION_DATA_UNCONFIRMED", "已发现最新期报告相关修订，但未取得明确全文版本", {"announcement": {
            "provider": "cninfo", "period": period_rows[0]["period"], "latest_status": "revision_data_unconfirmed",
            "revision_announcement_ids": sorted({row["announcement_id"] for row in period_rows} | relevant_unbound),
            "historical_unbound_revision_ids": sorted(historical_unbound)}})
    chosen = max(full_rows, key=lambda row: (row["_time"], row["announcement_id"]))
    revision_notices = [row for row in period_rows if row["is_revision"]]
    if chosen["is_revision"] or revision_notices or relevant_unbound:
        chosen["is_revision"] = True
        chosen["latest_status"] = "revision_data_unconfirmed"
        chosen["revision_announcement_ids"] = sorted({row["announcement_id"] for row in revision_notices} | relevant_unbound)
        if relevant_unbound:
            chosen["revision_scope"] = "report_period_unconfirmed"
    if historical_unbound:
        chosen["historical_unbound_revision_ids"] = sorted(historical_unbound)
    chosen.pop("_time")
    return chosen
