"""Independent replay of a local comparison proposal; no model/source access."""
import argparse
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


def check(condition, message):
    if not condition:
        raise ValueError(message)


def audit(directory):
    manifest = load(directory / 'manifest.json')
    check(manifest['live_execution_allowed'] is False and manifest['strict_pair_ready'] is False, 'not authorized')
    check(load(directory / 'seal.json')['manifest_sha256'] == sha((directory / 'manifest.json').read_bytes()), 'manifest hash')
    for row in manifest['files']:
        raw = (directory / row['path']).read_bytes()
        check(len(raw) == row['bytes'] and sha(raw) == row['sha256'], 'output hash')
    check({p.relative_to(directory).as_posix() for p in directory.rglob('*') if p.is_file()} ==
          {row['path'] for row in manifest['files']} | {'manifest.json', 'seal.json'}, 'output inventory')
    for name, row in manifest['input_hashes'].items():
        raw = (ROOT / name).read_bytes()
        check(len(raw) == row['bytes'] and sha(raw) == row['sha256'], 'input hash')
    inventory = load(directory / 'question_inventory.json')
    original = load(ROOT / 'docs/evaluation/financial-evidence-20261028/questions.source-acquired.2.json')['items']
    check({r['id'] for r in inventory} == {r['id'] for r in original} and len(inventory) == 50, '50-question inventory')
    check(sum(r['status'] == 'held_out_not_attempted' for r in inventory) == 20, 'held-out denominator')
    cases = []
    for ticker in ('AAPL', 'MSFT'):
        run = ROOT / 'artifacts/validation/financial-evidence-stages234-20261101-r4' / (ticker + '-run')
        frozen = load(run / 'manifest.json')
        task = load(directory / ticker / 'common_task.json')
        supplies = load(directory / ticker / 'evidence_supply.json')
        capacities = load(directory / ticker / 'capacity.json')
        expected_b, expected_c, ranges, all_blocks = set(), set(), [], {}
        for number, doc in enumerate(frozen['documents']):
            index = load(run / frozen['indices'][number]['path'])
            raw = (ROOT / doc['raw_path']).read_bytes()
            check(sha(raw) == doc['raw_sha256'], 'raw document hash')
            text = raw.decode(index['encoding'])
            selected = []
            for section in index['sections']:
                match = re.match(r'^item\s+(7|8)(?:\s*([a-z]))?(?=[.\s]|$)', section['heading'].strip(), re.I)
                if match and not match.group(2):
                    selected.append(section)
            ranges.extend((doc['raw_sha256'], section['locator']) for section in selected)
            for block in index['blocks']:
                key = (doc['raw_sha256'], block['block_id'])
                all_blocks[key] = block
                if any(block['source_start'] < s['source_end'] and block['source_end'] > s['source_start'] for s in selected):
                    expected_b.add(key)
            for saved in [s for s in supplies['B']['sections'] if s['section'] in selected and s['blocks'] and s['blocks'][0]['document_sha256'] == doc['raw_sha256']]:
                section = saved['section']
                check((directory / saved['file']).read_bytes() == text[section['source_start']:section['source_end']].encode('utf-8'), 'source fragment')
        check(len(ranges) == len(supplies['B']['sections']), 'all repeated physical ranges preserved')
        bundle = load(run / 'run-bundle.json')
        expected_c = {(r['document_sha256'], r['block']['block_id']) for r in bundle['evidence'].values()}
        counts = {}
        for arm, expected in (('B', expected_b), ('C', expected_c)):
            payload = load(directory / ticker / (arm + '_candidate.json'))
            check(payload['common_task'] == task and payload['common_task_sha256'] == sha(canonical(task)), 'paired common task')
            actual = {(b['document_sha256'], b['block_id']) for b in payload['evidence']}
            check(actual == expected and len(payload['evidence']) == len(actual), 'evidence set and deduplication')
            for block in payload['evidence']:
                original_block = all_blocks[(block['document_sha256'], block['block_id'])]
                check(block['source_text'] == original_block['source_text'] and sha(block['source_text'].encode('utf-8')) == block['chunk_sha256'], 'untruncated original text')
                for field in ('unit_context', 'period_context', 'footnote_context', 'table_structure'):
                    check(block.get(field) == original_block.get(field), 'necessary context preserved')
            check(payload['tokens'] is None and capacities[arm]['tokens'] is None, 'unknown tokens')
            check(len(canonical(payload)) == capacities[arm]['canonical_candidate_bytes'], 'independent byte count')
            counts[arm] = {'blocks': len(actual), **capacities[arm]}
        check(task['facts'] == frozen['facts'] and task['calculations'] == frozen['calculations'], 'same numeric base')
        cases.append({'ticker': ticker, 'physical_ranges': len(ranges), 'arms': counts, 'passed': True})
    return {'passed': True, 'companies': cases, 'questions_in_denominator': 50,
            'real_model_calls': 0, 'semantic_quality_measured': False, 'scope': 'offline input/source consistency only'}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('directory', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    result = audit(args.directory)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    print(json.dumps({'passed': result['passed'], 'companies': len(result['companies'])}))


if __name__ == '__main__':
    main()
