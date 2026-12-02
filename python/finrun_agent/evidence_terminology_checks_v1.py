"""Narrow source-label ambiguity checks; not a general semantic truth judge."""
import re

AMOUNT_SENTENCE = re.compile(r"\bgross margin\s+(?:increased|decreased)\b", re.I)
AMOUNT_TABLE = re.compile(r"\bgross margin\s*:", re.I)
PERCENT_LABEL = re.compile(r"\bgross margin percentage\b", re.I)


def margin_label_flags(claims, catalog):
    """Require review when ratio wording cites an unambiguous amount source.

    The check intentionally defers mixed source blocks and other terminology.
    A flag asks for explicit wording or a narrower citation; it does not prove
    that every statement in the claim is false.
    """
    flags = []
    for claim in claims:
        text = claim.get('text_zh', '')
        if '毛利率' not in text or '毛利额' in text:
            continue
        for ref in claim.get('evidence_refs', []):
            entry = catalog.get(ref)
            if not entry:
                continue  # The existing citation validator rejects unknown refs.
            block = entry['block']
            source = block['source_text']
            amount = bool(AMOUNT_SENTENCE.search(source)) or (
                bool(AMOUNT_TABLE.search(source)) and '$' in source)
            if amount and not PERCENT_LABEL.search(source):
                flags.append({'claim_id': claim['claim_id'],
                              'code': 'MARGIN_AMOUNT_LABEL_AMBIGUOUS'})
                break
    return flags
