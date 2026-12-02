"""One offline reading object for evidence reports, HTML, Markdown and ZIP.

This is an isolated renderer, not a production publisher or semantic evaluator.
Original filing HTML is never executed. All model numbers are bound slots.
"""
from __future__ import annotations

import copy
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from html import escape
import io
import json
import re
from urllib.parse import urlsplit, quote
import zipfile

from .evidence_research_experimental import digest, validate_claims, PLACEHOLDER

VERSION = "financial-evidence-reading.experimental.2"
LABELS = {"revenue": "营业收入", "parent_net_profit": "归母净利润", "operating_cash_flow": "经营现金流"}
KINDS = {"numeric_fact": "程序计算事实", "company_explanation": "公司披露解释",
         "cross_evidence_synthesis": "跨证据综合", "unverified": "待核实"}


def official_url(value):
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or parsed.netloc != "www.sec.gov" or
            not parsed.path.startswith("/Archives/edgar/data/") or parsed.query or parsed.fragment or
            not re.fullmatch(r"[A-Za-z0-9_./-]+", parsed.path) or ".." in parsed.path.split("/")):
        raise ValueError("UNSAFE_OFFICIAL_URL")
    return value


def value_of(item):
    return item.get("value_decimal", item.get("value"))


def display_number(item, calculation=False):
    value = value_of(item)
    if value is None:
        return "尚不能确认"
    number = Decimal(str(value))
    if not number.is_finite():
        raise ValueError("INVALID_NUMERIC_VALUE")
    if calculation:
        return f"{(number * 100).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):+,.2f}%"
    if item.get("unit") != "USD":
        raise ValueError("UNSUPPORTED_DISPLAY_UNIT")
    return f"{(number / Decimal(100000000)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):,.2f}亿美元"


def build_reading(bundle):
    if bundle["provenance"]["model_mode"] != "mock":
        raise ValueError("OFFLINE_MOCK_ONLY")
    checkpoint = bundle["checkpoint"]
    if (checkpoint.get("binding") != digest({key: bundle[key] for key in ("frozen", "facts", "calculations", "evidence")}) or
            bundle["frozen"].get("fact_snapshot_hash") != digest(bundle["facts"])):
        raise ValueError("RUN_INPUT_BINDING_MISMATCH")
    state, ledger = checkpoint["state"], checkpoint["ledger"]
    review, claims = state.get("review") or {}, state["claims"]
    if (state["phase"] != "reviewed_experimental" or review.get("decision") != "pass" or
            review.get("parent_sha256") != digest(claims) or
            review.get("model_version") != bundle["frozen"]["model_version"] or
            len(review.get("claim_ids", [])) != len(claims) or
            set(review.get("claim_ids", [])) != {claim["claim_id"] for claim in claims}):
        raise ValueError("UNBOUND_OR_MISSING_REVIEW")
    if not (0 <= ledger["sends"] <= 6 and 0 <= ledger["tools"] <= 32 and
            0 <= ledger["active_seconds"] <= 600) or ledger.get("unknown_reply"):
        raise ValueError("INVALID_FINAL_LEDGER")
    documents = copy.deepcopy(bundle["documents"])
    if len(documents) != 2 or len({d["raw_sha256"] for d in documents}) != 2:
        raise ValueError("INVALID_REPORT_DOCUMENTS")
    by_hash = {d["raw_sha256"]: d for d in documents}
    if set(by_hash) != set(bundle["frozen"]["documents"]) or any(d["cik"] != bundle["company"]["cik"] for d in documents):
        raise ValueError("REPORT_COMPANY_OR_VERSION_MISMATCH")
    for document in documents:
        official_url(document["official_url"])
        date.fromisoformat(document["report_period"])
        if bundle["frozen"]["document_periods"].get(document["raw_sha256"]) != document["report_period"]:
            raise ValueError("DOCUMENT_PERIOD_BINDING_MISMATCH")
        if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", document["accession"]):
            raise ValueError("INVALID_ACCESSION")
    available = {key: bundle["evidence"][key] for key in state["available_evidence"]}
    periods = set(bundle["frozen"]["document_periods"].values()) | {p for f in bundle["facts"].values() for p in f.get("periods", [])}
    validate_claims(claims, bundle["facts"], bundle["calculations"], available, state["questions"], periods)
    for period in periods:
        date.fromisoformat(period)
    evidence = []
    referenced = {ref for claim in claims for ref in claim["evidence_refs"]}
    for reference in sorted(referenced):
        item = available[reference]
        block = item["block"]
        document = by_hash[item["document_sha256"]]
        if block["document_sha256"] != document["raw_sha256"]:
            raise ValueError("CROSS_VERSION_BLOCK")
        import hashlib
        if hashlib.sha256(block["source_text"].encode("utf8")).hexdigest() != block["chunk_sha256"]:
            raise ValueError("CHUNK_HASH_MISMATCH")
        evidence.append({"id": reference, "anchor": "evidence-" + digest(reference)[:20],
                         "source_text": block["source_text"], "dom_locator": block["dom_locator"],
                         "section_path": block["section_path"], "type": block["type"],
                         "chunk_sha256": block["chunk_sha256"], "document_sha256": document["raw_sha256"],
                         "accession": document["accession"], "official_url": document["official_url"],
                         "report_period": document["report_period"],
                         "table_semantics": "表头、单位及脚注关联仅在已核对范围内成立，不能推及整份文档"})
    rendered_claims = []
    for claim in claims:
        def slot(match):
            kind, identifier = match.groups()
            return display_number(bundle["facts"][identifier] if kind == "fact" else bundle["calculations"][identifier], kind == "calculation")
        row = copy.deepcopy(claim)
        row["text_zh"] = PLACEHOLDER.sub(slot, claim["text_zh"])
        row["kind_label"] = KINDS[claim["type"]]
        row["topic_label"] = "、".join(LABELS.get(ref.removeprefix("base_"), next(
            (q.get("title", "补充研究") for q in state["questions"] if q["question_id"] == ref), "补充研究"))
            for ref in claim["question_refs"])
        rendered_claims.append(row)
    metrics = []
    for field, label in LABELS.items():
        values = [{"id": key, **copy.deepcopy(item)} for key, item in bundle["facts"].items()
                  if item.get("field") == field and value_of(item) is not None]
        values.sort(key=lambda item: item.get("period_end", max(item.get("periods", [""]))))
        if len(values) != 2:
            metrics.append({"field": field, "label": label, "status": "unknown", "values": []})
            continue
        for item in values:
            if item.get("alignment") != "aligned" or item.get("document_sha256") not in by_hash:
                raise ValueError("UNALIGNED_METRIC")
            item["display"] = display_number(item)
            item["exact"] = str(value_of(item)) + " USD"
            date.fromisoformat(item["period_start"])
            date.fromisoformat(item["period_end"])
            item["source_url"] = by_hash[item["document_sha256"]]["official_url"]
            matches = item.get("inline_matches", [])
            if matches and matches[0].get("id"):
                item["source_url"] += "#" + quote(matches[0]["id"], safe="")
        change = next(({"id": key, **copy.deepcopy(item)} for key, item in bundle["calculations"].items()
                       if item.get("field") == field), None)
        if change:
            change["display"] = display_number(change, True)
        metrics.append({"field": field, "label": label, "status": "available", "values": values, "change": change})
    reading = {"version": VERSION, "status": "offline_report_candidate_not_published", "company": copy.deepcopy(bundle["company"]),
            "notice": "离线报告候选：真实SEC原文与程序数值；中文解读及审核为模拟工作流样稿。",
            "documents": documents, "metrics": metrics, "claims": rendered_claims, "evidence": evidence,
            "questions": copy.deepcopy(state["questions"]), "coverage": copy.deepcopy(bundle["coverage"]),
            "technical": {"bundle_sha256": digest(bundle), "frozen": copy.deepcopy(bundle["frozen"]),
                          "ledger": copy.deepcopy(ledger), "review": copy.deepcopy(review),
                          "provenance": copy.deepcopy(bundle["provenance"]),
                          "semantic_accuracy": None, "live_token_count": None}}
    reading["reading_sha256"] = digest(reading)
    return reading


def check_reading(reading):
    plain = {key: value for key, value in reading.items() if key != "reading_sha256"}
    if reading.get("version") != VERSION or digest(plain) != reading.get("reading_sha256"):
        raise ValueError("READING_HASH_MISMATCH")


def render_markdown(reading):
    check_reading(reading)
    lines = [f"# {markdown_text(reading['company']['name'])}：两期财报变化", "", reading["notice"], "", "## 变化概览", ""]
    for metric in reading["metrics"]:
        if metric["status"] == "unknown":
            lines.append(f"- {metric['label']}：尚不能确认。")
            continue
        previous, current = metric["values"]
        change = (metric.get("change") or {}).get("display", "同比尚不能确认")
        lines += [f"- {metric['label']}：{previous['display']} → {current['display']}；同比 {change}。",
                  f"  实际期间：{previous['period_start']} 至 {previous['period_end']}；{current['period_start']} 至 {current['period_end']}。",
                  f"  [前期数值原文]({previous['source_url']}) · [本期数值原文]({current['source_url']})",
                  f"![{metric['label']}两期比较](charts/{metric['field']}.svg)", ""]
    lines += ["", "## 变化解释与待核实问题", ""]
    for claim in reading["claims"]:
        lines += [f"### {markdown_text(claim['topic_label'])}：{claim['kind_label']}", "", markdown_text(claim["text_zh"]), ""]
        for reference in claim["evidence_refs"]:
            evidence = next(e for e in reading["evidence"] if e["id"] == reference)
            lines.append(f"[查看原文片段](#{evidence['anchor']})")
        for label, key in (("适用范围", "scope"), ("实际期间", "periods"), ("限制", "limitations"), ("冲突", "conflicts")):
            value = claim[key]
            if value:
                lines.append(f"{label}：{markdown_text('；'.join(value) if isinstance(value, list) else value)}")
        lines.append("")
    lines += ["## 原文证据", ""]
    for evidence in reading["evidence"]:
        lines += [f"<a id=\"{evidence['anchor']}\"></a>", f"### {evidence['accession']} · {evidence['report_period']}", "",
                  f"[SEC原文]({evidence['official_url']})", "", f"位置：{markdown_text(evidence['dom_locator'])}", "",
                  markdown_text(evidence["source_text"]), ""]
    lines += ["## 覆盖情况与技术记录", "", "未覆盖范围、精确数值及冻结版本见同包 reading.json；没有完成整份年报审阅。", ""]
    return "\n".join(lines)


def markdown_text(value):
    # Source/model text cannot introduce HTML, images, executable URLs or headings.
    return re.sub(r"([\\`*_{}\[\]()#+.!|>~-])", r"\\\1", escape(value, quote=False)).replace("\n", "  \n")


def render_html(reading):
    check_reading(reading)
    out = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">',
           '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; img-src \'self\' data:; style-src \'unsafe-inline\'; script-src \'none\'; base-uri \'none\'">',
           '<title>两期财报变化</title><style>body{margin:0;background:#f4f6f8;color:#172b3a;font:17px/1.8 system-ui,"Microsoft YaHei",sans-serif}main{max-width:980px;margin:auto;padding:32px 20px}h1{line-height:1.35}h2{margin-top:2em}.notice,.claim,.metric,details{background:white;padding:18px;margin:16px 0;border-radius:12px}img{max-width:100%;height:auto}a{color:#075d91}small,.meta{color:#4c6272}.meta{overflow-wrap:anywhere;word-break:break-word}pre,.quote{white-space:pre-wrap;overflow-wrap:anywhere;word-break:break-word}summary{cursor:pointer}details:target{outline:2px solid #126a83;background:#edf8fb}.tag{font-size:14px;color:#47586b}.value{font-weight:650;font-size:23px}code{overflow-wrap:anywhere} @media(max-width:500px){main{padding:18px 12px}.value{font-size:20px}}</style><main>',
           f'<h1>{escape(reading["company"]["name"])}：两期财报变化</h1><p class="notice">{escape(reading["notice"])}</p><h2>变化概览</h2>']
    for metric in reading["metrics"]:
        if metric["status"] == "unknown":
            out.append(f'<section class="metric">{metric["label"]}：尚不能确认</section>')
            continue
        previous, current = metric["values"]
        change = (metric.get("change") or {}).get("display", "同比尚不能确认")
        out.append(f'<section class="metric"><h3>{metric["label"]}</h3><div class="value">{previous["display"]} → {current["display"]}</div><p>同比 {change}</p><p class="meta">实际期间：{previous["period_start"]} 至 {previous["period_end"]}；{current["period_start"]} 至 {current["period_end"]}</p><p><a href="{escape(previous["source_url"], quote=True)}">前期数值原文</a> · <a href="{escape(current["source_url"], quote=True)}">本期数值原文</a></p><img src="charts/{metric["field"]}.svg" alt="{metric["label"]}两期比较"><details><summary>精确值与口径</summary><p>{previous["exact"]} → {current["exact"]}</p><p>来源为已对齐公告；图表和概览仅作显示换算，不增加财务定义。</p></details></section>')
    out.append('<h2>变化解释与待核实问题</h2>')
    for claim in reading["claims"]:
        out.append(f'<section class="claim"><span class="tag">{escape(claim["topic_label"])} · {claim["kind_label"]}</span><p>{escape(claim["text_zh"])}</p>')
        out.append('<p class="meta">适用期间：' + escape('、'.join(claim["periods"])) + '</p>')
        for reference in claim["evidence_refs"]:
            evidence = next(e for e in reading["evidence"] if e["id"] == reference)
            out.append(f'<a href="#{evidence["anchor"]}">查看原文片段</a> ')
        if claim["limitations"]:
            out.append('<p>限制：' + escape('；'.join(claim["limitations"])) + '</p>')
        if claim["conflicts"]:
            out.append('<p>冲突：' + escape('；'.join(claim["conflicts"])) + '</p>')
        out.append('</section>')
    out.append('<h2>原文证据</h2><p>以下片段按冻结文件位置定位，原文作为文本展示。</p>')
    for evidence in reading["evidence"]:
        out.append(f'<details id="{evidence["anchor"]}"><summary>{evidence["accession"]} · 报告期末 {evidence["report_period"]}</summary><p><a href="{escape(evidence["official_url"], quote=True)}" rel="noreferrer">SEC原文</a></p><p class="meta">章节：{escape(" / ".join(evidence["section_path"]))}</p><p class="meta">DOM：{escape(evidence["dom_locator"])}</p><div class="quote">{escape(evidence["source_text"])}</div></details>')
    technical = {"coverage": reading["coverage"], "technical": reading["technical"]}
    out.append('<details><summary>覆盖情况与技术记录</summary><p>未完成整份年报审阅；模拟审核不代表金融分析质量。</p><pre>' + escape(json.dumps(technical, ensure_ascii=False, indent=2)) + '</pre></details></main></html>')
    return "\n".join(out)


def zip_bytes(reading, charts):
    check_reading(reading)
    expected = {"charts/" + item["field"] + ".svg" for item in reading["metrics"] if item["status"] == "available"}
    if set(charts) != expected or any(not isinstance(value, bytes) for value in charts.values()):
        raise ValueError("INVALID_CHART_MEMBERS")
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        members = {"reading.json": json.dumps(reading, ensure_ascii=False, indent=2).encode("utf8"),
                   "report.md": render_markdown(reading).encode("utf8"), "report.html": render_html(reading).encode("utf8"), **charts}
        for name, content in sorted(members.items()):
            if name.startswith("/") or ".." in name.split("/"):
                raise ValueError("UNSAFE_EXPORT_PATH")
            info = zipfile.ZipInfo(name, (2026, 10, 29, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, content)
    return stream.getvalue()
