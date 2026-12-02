"""Build source-first agent candidates; no model, retrieval, or network calls."""
import argparse
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import html as html_escape
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
from finrun_data.candidate_annotations import _xpath, validate_candidates
from lxml import html


SPECS = {
"AAPL": {
4: ("公司没有在已核查片段中给出涵盖全公司的单一原因。按产品披露，iPhone增长来自Pro机型，Mac增长主要来自笔记本和台式机，服务增长主要来自广告、App Store和云服务；iPad Air、mini及iPad增长部分被Pro下降抵消，穿戴、家居及配件下降。大中华区iPhone下降被Mac增长部分抵消。产品和地区是不同视角，不能相加重复计量，也不能以服务增长代替全部收入解释。", ["/html/body/div[382]", "/html/body/div[383]/table", "/html/body/div[384]", "/html/body/div[387]", "/html/body/div[390]", "/html/body/div[393]", "/html/body/div[396]", "/html/body/div[399]", "/html/body/div[371]"], "产品类别与大中华区披露，非完整总收入因果分解"),
5: ("产品毛利额增长，公司归因于成本有利变化和产品组合，关税成本部分抵消；产品毛利率受产品组合和关税影响下降，其他有利成本部分抵消。服务毛利率因服务组合上升，较高成本部分抵消。有效税率下降还涉及State Aid事项税费同比减少及未确认税收利益变化，估值备抵变化和海外收益有效税率上升部分抵消；这些不是归母净利润变化的完整原因。", ["/html/body/div[409]", "/html/body/div[410]", "/html/body/div[413]", "/html/body/div[414]", "/html/body/div[433]"], "产品/服务毛利与公司有效税率，非净利润完整归因"),
6: ("经营现金流从1182.54亿美元降至1114.82亿美元。现金流表列出应收账款、其他流动与非流动负债等调整，现金支付所得税净额从261.02亿美元升至433.69亿美元；这些是披露的调整和支付事实，尚不能单独确认现金流下降的因果或归因于State Aid。", ["/html/body/div[529]", "/html/body/div[530]/table/tr[19]", "/html/body/div[530]/table/tr[44]", "/html/body/div[530]/table"], "合并现金流表、现金税支付；原因尚待核实"),
7: ("披露的总资产从3649.80亿美元降至3592.41亿美元，总负债从3080.30亿美元降至2855.08亿美元；这些是资产负债表原文数字，不是新标准化指标。", ["/html/body/div[510]", "/html/body/div[511]", "/html/body/div[513]/table/tr[18]", "/html/body/div[513]/table/tr[33]"], "合并资产负债表，时点为两年财年末"),
8: ("收入在产品或服务控制权转移时确认；大多数产品在发运时、服务随提供而转移控制权。公司说明2025和2024财年均为52周，2023为53周，比较时须保留这一期间限定。", ["/html/body/ix:continuation[3]/ix:continuation/div[1]", "/html/body/div[350]"], "Note 1收入政策与财年口径"),
9: ("2024年的收入、归母净利润和经营现金流三个已对齐字段在2024与2025两份公告中的比较数一致。公司同时披露附注中某些上年金额重新分类；不能据此宣称全份披露不存在重列或重述。", ["/html/body/ix:continuation[1]/ix:nonnumeric[1]/div[2]"], "仅三字段跨公告核对；附注重分类另行披露"),
10:("已确认归母净利润上升、经营现金流下降和现金税支付增加，但不能仅凭方向与金额确定现金流下降由税费造成；仍需核查其他调整、附注和公司解释。", ["/html/body/div[529]", "/html/body/div[530]/table/tr[19]", "/html/body/div[530]/table/tr[44]", "/html/body/div[433]"], "现金流和税费披露；因果未确认")},
"MSFT": {
4: ("公司披露总收入增加366亿美元、15%，三个分部均增长：Intelligent Cloud由Azure驱动，Productivity and Business Processes由Microsoft 365商业云驱动，More Personal Computing由游戏及搜索和新闻广告驱动。Gaming增长部分被Xbox硬件下降抵消。", ["/html/body/div[114]/p[8]", "/html/body/div[120]/div[7]/div"], "合并收入变化及分部驱动；后者含抵消"),
5: ("公司披露收入成本增加137亿美元、19%，由Microsoft Cloud增长驱动；营业利润增加191亿美元、17%。Productivity and Business Processes毛利率略降，主要因扩充AI基础设施，部分由商业云效率提升抵消；这些不能直接等同归母净利润的完整原因。", ["/html/body/div[114]/p[9]", "/html/body/div[114]/p[12]", "/html/body/div[117]/div[6]/div"], "合并收入成本与营业利润，以及单一分部毛利率"),
6: ("公司以十亿美元为单位保留一位小数披露经营现金流增加176亿美元，主要因客户收款增加；供应商与员工付款和所得税支付增加部分抵消。投资与融资现金流另有变化，不能混同于经营现金流；公司披露的176亿美元与Q03由原值计算的增量在精度上不同。", ["/html/body/div[129]/p[9]"], "2025财年经营现金流及明确抵消因素"),
7: ("披露的总资产从5121.63亿美元升至6190.03亿美元，总负债从2436.86亿美元升至2755.24亿美元；净物业和设备从1355.91亿美元升至2049.66亿美元。附注披露其仍有应付账款和建设承诺，不能把净额变化直接当现金资本开支。这些是原文披露数字，不是新增标准化指标。", ["/html/body/div[156]/table/tr[2]", "/html/body/div[156]/table/tr[5]", "/html/body/div[156]/table/tr[20]", "/html/body/div[156]/table/tr[28]", "/html/body/div[156]/table/tr[51]", "/html/body/div[207]/div[3]/ix:nonnumeric/p[4]"], "合并资产负债表，时点为两年6月30日；物业设备附注限定"),
8: ("收入在承诺产品或服务控制权转移时确认，金额反映预期对价；合同中不同产品或服务可作为独立履约义务，收入扣除退货准备及代收税费。物业和设备附注另披露，相关应付账款为69亿及43亿美元，建设承诺321亿美元，净额变化不能直接视为现金资本开支。", ["/html/body/div[168]/div/ix:continuation/div/ix:continuation/p[2]", "/html/body/div[207]/div[3]/ix:nonnumeric/p[4]"], "收入确认政策与物业设备附注限定"),
9: ("公司2024年8月调整分部组成，并为2025财年管理口径重列上年分部信息；相关披露主要影响商誉、递延收入和分部附注，公司明确表示不影响合并资产负债表、利润表或现金流量表。三个已对齐字段在两份公告的2024比较值一致；不能把分部重列说成合并报表错报重述，也不能推广到全部字段。", ["/html/body/div[108]/p[12]", "/html/body/div[165]/div/ix:nonnumeric/div[3]/ix:nonnumeric/p[2]", "/html/body/div[165]/div/ix:nonnumeric/div[3]/ix:nonnumeric/p[3]"], "分部重列与三个合并字段跨公告核对"),
10:("公司披露扩充AI基础设施影响部分分部毛利率，但仅凭这些披露不能确认某项AI投资的独立回报或全部成本构成；需进一步核查相关附注与投入。", ["/html/body/div[117]/div[6]/div", "/html/body/div[120]/div[4]/div"], "分部毛利率披露；单项投资回报未确认")}}

FIELDS = {1: ("revenue", "营业收入"), 2: ("parent_net_profit", "归母净利润"), 3: ("operating_cash_flow", "经营活动现金流")}


def money(value):
    return str((Decimal(value) / Decimal(100000000)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def write_new(path, data):
    with path.open("xb") as file:
        file.write(data)


def main():
    import jsonschema
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    corpus = json.loads((ROOT / "docs/evaluation/financial-evidence-20261028/document-corpus.v1.json").read_text(encoding="utf-8"))
    questions = json.loads((ROOT / "docs/evaluation/financial-evidence-20261028/questions.source-acquired.2.json").read_text(encoding="utf-8"))["items"]
    docs = {c: sorted([x for x in corpus["items"] if x["ticker"] == c], key=lambda x: x["report_period"]) for c in SPECS}
    trees = {}
    for company in docs:
        for item in docs[company]:
            raw = (ROOT / item["raw_path"]).read_bytes()
            if hashlib.sha256(raw).hexdigest() != item["raw_sha256"]:
                raise ValueError("SOURCE_HASH_MISMATCH")
            trees[item["accession"]] = html.fromstring(raw, parser=html.HTMLParser(no_network=True))

    def evidence(item, selector, roles, periods):
        doc = trees[item["accession"]]
        found = _xpath(doc, selector)
        if len(found) != 1:
            raise ValueError("SOURCE_LOCATOR_NOT_UNIQUE: " + selector)
        element = found[0]
        table = element if str(element.tag).lower() == "table" else next((a for a in element.iterancestors() if str(a.tag).lower() == "table"), None)
        table_info = None
        if table is not None:
            header_nodes = table.xpath("./tr")[:5]
            header = [r.text_content() for r in header_nodes]
            unit_node = next((r for r in table.xpath("./tr")[:5] if "in millions" in r.text_content().lower()), None)
            if unit_node is None:
                container = table.getparent()
                for candidate in container.itersiblings(preceding=True):
                    value = candidate.text_content().strip()
                    if "in millions" in value.lower() and len(value) < 500:
                        unit_node = candidate
                        break
                    if len(value) > 3000:
                        break
            table_info = {"dom_xpath": doc.getroottree().getpath(table), "header_source_text_exact": header,
                          "header_rows": [{"dom_xpath": doc.getroottree().getpath(r), "source_text_exact": r.text_content()} for r in header_nodes],
                          "unit_locator": doc.getroottree().getpath(unit_node) if unit_node is not None else None,
                          "unit_source_text_exact": unit_node.text_content() if unit_node is not None else None,
                          "unit": "millions; currency must be confirmed from source context" if unit_node is not None else "unconfirmed",
                          "footnote_association": "not_fully_verified"}
        inline_context = None
        if str(element.tag).lower() == "ix:nonfraction":
            context_id, unit_id = element.get("contextref"), element.get("unitref")
            context_nodes = doc.xpath("//*[@id=$identifier]", identifier=context_id)
            unit_nodes = doc.xpath("//*[@id=$identifier]", identifier=unit_id)
            if len(context_nodes) != 1 or len(unit_nodes) != 1:
                raise ValueError("INLINE_CONTEXT_NOT_UNIQUE")
            starts = [n.text_content().strip() for n in context_nodes[0].iter() if str(n.tag).lower().endswith(":startdate")]
            ends = [n.text_content().strip() for n in context_nodes[0].iter() if str(n.tag).lower().endswith(":enddate")]
            inline_context = {"context_ref": context_id, "context_dom_xpath": doc.getroottree().getpath(context_nodes[0]),
                              "context_source_text_exact": context_nodes[0].text_content(), "unit_ref": unit_id,
                              "unit_dom_xpath": doc.getroottree().getpath(unit_nodes[0]), "unit_source_text_exact": unit_nodes[0].text_content(),
                              "period_start": starts[0] if len(starts) == 1 else None, "period_end": ends[0] if len(ends) == 1 else None,
                              "scale": element.get("scale"), "format": element.get("format")}
        locator = doc.getroottree().getpath(element)
        source = element.text_content()
        text_hash = hashlib.sha256(source.encode("utf-8")).hexdigest()
        identity = hashlib.sha256((item["accession"] + "|" + locator + "|" + text_hash).encode("utf-8")).hexdigest()
        return {"evidence_id": "ev-" + identity, "accession": item["accession"], "raw_sha256": item["raw_sha256"], "manifest_sha256": item["manifest_sha256"],
                "official_url": item["official_url"], "dom_xpath": locator, "source_text_sha256": text_hash,
                "source_text_exact": source, "periods": periods, "roles": roles, "table_context": table_info, "inline_context": inline_context}

    cards = []
    for company in SPECS:
        old, new = docs[company]
        aligned = json.loads((ROOT / ("artifacts/validation/financial-evidence-parser-20261028-r5/" + company.lower() + "-alignment-v3.json")).read_text(encoding="utf-8"))
        periods = [old["report_period"], new["report_period"]]
        for number in range(1, 11):
            question = next(q for q in questions if q["cik"] == new["cik"] and q["id"].endswith(f"-Q{number:02}"))
            ev = []
            if number <= 3:
                field, label = FIELDS[number]
                rows = [r for r in aligned["filings"][-1]["results"] if r["field"] == field and r.get("period_end") in periods and r["status"] == "aligned"]
                current = next(r for r in rows if r["period_end"] == periods[1]); previous = next(r for r in rows if r["period_end"] == periods[0])
                m = aligned["metrics"][field]; pct = (abs(Decimal(m["value_decimal"])) * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                direction = "上升" if Decimal(m["value_decimal"]) >= 0 else "下降"
                answer = f"{label}在{previous['period_start']}至{previous['period_end']}为{money(previous['value_decimal'])}亿美元，在{current['period_start']}至{current['period_end']}为{money(current['value_decimal'])}亿美元，{direction}{pct}%；数值为现有字段口径。"
                if number == 2: answer += " 此为parent_net_profit，不能替代缺失的ProfitLoss/net_profit。"
                if number == 3:
                    income = aligned["metrics"]["parent_net_profit"]["value_decimal"]
                    answer += " 归母净利润方向为" + ("上升。" if Decimal(income) > 0 else "下降。")
                for row in (previous, current):
                    ev.append(evidence(new, "//*[@id='" + row["inline_matches"][0]["id"] + "']", ["numeric_support"], [row["period_end"]]))
                oldrow = next(r for r in aligned["filings"][0]["results"] if r["field"] == field and r.get("period_end") == periods[0] and r["status"] == "aligned")
                ev.append(evidence(old, "//*[@id='" + oldrow["inline_matches"][0]["id"] + "']", ["prior_version_comparison"], [periods[0]]))
                if number == 3:
                    for row in aligned["filings"][-1]["results"]:
                        if row["field"] == "parent_net_profit" and row.get("period_end") in periods and row["status"] == "aligned":
                            ev.append(evidence(new, "//*[@id='" + row["inline_matches"][0]["id"] + "']", ["comparison_direction_support"], [row["period_end"]]))
                scope = "合并口径；实际财年起止见数值对齐记录；美元原币，报告表格以百万美元显示"
                limits = ["同比使用既有history_metrics.Engine；净利润与归母净利润不能混用", "该数值不独立证明经营原因"]
            else:
                answer, selectors, scope = SPECS[company][number]
                ev = []
                for selector in selectors:
                    item = evidence(new, selector, ["support"], periods)
                    lowered = item["source_text_exact"].lower()
                    if any(token in lowered for token in ("offset", "recast", "reclassif", "decreased", "commitment", "payable")) or selector == "/html/body/div[384]":
                        item["roles"].append("limitation_or_counter")
                    ev.append(item)
                if number == 9:
                    for field in ("revenue", "parent_net_profit", "operating_cash_flow"):
                        for fil, item in ((aligned["filings"][0], old), (aligned["filings"][1], new)):
                            row = next(r for r in fil["results"] if r["field"] == field and r.get("period_end") == periods[0] and r["status"] == "aligned")
                            ev.append(evidence(item, "//*[@id='" + row["inline_matches"][0]["id"] + "']", ["same_period_version_comparison"], [periods[0]]))
                limits = ["所选片段尚待人工复核；未读部分不代表不存在相关披露", "复杂表格结构及表外脚注关联尚未完全确认"]
            intervals = [{"start": r["period_start"], "end": r["period_end"]} for r in aligned["filings"][-1]["results"] if r["field"] == "revenue" and r.get("period_end") in periods and r["status"] == "aligned"]
            support_refs = [x["evidence_id"] for x in ev]
            limiting_refs = [x["evidence_id"] for x in ev if "limitation_or_counter" in x["roles"]]
            cards.append({"question_id": question["id"], "question_zh": question["question"], "cik": new["cik"], "ticker": company,
                          "periods": periods, "candidate_answer_zh": answer, "answer_type": "numeric_and_comparison" if number <= 3 else "disclosure_with_qualification" if number < 10 else "partly_unverified",
                          "fiscal_period_intervals": intervals, "support_refs": support_refs, "limiting_refs": limiting_refs,
                          "numeric_provenance": "program_decimal_existing_engine" if number <= 3 else "company_disclosed_rounded" if company == "MSFT" and number in (4, 5, 6) else "company_disclosure_as_reported",
                          "required_evidence_sets": [support_refs], "calculation": aligned["metrics"][FIELDS[number][0]] if number <= 3 else None,
                          "scope": scope, "limitations": limits, "prohibited_inferences": ["不得把相关数值或局部披露升级为未证实因果", "不得把未覆盖内容当成公司未披露"],
                          "evidence": ev, "annotation_origin": "agent_candidate", "human_review": "pending"})
    bundle = {"version": "candidate-annotations.experimental.1", "status": "agent_candidates_not_gold", "items": cards}
    expected_ids = [q["id"] for q in questions if q["cik"] in {docs[c][-1]["cik"] for c in docs}]
    errors = validate_candidates(bundle, corpus, ROOT, expected_ids)
    schema_path = ROOT / "contracts/schemas/evidence-candidate-annotations.experimental.schema.json"
    schema_raw = schema_path.read_bytes()
    schema_errors = list(jsonschema.Draft202012Validator(json.loads(schema_raw), format_checker=jsonschema.FormatChecker()).iter_errors(bundle))
    errors.extend("schema:" + e.message for e in schema_errors)
    if errors:
        raise ValueError("CANDIDATE_VALIDATION_FAILED: " + repr(errors))
    candidate_raw = (json.dumps(bundle, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    write_new(args.output / "candidates.json", candidate_raw)
    template = {"version": "candidate-human-review-template.1", "allowed_decisions": ["accept", "edit", "reject"],
                "candidate_bundle_sha256": hashlib.sha256(candidate_raw).hexdigest(),
                "corpus_sha256": hashlib.sha256((ROOT / "docs/evaluation/financial-evidence-20261028/document-corpus.v1.json").read_bytes()).hexdigest(),
                "schema_sha256": hashlib.sha256(schema_raw).hexdigest(),
                "instructions": "复核者逐题填决定、身份、时间和理由；edit需提供修订答案及证据变更。空值代表待复核。",
                "items": [{"question_id": c["question_id"], "decision": None, "reviewer": None, "reviewed_at": None, "edited_answer": None, "evidence_changes": None, "reason": None} for c in cards]}
    write_new(args.output / "review-template.json", (json.dumps(template, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    lines = ["# 来源先行候选审阅卡", "", "候选由程序和Agent整理，尚未人工复核，不可作为金标或正式报告。", ""]
    for card in cards:
        intervals = "；".join(x["start"] + " 至 " + x["end"] for x in card["fiscal_period_intervals"])
        lines += ["## " + card["question_id"] + " " + card["question_zh"], "", card["candidate_answer_zh"], "", "期间：" + intervals,
                  "", "数值来源：" + card["numeric_provenance"], "", "范围：" + card["scope"], "", "限制：" + "；".join(card["limitations"]), "", "不得推断：" + "；".join(card["prohibited_inferences"]), "", "来源：", ""]
        for ev in card["evidence"]:
            compact = re.sub(r"\s+", " ", ev["source_text_exact"]).strip()
            compact = html_escape.escape(compact, quote=False)
            compact = re.sub(r"([\\`*_\[\]#!])", r"\\\1", compact)
            lines.append("- [" + ev["accession"] + "](" + ev["official_url"] + ") `" + ev["dom_xpath"] + "`：" + compact + "（原文SHA-256：`" + ev["source_text_sha256"] + "`）")
            table = ev.get("table_context")
            if table:
                unit = re.sub(r"\s+", " ", table.get("unit_source_text_exact") or "未确认").strip()
                unit = html_escape.escape(unit, quote=False)
                lines.append("  表：`" + table["dom_xpath"] + "`；单位原文：" + unit + "；单位位置：`" + str(table.get("unit_locator") or "未确认") + "`；脚注关联待确认。")
            inline = ev.get("inline_context")
            if inline:
                lines.append("  XBRL期间：" + str(inline["period_start"]) + " 至 " + str(inline["period_end"]) + "；unitRef `" + str(inline["unit_ref"]) + "`，scale `" + str(inline["scale"]) + "`。")
        lines.append("")
    write_new(args.output / "review-cards.md", "\n".join(lines).encode("utf-8"))
    write_new(args.output / "validation.json", (json.dumps({"status": "pass", "candidate_count": len(cards), "gold_status": "not_eligible",
        "schema_sha256": hashlib.sha256(schema_raw).hexdigest(), "errors": errors}, indent=2) + "\n").encode("utf-8"))


if __name__ == "__main__": main()
