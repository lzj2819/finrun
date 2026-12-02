"""Historical diagnostic v2 whitespace mapping, kept for reproducibility."""
import re
from finrun_data.candidate_locator import canonical_xpath


def locate_source_block(evidence, blocks):
    path = canonical_xpath(evidence["dom_xpath"])
    if path is None:
        return {"status": "unresolved_xpath"}
    candidates = [(key, block) for key, block in blocks.items() if key[0] == evidence["raw_sha256"] and
                  (path == block["dom_locator"] or path.startswith(block["dom_locator"] + "/"))]
    if not candidates:
        return {"status": "unresolved_no_indexed_ancestor"}
    candidates.sort(key=lambda item: len(item[1]["dom_locator"]), reverse=True)
    key, block = candidates[0]
    norm = lambda value: re.sub(r"\s+", " ", value).strip()
    text = norm(evidence["source_text_exact"])
    if not text or text not in norm(block["source_text"]):
        return {"status": "unresolved_text_mismatch", "ancestor": block["dom_locator"]}
    return {"status": "mapped_dom_and_text", "document_sha256": key[0], "block_id": key[1]}
