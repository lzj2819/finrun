"""Conservative lxml-path to frozen parser-block mapping."""
import re


def canonical_xpath(path):
    parts = path.split("/")
    out = []
    for part in parts:
        if not part:
            out.append(part)
        elif re.fullmatch(r"[A-Za-z][A-Za-z0-9_.:-]*(?:\[\d+\])?", part):
            out.append(part if part.endswith("]") else part + "[1]")
        else:
            return None
    return "/".join(out)


def normalize_whitespace(value):
    return re.sub(r"\s+", "", value)


def locate_source_block(evidence, blocks, verified_evidence_ids):
    if evidence.get("evidence_id") not in verified_evidence_ids:
        return {"status": "unresolved_source_not_verified"}
    path = canonical_xpath(evidence["dom_xpath"])
    if path is None:
        return {"status": "unresolved_xpath"}
    sha = evidence["raw_sha256"]
    candidates = [(key, block) for key, block in blocks.items() if key[0] == sha and
                  (path == block["dom_locator"] or path.startswith(block["dom_locator"] + "/"))]
    if not candidates:
        return {"status": "unresolved_no_indexed_ancestor"}
    candidates.sort(key=lambda item: len(item[1]["dom_locator"]), reverse=True)
    key, block = candidates[0]
    text = normalize_whitespace(evidence["source_text_exact"])
    if not text or text not in normalize_whitespace(block["source_text"]):
        return {"status": "unresolved_text_mismatch", "ancestor": block["dom_locator"]}
    return {"status": "mapped_dom_and_text", "document_sha256": key[0], "block_id": key[1]}
