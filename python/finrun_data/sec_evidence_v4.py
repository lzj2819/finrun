"""Conservative source-preserving SEC HTML structure; no financial extraction.

Coordinates belong to decoded source characters, not PDF/browser pages. Explicit
links and table cells are facts; inferred headers/units remain candidates.
"""
from __future__ import annotations

import re
from .sec_evidence import parse_html, Tree, Node, text_content, decode_html, ancestors, descendants, UNIT, YEAR

PARSER_VERSION = "sec-html-evidence.4.structural"


def table_structure(node, all_ids):
    def table_owner(item):
        return next((parent for parent in ancestors(item) if parent.tag == "table"), None)
    rows = [item for item in descendants(node) if item.tag == "tr" and table_owner(item) is node]
    cells, grid, occupied, errors = [], [], {}, []
    for row_no, row in enumerate(rows):
        col = 0
        for cell in [item for item in row.children if isinstance(item, Node) and item.tag in {"td", "th"}]:
            while (row_no, col) in occupied: col += 1
            try:
                rowspan, colspan = int(cell.attrs.get("rowspan") or 1), int(cell.attrs.get("colspan") or 1)
                if not 1 <= rowspan <= 128 or not 1 <= colspan <= 128 or len(cells) >= 10000 or col + colspan > 512:
                    raise ValueError()
            except ValueError:
                errors.append({"locator": cell.path, "reason": "unsupported_or_oversized_span"})
                cells.append({"locator": cell.path, "text": text_content(cell), "row": row_no, "column": None,
                              "rowspan": cell.attrs.get("rowspan"), "colspan": cell.attrs.get("colspan"), "status": "unknown"})
                continue
            refs = []
            for identifier in (cell.attrs.get("headers") or "").split():
                matches = all_ids.get(identifier, [])
                refs.append({"id": identifier, "locator": matches[0].path if len(matches) == 1 else None,
                             "status": "explicit_link" if len(matches) == 1 else "ambiguous_or_missing"})
            cells.append({"locator": cell.path, "text": text_content(cell), "row": row_no, "column": col,
                          "rowspan": rowspan, "colspan": colspan, "tag": cell.tag,
                          "is_explicit_header": cell.tag == "th" or cell.attrs.get("scope") in {"col", "row", "colgroup", "rowgroup"},
                          "header_refs": refs, "status": "mapped"})
            for r in range(row_no, row_no+rowspan):
                for c in range(col, col+colspan):
                    if (r, c) in occupied:
                        errors.append({"locator": cell.path, "reason": "overlapping_spans"})
                    else: occupied[(r, c)] = cell.path
            col += colspan
    width = max((column+1 for _, column in occupied), default=0)
    height = max((row+1 for row, _ in occupied), default=len(rows))
    if width * height > 100000:
        errors.append({"locator": node.path, "reason": "grid_capacity_exceeded"})
    else:
        grid = [[occupied.get((r, c)) for c in range(width)] for r in range(height)]
    return {"cells": cells, "grid": grid, "row_count": len(rows), "column_count": width, "errors": errors,
            "status": "mapped_geometry" if not errors else "partial_geometry",
            "header_status": "explicit_headers_present" if any(cell.get("is_explicit_header") for cell in cells) else "unknown",
            "numeric_interpretation": "not_performed"}


def parse_document(raw, expected_sha256):
    document = parse_html(raw, expected_sha256)
    source, encoding = decode_html(raw)
    tree = Tree(source); tree.feed(source); tree.close()
    nodes = {node.path: node for node in tree.nodes}
    ids = {}
    for node in tree.nodes:
        if node.attrs.get("id"): ids.setdefault(node.attrs["id"], []).append(node)
    blocks = document["blocks"]
    by_id = {block["block_id"]: block for block in blocks}
    containers = {}
    for block in blocks:
        node = nodes[block["block_id"]]
        parents = list(ancestors(node))
        block["parent_block_id"] = next((parent.path for parent in parents if parent.path in by_id), None)
        block["child_block_ids"] = []
        for parent in parents:
            containers[parent.path] = {"locator": parent.path, "tag": parent.tag,
                "parent_locator": parent.parent.path if parent.parent else None, "source_start": parent.start, "source_end": parent.end}
        links = []
        for descendant in [node, *descendants(node)]:
            target = descendant.attrs.get("href") or descendant.attrs.get("continuedat")
            if not target or (descendant.attrs.get("href") and not target.startswith("#")): continue
            identifier = target[1:] if target.startswith("#") else target
            matches = ids.get(identifier, [])
            target_text = text_content(matches[0]) if len(matches) == 1 else None
            links.append({"from_locator": descendant.path, "target_id": identifier,
                          "target_locator": matches[0].path if len(matches) == 1 else None,
                          "target_text": target_text if target_text is not None and len(target_text) <= 16000 else None,
                          "target_text_status": "complete" if target_text is not None and len(target_text) <= 16000 else "requires_separate_read",
                          "target_source_start": matches[0].start if len(matches) == 1 else None,
                          "target_source_end": matches[0].end if len(matches) == 1 else None,
                          "relation": "continuation" if descendant.attrs.get("continuedat") else "explicit_anchor",
                          "status": "resolved" if len(matches) == 1 else "ambiguous_or_missing"})
        block["source_links"] = links
        if block["type"] == "table":
            block["table_structure"] = table_structure(node, ids)
            block["unit_context"] = [{"locator": node.path, "text": match.group(0), "association": "in_table_text"}
                                      for match in UNIT.finditer(block["source_text"])]
            position = blocks.index(block)
            for previous in blocks[max(0, position-2):position]:
                if UNIT.search(previous["source_text"]):
                    block["unit_context"].append({"locator": previous["block_id"], "text": previous["source_text"], "association": "adjacent_candidate"})
            block["period_context"] = {"year_mentions": sorted(set(YEAR.findall(block["source_text"]))),
                "status": "source_mentions_only_not_actual_financial_periods"}
            block["footnote_context"] = {"links": links, "status": "explicit_links_only_other_associations_unknown"}
            # Geometry does not establish financial header/unit/footnote meaning.
            block["parse_status"] = "partial" if block["table_structure"]["errors"] else block["parse_status"]
    for block in blocks:
        parent = block["parent_block_id"]
        if parent: by_id[parent]["child_block_ids"].append(block["block_id"])
    sections = []
    headings = {row["locator"]: row for row in document["sections"]}
    original_headings = set(headings)
    for block in blocks:
        if re.match(r"^(?:note\s+\d{1,2}\b|\d{1,2}\.\s+[A-Z])", block["source_text"], re.I) and len(block["source_text"]) <= 180:
            headings.setdefault(block["block_id"], {"heading": block["source_text"], "level": 3, "locator": block["block_id"]})
    stack = []
    for block in blocks:
        if block["block_id"] in headings:
            heading = {**headings[block["block_id"]], "source_start": block["source_start"], "parent_section": None}
            heading["identification"] = "detected_source_heading" if block["block_id"] in original_headings else "candidate_note_heading"
            while stack and stack[-1]["level"] >= heading["level"]: stack.pop()
            heading["parent_section"] = stack[-1]["locator"] if stack else None
            sections.append(heading); stack.append(heading)
        block["section_path"] = [item["heading"] for item in stack]
        block["section_locators"] = [item["locator"] for item in stack]
    for i, section in enumerate(sections):
        next_section = next((item for item in sections[i+1:] if item["level"] <= section["level"]), None)
        section["source_end"] = next_section["source_start"] if next_section else len(source)
        section["scope"] = "physical_source_order; continuation links recorded separately"
    document.update(parser_version=PARSER_VERSION, sections=sections, containers=list(containers.values()),
                    source_offset_unit="decoded_unicode_characters", source_characters=len(source), encoding=encoding,
                    structural_limits={"span": 128, "grid_cells": 100000, "financial_semantics": "unknown_unless_separately_aligned"})
    return document
