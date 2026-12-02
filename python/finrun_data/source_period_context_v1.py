"""Offline conservative source-period context candidates, without changing source indexes."""
import hashlib
import json
import re

VERSION = 'source-period-context.1'
COMPARISON = re.compile(r'(?:fiscal\s+year\s+)?(20\d{2})\s+compared\s+(?:with|to)\s+(?:fiscal\s+year\s+)?(20\d{2})', re.I)
FISCAL = re.compile(r'\bfiscal\s+year\s+(20\d{2})\b', re.I)
FUTURE = re.compile(r'\b(?:we expect|we anticipate|we believe|next\s+\d+\s+months|foreseeable future|will continue)\b', re.I)


def _witness(block):
    text = block['source_text']
    return {'evidence_id': block['document_sha256'] + ':' + block['block_id'],
            'dom_locator': block['dom_locator'], 'source_text': text,
            'source_text_sha256': hashlib.sha256(text.encode('utf-8')).hexdigest(),
            'chunk_sha256': block['chunk_sha256']}


def resolve(index_bytes, index_hashes, documents, target_id):
    index_hash = hashlib.sha256(index_bytes).hexdigest()
    if index_hash not in index_hashes:
        raise ValueError('UNTRUSTED_INDEX')
    blocks = json.loads(index_bytes)['blocks']
    matches = [b for b in blocks if b['document_sha256'] + ':' + b['block_id'] == target_id]
    if len(matches) != 1:
        raise ValueError('UNKNOWN_TARGET')
    target = matches[0]
    if target['document_sha256'] not in {d['raw_sha256'] for d in documents}:
        raise ValueError('UNTRUSTED_DOCUMENT')
    mapping = {}
    for doc in documents:
        year, period = str(doc['fiscal_year']), doc['report_period']
        if year in mapping and mapping[year] != period:
            raise ValueError('AMBIGUOUS_FISCAL_YEAR')
        mapping[year] = period
    out = {'version': VERSION, 'index_sha256': index_hash, 'target': _witness(target),
           'kind': 'unknown', 'period_candidates': [], 'context': []}
    text = target['source_text']
    if FUTURE.search(text):
        out['kind'] = 'disclosure-only'
        return out
    compare = COMPARISON.search(text)
    if compare:
        years, kind, context = list(compare.groups()), 'explicit-comparison', [target]
    else:
        # A section heading is usable only in the same direct DOM parent, with
        # contiguous intervening narrative; tables or short headings stop search.
        i = blocks.index(target)
        context = []
        years = []
        kind = 'unknown'
        for prev in reversed(blocks[max(0, i-12):i]):
            if prev.get('parent_locator') != target.get('parent_locator'):
                break
            cmp = COMPARISON.fullmatch(prev['source_text'].strip())
            if cmp:
                years, kind, context = list(cmp.groups()), 'section-comparison', [prev]
                break
            if prev.get('type') != 'paragraph' or len(prev['source_text']) < 60 or FUTURE.search(prev['source_text']):
                break
        if not years:
            years = sorted(set(FISCAL.findall(text)))
            if years:
                kind, context = 'explicit-period', [target]
    explicit_years = set(FISCAL.findall(text))
    if kind == 'section-comparison' and explicit_years and not explicit_years.issubset(set(years)):
        return out
    if years and all(y in mapping for y in years):
        out.update(kind=kind, period_candidates=sorted({mapping[y] for y in years}), context=[_witness(b) for b in context])
    return out
