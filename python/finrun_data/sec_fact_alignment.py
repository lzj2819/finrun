"""Experimental row-to-inline-XBRL alignment; no new financial definitions."""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
import hashlib
import json
import re

from finrun_data.history_provider import US_TAGS

VERSION = "sec-fact-alignment.experimental.2"
FIELDS = ("revenue", "parent_net_profit", "operating_cash_flow", "net_profit")
NUMBER = re.compile(r"^[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?$")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def local(element):
    return str(element.tag).lower().split(":")[-1]


def selected_rows(companyfacts, manifest, field):
    rows = []
    for tag in US_TAGS[field]:
        obj = companyfacts.get("facts", {}).get("us-gaap", {}).get(tag, {})
        for row in obj.get("units", {}).get("USD", []):
            try:
                start, end, filed = date.fromisoformat(row["start"]), date.fromisoformat(row["end"]), date.fromisoformat(row["filed"])
                duration = (end - start).days + 1
                eligible = (row.get("accn") == manifest["accession"] and row.get("form") == "10-K" and
                            filed <= date.fromisoformat(manifest["filed_at"]) and end <= date.fromisoformat(manifest["report_period"]) and
                            330 <= duration <= 380 and row.get("fp") == "FY" and isinstance(row.get("val"), int) and not isinstance(row.get("val"), bool))
            except (KeyError, ValueError, TypeError):
                continue
            if eligible:
                rows.append((tag, row))
        if rows:
            break
    return rows


def align_filing(manifest, raw_html, facts_raw, expected_facts_sha256):
    from lxml import html
    if sha(raw_html) != manifest.get("raw_sha256") or sha(facts_raw) != expected_facts_sha256:
        raise ValueError("SOURCE_HASH_MISMATCH")
    facts = json.loads(facts_raw)
    if manifest.get("form") != "10-K":
        raise ValueError("UNSUPPORTED_FORM")
    if str(facts.get("cik", "")).lstrip("0") != str(manifest.get("cik", "")).lstrip("0"):
        raise ValueError("CIK_MISMATCH")
    doc = html.fromstring(raw_html, parser=html.HTMLParser(no_network=True, recover=True))
    contexts, units, inline = {}, {}, []
    for element in doc.iter():
        kind = local(element)
        if kind == "context" and element.get("id"):
            identifier = ["".join(e.itertext()).strip() for e in element.iter() if local(e) == "identifier" and e.get("scheme") == "http://www.sec.gov/CIK"]
            starts = ["".join(e.itertext()).strip() for e in element.iter() if local(e) == "startdate"]
            ends = ["".join(e.itertext()).strip() for e in element.iter() if local(e) == "enddate"]
            dimensioned = any(local(e) in ("segment", "scenario", "explicitmember", "typedmember") for e in element.iter())
            if element.get("id") in contexts:
                raise ValueError("DUPLICATE_CONTEXT_ID")
            contexts[element.get("id")] = {"cik": identifier[0] if len(identifier) == 1 else None,
                                           "start": starts[0] if len(starts) == 1 else None,
                                           "end": ends[0] if len(ends) == 1 else None, "dimensioned": dimensioned}
        elif kind == "unit" and element.get("id"):
            if element.get("id") in units:
                raise ValueError("DUPLICATE_UNIT_ID")
            measures = ["".join(e.itertext()).strip() for e in element.iter() if local(e) == "measure"]
            units[element.get("id")] = measures
        elif kind == "nonfraction":
            inline.append(element)
    results = []
    for field in FIELDS:
        rows = selected_rows(facts, manifest, field)
        ends = sorted({row["end"] for _, row in rows}, reverse=True)[:2]
        if not ends:
            results.append({"field": field, "status": "unknown", "reason": "no_eligible_companyfacts_row"})
            continue
        for end in ends:
            candidates = [(tag, row) for tag, row in rows if row["end"] == end]
            values = {(row["start"], row["end"], row["val"]) for _, row in candidates}
            if len(values) != 1:
                results.append({"field": field, "period_end": end, "status": "unknown", "reason": "ambiguous_companyfacts_rows"})
                continue
            tag, row = candidates[0]
            matches, conflicts, unsupported = [], [], []
            for element in inline:
                if element.get("name", "").lower() != ("us-gaap:" + tag).lower():
                    continue
                context = contexts.get(element.get("contextref"), {})
                if (context.get("dimensioned") or str(context.get("cik", "")).lstrip("0") != manifest["cik"].lstrip("0") or
                        context.get("start") != row["start"] or context.get("end") != row["end"] or
                        units.get(element.get("unitref")) != ["iso4217:USD"] or
                        any(str(a.tag).lower() == "ix:hidden" for a in element.iterancestors())):
                    continue
                fmt, sign = element.get("format", ""), element.get("sign")
                if fmt.lower() != "ixt:num-dot-decimal" or sign not in (None, "-"):
                    unsupported.append({"id": element.get("id"), "xpath": element.getroottree().getpath(element), "reason": "unsupported_format_or_sign"})
                    continue
                text = "".join(element.itertext()).strip()
                scale = element.get("scale", "0")
                if not NUMBER.fullmatch(text) or (sign and text.startswith(("+", "-"))) or not re.fullmatch(r"-?\d{1,2}", scale) or abs(int(scale)) > 12:
                    unsupported.append({"id": element.get("id"), "xpath": element.getroottree().getpath(element), "reason": "unsupported_numeric_representation"})
                    continue
                try:
                    value = Decimal(text.replace(",", "")) * (Decimal(10) ** int(scale)) * (-1 if sign == "-" else 1)
                except InvalidOperation:
                    unsupported.append({"id": element.get("id"), "xpath": element.getroottree().getpath(element), "reason": "unsupported_numeric_representation"})
                    continue
                if value != Decimal(row["val"]):
                    conflicts.append({"id": element.get("id"), "xpath": element.getroottree().getpath(element), "value_decimal": str(value)})
                    continue
                matches.append({"id": element.get("id"), "xpath": element.getroottree().getpath(element),
                                "context_ref": element.get("contextref"), "unit_ref": element.get("unitref"),
                                "display_text": text, "scale": int(scale), "sign": sign, "format": fmt})
            base = {"field": field, "tag": tag, "period_start": row["start"], "period_end": row["end"],
                    "value_decimal": str(row["val"]), "unit": "USD", "filing_accession": manifest["accession"],
                    "document_sha256": manifest["raw_sha256"], "companyfacts_sha256": expected_facts_sha256,
                    "source_row": row, "source_row_sha256": sha(json.dumps(row, sort_keys=True, separators=(",", ":")).encode()),
                    "inline_matches": matches, "inline_conflicts": conflicts, "unsupported_inline_candidates": unsupported}
            if not matches or conflicts or unsupported:
                base.update(status="unaligned", reason="inline_value_conflict" if conflicts else "unsupported_inline_candidate" if unsupported else "no_exact_inline_match")
            else:
                base.update(status="aligned", reason=None)
            results.append(base)
    return {"version": VERSION, "manifest_accession": manifest["accession"], "other_fields_status": "unknown", "results": results}
