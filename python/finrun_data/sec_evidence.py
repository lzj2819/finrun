"""Offline, non-executing SEC HTML evidence extraction (experimental v1).

Locators address the parsed DOM, offsets address the decoded source string.
Raw bytes and their manifest remain authoritative; no numerical facts are
created by this module and every structured-data alignment is unverified.
"""
from __future__ import annotations

import hashlib
import html
from html.parser import HTMLParser
import re

PARSER_VERSION = "sec-html-evidence.experimental.4"
VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())
IGNORED = frozenset(("script", "style", "noscript", "ix:hidden"))
BLOCK_TAGS = frozenset(("p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "table"))
SPACE = re.compile(r"\s+")
YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
UNIT = re.compile(r"\b(?:in\s+)?(?:thousands|millions|billions|dollars|shares|percentages)\b", re.I)


class Node:
    def __init__(self, tag, parent, path, start):
        self.tag, self.parent, self.path, self.start = tag, parent, path, start
        self.end = None
        self.children = []
        self.counts = {}
        self.attrs = {}


class Tree(HTMLParser):
    def __init__(self, source):
        super().__init__(convert_charrefs=False)
        self.source = source
        self.line_offsets = [0]
        for m in re.finditer("\n", source):
            self.line_offsets.append(m.end())
        self.root = Node("document", None, "", 0)
        self.root.end = len(source)
        self.stack = [self.root]
        self.nodes = []

    def source_offset(self):
        line, column = self.getpos()
        return self.line_offsets[line - 1] + column

    def handle_starttag(self, tag, attrs):
        parent = self.stack[-1]
        parent.counts[tag] = parent.counts.get(tag, 0) + 1
        path = parent.path + "/" + tag + "[" + str(parent.counts[tag]) + "]"
        node = Node(tag, parent, path, self.source_offset())
        node.attrs = dict(attrs)
        parent.children.append(node)
        self.nodes.append(node)
        if tag in VOID:
            node.end = node.start + len(self.get_starttag_text())
        else:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID and self.stack[-1].tag == tag:
            self.stack[-1].end = self.source_offset() + len(self.get_starttag_text())
            self.stack.pop()

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                end = self.source.find(">", self.source_offset())
                end = len(self.source) if end < 0 else end + 1
                # Implied closure of intervening malformed nodes remains partial.
                self.stack[i].end = end
                del self.stack[i:]
                return

    def handle_data(self, data):
        self.stack[-1].children.append(data)

    def handle_entityref(self, name):
        self.handle_data(html.unescape("&" + name + ";"))

    def handle_charref(self, name):
        self.handle_data(html.unescape("&#" + name + ";"))


def text_content(node):
    if node.tag in IGNORED:
        return ""
    pieces = []
    def visit(item):
        if isinstance(item, str):
            pieces.append(item)
        elif item.tag not in IGNORED:
            if item.tag in ("br", "td", "th", "tr", "p", "div"):
                pieces.append(" ")
            for child in item.children:
                visit(child)
            if item.tag in ("td", "th", "tr", "p", "div"):
                pieces.append(" ")
    visit(node)
    return SPACE.sub(" ", "".join(pieces)).strip()


def ancestors(node):
    current = node.parent
    while current and current.tag != "document":
        yield current
        current = current.parent


def descendants(node):
    pending = list(reversed([c for c in node.children if isinstance(c, Node)]))
    while pending:
        current = pending.pop()
        yield current
        pending.extend(reversed([c for c in current.children if isinstance(c, Node)]))


def decode_html(raw):
    # SEC HTML declares its encoding near the start; do not silently replace
    # undecodable source bytes, as offsets would cease to be reproducible.
    prefix = raw[:8192].decode("ascii", errors="ignore")
    found = re.search(r"charset\s*=\s*[\"']?\s*([A-Za-z0-9._-]+)", prefix, re.I)
    encoding = found.group(1) if found else "utf-8"
    try:
        return raw.decode(encoding, errors="strict"), encoding
    except (UnicodeError, LookupError) as exc:
        raise ValueError("HTML_ENCODING_UNSUPPORTED") from exc


def resolve_locator(raw, expected_sha256, locator):
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("DOCUMENT_HASH_MISMATCH")
    source, _ = decode_html(raw)
    tree = Tree(source)
    tree.feed(source)
    tree.close()
    matches = [node for node in tree.nodes if node.path == locator]
    if len(matches) != 1:
        raise ValueError("LOCATOR_NOT_FOUND")
    node = matches[0]
    return {"dom_locator": locator, "source_start": node.start, "source_end": node.end,
            "source_text": text_content(node), "raw_html": source[node.start:node.end] if node.end is not None else None}


def parse_html(raw, expected_sha256):
    actual = hashlib.sha256(raw).hexdigest()
    if actual != expected_sha256:
        raise ValueError("DOCUMENT_HASH_MISMATCH")
    source, encoding = decode_html(raw)
    tree = Tree(source)
    tree.feed(source)
    tree.close()
    sections, blocks = [], []
    heading_stack = []
    for node in tree.nodes:
        if node.tag not in BLOCK_TAGS or any(a.tag in IGNORED or a.tag == "table" for a in ancestors(node)):
            continue
        if node.tag == "div" and any(c.tag in BLOCK_TAGS for c in node.children if isinstance(c, Node)):
            continue
        content = text_content(node)
        if not content:
            continue
        item_heading = node.tag in ("p", "div") and len(content) <= 200 and bool(re.match(r"^item\s+\d{1,2}[a-z]?\b", content, re.I))
        if (node.tag.startswith("h") and len(node.tag) == 2 and node.tag[1].isdigit()) or item_heading:
            level = int(node.tag[1]) if not item_heading else 2
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            heading_stack.append((level, content, node.path))
            sections.append({"heading": content, "level": level, "locator": node.path})
        kind = "heading" if re.fullmatch(r"h[1-6]", node.tag) or item_heading else "table" if node.tag == "table" else "paragraph"
        if kind == "paragraph" and ("footnote" in (node.attrs.get("class") or "").lower() or "footnote" in (node.attrs.get("id") or "").lower()):
            kind = "footnote"
        entry = {"block_id": node.path, "document_sha256": actual, "section_path": [x[1] for x in heading_stack],
                 "type": kind, "source_text": content, "dom_locator": node.path,
                 "source_start": node.start, "source_end": node.end,
                 "parent_locator": node.parent.path or None, "neighbor_ids": [],
                 "chunk_sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
                 "parse_status": "complete" if node.end is not None else "partial", "table_context": None}
        if kind == "table":
            cells = list(descendants(node))
            headers = [text_content(n) for n in cells if n.tag == "th" and text_content(n)]
            rows = [n for n in cells if n.tag == "tr"]
            header_candidates = [[text_content(c) for c in row.children if isinstance(c, Node) and c.tag in ("td", "th")]
                                 for row in rows[:2]]
            notes = [text_content(n) for n in cells if n.tag in ("sup", "tfoot") and text_content(n)]
            complex_layout = any(n.tag == "table" or (n.tag in ("td", "th") and any(n.attrs.get(k) not in (None, "", "1") for k in ("rowspan", "colspan"))) for n in cells)
            entry["table_context"] = {"headers": headers, "header_candidates": header_candidates,
                                      "units": sorted(set(m.group(0) for m in UNIT.finditer(content))),
                                      "years": sorted(set(YEAR.findall(content))), "notes": notes,
                                      "footnote_association": "unverified", "external_footnote_candidates": [],
                                      "raw_html": source[node.start:node.end] if node.end is not None else None}
            if complex_layout or node.end is None or not headers:
                entry["parse_status"] = "partial"
        blocks.append(entry)
    for i, block in enumerate(blocks):
        block["neighbor_ids"] = [blocks[j]["block_id"] for j in (i - 1, i + 1) if 0 <= j < len(blocks)]
        if block["type"] == "table":
            candidates = blocks[i + 1:i + 4]
            block["table_context"]["external_footnote_candidates"] = [b["block_id"] for b in candidates if
                b["type"] in ("paragraph", "footnote") and re.match(r"^\(?\d{1,3}\)[.\s]", b["source_text"])]
    return {"parser_version": PARSER_VERSION, "document_sha256": actual, "encoding": encoding,
            "alignment": "unaligned", "sections": sections, "blocks": blocks}
