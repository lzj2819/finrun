"""Independent physical chapter joining, explicit-link checks and cell decoding."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def load(path):
    return json.loads(path.read_text(encoding='utf8'))


def item(heading):
    import re
    found = re.match(r'^item\s+(\d+)(?:\s*([a-z]))?(?=[.\s]|$)', heading.strip(), re.I)
    return found.group(1) if found and not found.group(2) else None


def audit():
    chapters, cells_checked = [], 0
    for ticker in ('AAPL', 'MSFT'):
        run = ROOT / 'artifacts/validation/financial-evidence-stages234-20261101-r4' / (ticker + '-run')
        manifest = load(run / 'manifest.json')
        for ref, doc in zip(manifest['indices'], manifest['documents']):
            raw, idxraw = (ROOT / doc['raw_path']).read_bytes(), (run / ref['path']).read_bytes()
            if hashlib.sha256(raw).hexdigest() != doc['raw_sha256'] or hashlib.sha256(idxraw).hexdigest() != ref['sha256']:
                raise ValueError('SOURCE_OR_INDEX_CHANGED')
            index = json.loads(idxraw)
            for wanted in ('7', '8'):
                ranges = sorted([s for s in index['sections'] if item(s['heading']) == wanted], key=lambda s: s['source_start'])
                gaps = [[a['source_end'], b['source_start']] for a, b in zip(ranges, ranges[1:]) if a['source_end'] != b['source_start']]
                blocks = [b for b in index['blocks'] if any(b['source_start'] < s['source_end'] and b['source_end'] > s['source_start'] for s in ranges)]
                links = []
                for block in blocks:
                    for link in block.get('source_links', []):
                        if link.get('relation') != 'continuation':
                            continue
                        start, end = link.get('target_source_start'), link.get('target_source_end')
                        contained = start is not None and end is not None and any(s['source_start'] <= start and end <= s['source_end'] for s in ranges)
                        in_block = start is not None and end is not None and any(b['source_start'] <= start and end <= b['source_end'] for b in blocks)
                        retained_text = link.get('target_text_status') == 'complete' and isinstance(link.get('target_text'), str)
                        links.append({'from_block': block['block_id'], 'target': link.get('target_locator'),
                                      'status': link['status'], 'target_inside_selected_ranges': contained,
                                      'target_inside_retained_full_block': in_block,
                                      'complete_target_text_retained_in_source_links': retained_text,
                                      'target_text_status': link.get('target_text_status'),
                                      'requires_additional_evidence': link['status'] != 'resolved' or not (contained or in_block or retained_text)})
                chapters.append({'ticker': ticker, 'accession': doc['accession'], 'document_sha256': doc['raw_sha256'],
                                 'item': wanted, 'physical_ranges': len(ranges), 'range_locators': [s['locator'] for s in ranges],
                                 'adjacent_physical_ranges_joinable': bool(ranges) and not gaps, 'gaps': gaps,
                                 'joined_extent': [ranges[0]['source_start'], ranges[-1]['source_end']] if ranges and not gaps else None,
                                 'source_blocks': len(blocks), 'explicit_continuations': links,
                                 'logical_completeness': 'not_claimed; physical adjacency does not prove all implicit textual relations',
                                 'explicit_link_closure_complete': all(not row['requires_additional_evidence'] for row in links)})
        directory = ROOT / 'artifacts/validation/financial-evidence-semantic-20261102-r3' / ticker
        for arm in ('B', 'C'):
            originals = load(directory / (arm + '_audit_original.json'))
            projected = load(directory / (arm + '_candidate.json'))['evidence']
            if len(originals) != len(projected):
                raise ValueError('BLOCK_COUNT_CHANGED')
            for original, current in zip(originals, projected):
                if original['source_text'] != current['source_text'] or original['chunk_sha256'] != current['chunk_sha256']:
                    raise ValueError('TEXT_CHANGED')
                table = original.get('table_structure')
                if not table:
                    continue
                compact = current['table_structure']
                changes = {(r, c): v for r, c, v in compact['semantic_exceptions']}
                decoded = []
                for r, c, text in compact['semantic_cells']:
                    value = dict(compact['semantic_defaults'], row=r, column=c, text=text)
                    value.update(changes.get((r, c), {}))
                    value.update(value.pop('other', {}))
                    decoded.append(value)
                expected = []
                for cell in table['cells']:
                    value = {k: v for k, v in cell.items() if k != 'locator'}
                    blank_default = value == dict(compact['semantic_defaults'], row=cell['row'], column=cell['column'], text='')
                    if not blank_default:
                        expected.append(value)
                if decoded != expected:
                    raise ValueError('SEMANTIC_CELL_CHANGED')
                cells_checked += len(decoded)
    return {'passed': True, 'chapters': chapters, 'semantic_cells_independently_decoded': cells_checked,
            'scope': 'physical interval and explicit-link provenance, not unconditional semantic chapter completeness'}


if __name__ == '__main__':
    result = audit()
    with Path(sys.argv[1]).open('x', encoding='utf8') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    print(json.dumps({'passed': True, 'chapters': len(result['chapters']), 'cells': result['semantic_cells_independently_decoded']}))
