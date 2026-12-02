"""Validate source-first candidate annotations without granting gold status."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path


def _xpath(document, locator):
    # lxml HTML preserves ix: names literally rather than namespace-expanding.
    parts = []
    for part in locator.split("/"):
        match = re.fullmatch(r"([a-zA-Z][\w.-]*:[\w.-]+)(\[\d+\])?", part)
        parts.append("*[name()='%s']%s" % (match.group(1), match.group(2) or "") if match else part)
    return document.xpath("/".join(parts))


def validate_candidates(bundle, corpus, root, expected_ids=None):
    from lxml import html
    entries = {item["accession"]: item for item in corpus["items"]}
    trees = {}
    errors = []
    ids = set()
    for card in bundle.get("items", []):
        cid = card.get("question_id")
        if cid in ids or card.get("annotation_origin") != "agent_candidate" or card.get("human_review") != "pending":
            errors.append(f"{cid}: origin_or_duplicate")
        ids.add(cid)
        if not card.get("candidate_answer_zh") or not card.get("scope") or not card.get("limitations") or not card.get("prohibited_inferences"):
            errors.append(f"{cid}: incomplete_card")
        if not card.get("evidence"):
            errors.append(f"{cid}: no_evidence")
        ev_ids = [ev.get("evidence_id") for ev in card.get("evidence", [])]
        if len(ev_ids) != len(set(ev_ids)) or set(card.get("support_refs", [])) != set(ev_ids) or not set(card.get("limiting_refs", [])).issubset(set(ev_ids)):
            errors.append(f"{cid}: invalid_evidence_refs")
        sets = card.get("required_evidence_sets", [])
        if not sets or any(set(group) != set(card.get("support_refs", [])) for group in sets):
            errors.append(f"{cid}: incomplete_required_set")
        expected_periods = sorted(item["report_period"] for item in corpus["items"] if item["cik"] == card.get("cik"))
        if sorted(card.get("periods", [])) != expected_periods:
            errors.append(f"{cid}: wrong_target_periods")
        for ev in card.get("evidence", []):
            item = entries.get(ev.get("accession"))
            if not item or item["cik"] != card.get("cik") or item["raw_sha256"] != ev.get("raw_sha256") or item["manifest_sha256"] != ev.get("manifest_sha256") or item["official_url"] != ev.get("official_url"):
                errors.append(f"{cid}: wrong_document")
                continue
            if any(p not in card.get("periods", []) or p > item["report_period"] for p in ev.get("periods", [])):
                errors.append(f"{cid}: period_mismatch")
            accession = item["accession"]
            if accession not in trees:
                raw = (Path(root) / Path(item["raw_path"])).read_bytes()
                manifest = (Path(root) / Path(item["manifest_path"])).read_bytes()
                if hashlib.sha256(raw).hexdigest() != item["raw_sha256"]:
                    errors.append(f"{cid}: raw_hash")
                    continue
                if hashlib.sha256(manifest).hexdigest() != item["manifest_sha256"]:
                    errors.append(f"{cid}: manifest_hash")
                    continue
                trees[accession] = html.fromstring(raw, parser=html.HTMLParser(no_network=True))
            try:
                nodes = _xpath(trees[accession], ev["dom_xpath"])
            except (ValueError, SyntaxError):
                nodes = []
            if len(nodes) != 1 or nodes[0].text_content() != ev.get("source_text_exact"):
                errors.append(f"{cid}: quote_or_locator_mismatch")
                continue
            source_hash = hashlib.sha256(ev["source_text_exact"].encode("utf-8")).hexdigest()
            identity = hashlib.sha256((accession + "|" + ev["dom_xpath"] + "|" + source_hash).encode("utf-8")).hexdigest()
            if ev.get("source_text_sha256") != source_hash or ev.get("evidence_id") != "ev-" + identity:
                errors.append(f"{cid}: evidence_hash_mismatch")
            context = ev.get("table_context")
            if context:
                tables = _xpath(trees[accession], context["dom_xpath"])
                if len(tables) != 1 or [r.text_content() for r in tables[0].xpath("./tr")[:5]] != context.get("header_source_text_exact"):
                    errors.append(f"{cid}: table_header_mismatch")
                if context.get("unit_locator"):
                    units = _xpath(trees[accession], context["unit_locator"])
                    if len(units) != 1 or units[0].text_content() != context.get("unit_source_text_exact"):
                        errors.append(f"{cid}: table_unit_mismatch")
                for header in context.get("header_rows", []):
                    header_nodes = _xpath(trees[accession], header["dom_xpath"])
                    if len(header_nodes) != 1 or header_nodes[0].text_content() != header.get("source_text_exact"):
                        errors.append(f"{cid}: table_header_locator_mismatch")
            inline = ev.get("inline_context")
            if inline:
                if (inline.get("period_end") not in ev.get("periods", []) or nodes[0].get("scale") != inline.get("scale") or
                        nodes[0].get("format") != inline.get("format") or nodes[0].get("contextref") != inline.get("context_ref") or
                        nodes[0].get("unitref") != inline.get("unit_ref")):
                    errors.append(f"{cid}: inline_period_or_scale_mismatch")
                for key in ("context", "unit"):
                    node = _xpath(trees[accession], inline[key + "_dom_xpath"])
                    if len(node) != 1 or node[0].text_content() != inline[key + "_source_text_exact"]:
                        errors.append(f"{cid}: inline_context_mismatch")
                    elif key == "context":
                        starts = [n.text_content().strip() for n in node[0].iter() if str(n.tag).lower().endswith(":startdate")]
                        ends = [n.text_content().strip() for n in node[0].iter() if str(n.tag).lower().endswith(":enddate")]
                        if starts != [inline.get("period_start")] or ends != [inline.get("period_end")]:
                            errors.append(f"{cid}: inline_period_mismatch")
    if len(ids) != len(bundle.get("items", [])):
        errors.append("duplicate_ids")
    if expected_ids is not None and ids != set(expected_ids):
        errors.append("question_set_mismatch")
    return errors


def assert_gold_eligible(items):
    if any(x.get("annotation_origin") == "agent_candidate" or x.get("human_review") != "approved" for x in items):
        raise ValueError("HUMAN_GOLD_REQUIRED")


def validate_review_form(form, candidate_raw, corpus_raw, schema_raw):
    """Check form structure and frozen binding; never authenticate or approve it."""
    errors = []
    for field, raw in (("candidate_bundle_sha256", candidate_raw), ("corpus_sha256", corpus_raw), ("schema_sha256", schema_raw)):
        if form.get(field) != hashlib.sha256(raw).hexdigest():
            errors.append("binding_mismatch:" + field)
    expected = {x["question_id"] for x in json.loads(candidate_raw)["items"]}
    entries = form.get("items")
    if not isinstance(entries, list):
        return errors + ["invalid_items"]
    found = [e.get("question_id") for e in entries if isinstance(e, dict)]
    if len(found) != len(entries) or len(found) != len(set(found)) or set(found) != expected:
        errors.append("question_set_mismatch")
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        identifier = str(entry.get("question_id"))
        decision = entry.get("decision")
        if decision not in ("accept", "edit", "reject"):
            errors.append(identifier + ":decision_pending_or_invalid")
        if not isinstance(entry.get("reviewer"), str) or not entry["reviewer"].strip():
            errors.append(identifier + ":reviewer_required")
        try:
            timestamp = datetime.fromisoformat(entry.get("reviewed_at", "").replace("Z", "+00:00"))
            if timestamp.tzinfo is None:
                raise ValueError
        except (AttributeError, TypeError, ValueError):
            errors.append(identifier + ":timezone_timestamp_required")
        if decision == "edit" and (not isinstance(entry.get("edited_answer"), str) or not entry["edited_answer"].strip() or
                                    not isinstance(entry.get("evidence_changes"), str) or not entry["evidence_changes"].strip()):
            errors.append(identifier + ":edit_details_required")
        if decision == "reject" and (not isinstance(entry.get("reason"), str) or not entry["reason"].strip()):
            errors.append(identifier + ":reject_reason_required")
    return errors
