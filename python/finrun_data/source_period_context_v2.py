"""Source period resolver v2: bounded comparison headings and tax text."""
import hashlib
import json
import re
from . import source_period_context_v1 as v1

VERSION = 'source-period-context.2'
TAX = re.compile(r'\beffective tax rate for (20\d{2}) was\b', re.I)
TAX_COMPARE = re.compile(r'\beffective tax rate for (20\d{2}) was [^.!?]{1,80}?\bcompared (?:to|with) (20\d{2})\b', re.I)
TITLE = re.compile(r'^fiscal year (20\d{2}) compared (?:with|to) fiscal year (20\d{2})$', re.I)
HIGHLIGHTS = re.compile(r'^highlights from fiscal year (20\d{2}) compared (?:with|to) fiscal year (20\d{2}) included:$', re.I)
BOUNDARY = re.compile(r'^(?:item\s+(?!7(?:\b|\.))\d+[a-z]?\b|financial condition\b|liquidity\b|critical accounting\b|cash flows\b|results of operations\b|controls and procedures\b)', re.I)
FISCAL_HEADING = re.compile(r'^fiscal year\s+20\d{2}\b', re.I)
ITEM7 = re.compile(r'^item\s+7(?:\b|\.)', re.I)
TOP = re.compile(r'^(/html\[1\]/body\[1\]/div\[\d+\])(?:/|$)')


def resolve(index_bytes, index_hashes, documents, target_id):
    base = v1.resolve(index_bytes, index_hashes, documents, target_id)
    base['version'] = VERSION
    base['walk'] = []
    base['stop'] = 'v1_explicit_or_unknown'
    if base['kind'] != 'unknown':
        return base
    blocks = json.loads(index_bytes)['blocks']
    matches = [i for i, b in enumerate(blocks) if b['document_sha256'] + ':' + b['block_id'] == target_id]
    i = matches[0]; target = blocks[i]; text = target['source_text']
    mapping = {str(d['fiscal_year']): d['report_period'] for d in documents}
    tax = TAX_COMPARE.search(text) or TAX.search(text)
    if tax:
        years = list(tax.groups())
        if all(y in mapping for y in years):
            base.update(kind='explicit-comparison' if len(years) == 2 else 'explicit-period',
                        period_candidates=sorted({mapping[y] for y in years}), context=[v1._witness(target)],
                        stop='explicit_tax_sentence')
        return base
    match = TOP.match(target.get('parent_locator') or '')
    if not match or not any(ITEM7.match(p) for p in target.get('section_path', [])):
        base['stop'] = 'missing_parent_or_not_item7'
        return base
    target_top = match.group(1)
    saw_item7, saw_partii = False, False
    for previous in reversed(blocks[max(0, i-128):i]):
        if previous['document_sha256'] != target['document_sha256']:
            base['stop'] = 'document_boundary'; break
        t = previous['source_text'].strip()
        witness = v1._witness(previous)
        base['walk'].append(witness)
        if BOUNDARY.match(t):
            base['stop'] = 'major_boundary'; break
        if previous.get('section_path') and not any(ITEM7.match(p) for p in previous['section_path']):
            base['stop'] = 'item_boundary'; break
        if re.fullmatch(r'item\s+7\.?', t, re.I): saw_item7 = True
        if re.fullmatch(r'part\s+ii', t, re.I): saw_partii = True
        title = TITLE.fullmatch(t)
        highlight = HIGHLIGHTS.fullmatch(t)
        if title or highlight:
            pm = TOP.match(previous.get('parent_locator') or '')
            if not pm:
                base['stop'] = 'heading_missing_parent'; break
            same_top = pm.group(1) == target_top
            if highlight and not same_top:
                base['stop'] = 'list_parent_boundary'; break
            if not same_top and not (saw_item7 and saw_partii):
                base['stop'] = 'unproven_page_transition'; break
            years = (title or highlight).groups()
            if not all(y in mapping for y in years):
                base['stop'] = 'unmapped_fiscal_year'; break
            base.update(kind='section-comparison', period_candidates=sorted({mapping[y] for y in years}),
                        context=[witness], stop='comparison_heading', relation='same_dom_page' if same_top else 'repeated_item7_page_header')
            break
        if FISCAL_HEADING.match(t):
            base['stop'] = 'other_fiscal_heading'; break
    else:
        base['stop'] = 'lookback_limit_or_document_start'
    return base
