"""Freeze an offline comparison proposal; never dispatch or approve model calls."""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from finrun_data.sec_retrieval_v4 import item_number
from finrun_agent.evidence_run_store import RunStore

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'artifacts/validation/financial-evidence-stages234-20261101-r4'
EVAL = ROOT / 'docs/evaluation/financial-evidence-20261028'
COMPANIES = {'AAPL': '0000320193', 'MSFT': '0000789019'}
BUDGET = {'model_sends_per_run': 6, 'active_seconds_per_run': 600, 'shared_tool_calls_per_run': 32, 'searches_per_run': 8, 'reads_per_run': 12}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def put(root, name, obj):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as stream:
        stream.write((json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8'))


def development_questions():
    items = read_json(EVAL / 'questions.source-acquired.2.json')['items']
    result = [{k: obj[k] for k in ('id', 'cik', 'split', 'fiscal_years', 'report_periods', 'question')} for obj in items if obj['cik'] in COMPANIES.values() and obj['split'] == 'development']
    counts = {}
    for obj in items:
        counts[obj['cik']] = counts.get(obj['cik'], 0) + 1
    if counts != {'0000320193': 10, '0000789019': 10, '0001045810': 10, '0001018724': 10, '0000909832': 10} or len(result) != 20:
        raise ValueError('question denominator mismatch')
    return result


def question_inventory():
    """All IDs remain in denominators; held-out text/answers are not supplied."""
    corpus = read_json(EVAL / 'document-corpus.v1.json')['items']
    companies = {d['cik']: (d['ticker'], d['split']) for d in corpus}
    rows = []
    for q in read_json(EVAL / 'questions.source-acquired.2.json')['items']:
        ticker, split = companies[q['cik']]
        if q['split'] != split:
            raise ValueError('question split mismatch')
        rows.append({'id': q['id'], 'ticker': ticker, 'cik': q['cik'], 'split': split,
                     'status': 'offline_candidate_only_not_evaluated' if ticker in COMPANIES else
                     'held_out_not_attempted' if split != 'development' else 'numeric_alignment_not_prepared'})
    if len(rows) != 50 or len({row['id'] for row in rows}) != 50:
        raise ValueError('question denominator mismatch')
    return rows


def project(block):
    """Use the same representation for both arms, without duplicated raw HTML."""
    keys = ('block_id', 'type', 'chunk_sha256', 'document_sha256', 'dom_locator',
            'source_text', 'section_path', 'source_start', 'source_end', 'parent_block_id',
            'source_links', 'section_locators', 'table_structure', 'unit_context',
            'period_context', 'footnote_context', 'parse_status')
    result = {key: block[key] for key in keys if key in block}
    if block.get('table_context'):
        result['table_context'] = {key: value for key, value in block['table_context'].items() if key != 'raw_html'}
    return result


def candidate(task, blocks):
    payload = {'common_task': task, 'evidence': blocks, 'representation': 'parsed-blocks-no-raw-html.1',
               'common_task_sha256': digest(canonical(task)), 'tokens': None,
               'scope': 'offline candidate; no provider framing/system prompts included; not an executable request'}
    size = len(canonical(payload))
    capacity = {'canonical_candidate_bytes': size, 'limit_bytes': 512 * 1024,
                'capacity': 'blocked_byte_limit' if size > 512 * 1024 else 'token_capacity_unknown',
                'tokens': None, 'token_measurement': 'unknown_no_trusted_tokenizer',
                'provider_wire_bytes': None, 'truncated': False,
                'text_only_bytes_diagnostic': sum(len(block['source_text'].encode('utf-8')) for block in blocks)}
    return payload, capacity


def unique_blocks(blocks):
    result = {}
    for block in blocks:
        key = (block['document_sha256'], block['block_id'])
        if key in result and result[key] != block:
            raise ValueError('conflicting block identity')
        result[key] = block
    return [result[key] for key in sorted(result)]


def checked_index(data, expected):
    if digest(data) != expected:
        raise ValueError('index hash mismatch')
    return json.loads(data)



def build(out):
    out.mkdir(parents=False, exist_ok=False)
    questions = development_questions()
    inputs = {}
    def record(path):
        data = path.read_bytes()
        inputs[str(path.relative_to(ROOT)).replace('\\', '/')] = {'sha256': digest(data), 'bytes': len(data)}
        return data
    inventory = question_inventory()
    put(out, 'question_inventory.json', inventory)
    for p in [EVAL / 'comparison-protocol.automated.2.json', EVAL / 'questions.source-acquired.2.json', EVAL / 'samples.source-acquired.2.json', EVAL / 'document-corpus.v1.json', ROOT / 'contracts/schemas/financial-evidence-workflow.v4.schema.json', Path(__file__), ROOT / 'python/finrun_data/sec_retrieval_v4.py', ROOT / 'python/finrun_agent/evidence_run_store.py', ROOT / 'python/finrun_agent/evidence_research_experimental.py']:
        record(p)
    for ticker, cik in COMPANIES.items():
        run = BASE / (ticker + '-run')
        bundle = json.loads(record(run / 'run-bundle.json'))
        manifest_input = json.loads(record(run / 'manifest.json'))
        state = RunStore(run).load()
        if state['phase'] != 'reviewed' or state['pending'] is not None or state['claims'] != bundle['checkpoint']['state']['claims']:
            raise ValueError('unreviewed or mismatched historical bundle')
        for key in ('facts', 'calculations'):
            if manifest_input[key] != bundle[key]:
                raise ValueError('manifest/bundle mismatch: ' + key)
        for key, frozen_key in [('facts', 'fact_snapshot_hash'), ('calculations', 'calculation_snapshot_hash')]:
            if digest(canonical(manifest_input[key])) != manifest_input['frozen'][frozen_key]:
                raise ValueError('numeric snapshot mismatch')
        if manifest_input['documents'] != bundle['documents'] or manifest_input['company'] != bundle['company'] or bundle['company']['cik'] != cik:
            raise ValueError('historical company/document mismatch')
        for p in sorted((run / 'assets/code').glob('*')):
            record(p)
        for source in manifest_input['sources']:
            if digest(record(ROOT / source['path'])) != source['sha256']:
                raise ValueError('frozen workflow source changed')
        for p in sorted((run / 'events').glob('*.json')):
            record(p)
        for p in [run / 'anchor.json', run / 'assets/replies.json', BASE / 'inputs' / ticker / 'spec.json']:
            record(p)
        task = {'company': bundle['company'], 'questions': [q for q in questions if q['cik'] == cik], 'documents': bundle['documents'], 'facts': bundle['facts'], 'calculations': bundle['calculations'], 'budget': BUDGET, 'output_contract': 'financial-evidence-workflow.v4.schema.json', 'model_provider': 'unknown', 'model_version': 'unknown', 'tokenizer': 'unknown', 'tokens': None}
        put(out, ticker + '/common_task.json', task)
        supplies, indexed_blocks = [], {}
        for i, doc in enumerate(bundle['documents']):
            index_bytes = record(run / 'assets' / ('index-%d.json' % i))
            index = checked_index(index_bytes, manifest_input['indices'][i]['sha256'])
            rawpath = ROOT / Path(doc['raw_path'])
            raw = record(rawpath)
            if digest(raw) != doc['raw_sha256'] or index['document_sha256'] != doc['raw_sha256']:
                raise ValueError('source hash mismatch')
            indexed_blocks.update({(b['document_sha256'], b['block_id']): b for b in index['blocks']})
            text = raw.decode(index['encoding'])
            for item in ('7', '8'):
                found = [s for s in index['sections'] if item_number(s['heading']) == item]
                if not found:
                    raise ValueError('missing section')
                for candidate_number, section in enumerate(found):
                    start, end = section['source_start'], section['source_end']
                    if not 0 <= start < end <= len(text):
                        raise ValueError('invalid section span')
                    raw_section = text[start:end].encode('utf-8')
                    filename = ticker + '/sections/' + doc['accession'] + '-item' + item + '-candidate' + str(candidate_number) + '.html'
                    path = out / filename
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with path.open('xb') as stream:
                        stream.write(raw_section)
                    blocks = [b for b in index['blocks'] if b['source_start'] < end and b['source_end'] > start]
                    supplies.append({'file': filename, 'section': section, 'logical_completeness': 'unknown' if len(found) != 1 else 'indexed physical range; logical completeness not independently established', 'raw_utf8_bytes': len(raw_section), 'tokens': 'unknown', 'blocks': blocks})
        # Validate that historical evidence really was read in this frozen run.
        read_ids = {tuple(key) for key in state['retrieval']['read_ids']}
        if read_ids != {(entry['document_sha256'], entry['block']['block_id']) for entry in bundle['evidence'].values()}:
            raise ValueError('historical read provenance mismatch')
        for entry in bundle['evidence'].values():
            key = (entry['document_sha256'], entry['block']['block_id'])
            if indexed_blocks.get(key) != entry['block']:
                raise ValueError('historical evidence/index mismatch')
        put(out, ticker + '/evidence_supply.json', {'B': {'sections': supplies, 'truncated': False, 'scope': 'all overlapping blocks from every detected Item7/8 physical range; repeated headers/continuations leave logical completeness unknown'}, 'C': {'historical_actual_reads': bundle['evidence'], 'status': 'mock historical reference only; not a future live result'}})
        b_blocks = [project(block) for block in unique_blocks(block for section in supplies for block in section['blocks'])]
        c_blocks = [project(block) for block in unique_blocks(entry['block'] for entry in bundle['evidence'].values())]
        capacities = {}
        for arm, blocks in [('B', b_blocks), ('C', c_blocks)]:
            payload, capacity = candidate(task, blocks)
            capacities[arm] = capacity
            put(out, ticker + '/' + arm + '_candidate.json', payload)
        put(out, ticker + '/capacity.json', capacities)
        put(out, ticker + '/historical_reference.json', {'run_manifest': str((run / 'manifest.json').relative_to(ROOT)), 'run_bundle': str((run / 'run-bundle.json').relative_to(ROOT)), 'status': 'mock; request and evidence reference only; no model quality claim'})
    manifest = {'version': 'stage5.offline.2', 'live_execution_allowed': False, 'strict_pair_ready': False,
                'blockers': ['provider, model version, tokenizer, system/schema framing and context capacity are not frozen',
                             'B logical chapter completeness is unknown, notably repeated Microsoft headers',
                             'candidate bytes may exceed the existing cap; no content was truncated',
                             'historical C reads are mock-selected; future live C selection/request sequence is unknown',
                             'same representation/common task do not establish equivalent live model policies or quality',
                             'ten-question inventory has not been mapped to runtime three base plus at most three extra questions',
                             'live scope and concrete token/monetary allowance not authorized', 'NVDA numeric alignment not prepared'],
                'denominator': {'total': len(inventory), 'by_company': {ticker: sum(row['ticker'] == ticker for row in inventory) for ticker in sorted({row['ticker'] for row in inventory})},
                                'held_out': sorted({row['ticker'] for row in inventory if row['split'] != 'development'}),
                                'question_inventory': 'question_inventory.json', 'held_out_answer_or_evidence_used': False,
                                'question_json_parsed': True, 'held_out_retrieval_or_model_execution': False},
                'A': {'status': 'not_executed', 'scope': 'common existing numerical questions Q01-Q03 only; no old model results',
                      'eligible_question_ids': [row['id'] for row in inventory if row['id'].endswith(('-Q01', '-Q02', '-Q03'))]},
                'metrics': {'semantic_correctness': 'not_measured', 'important_omissions': 'not_measured', 'chinese_readability': 'not_measured',
                            'citation_support': 'not_measured', 'correct_abstention': 'not_measured', 'numeric_replay': 'historical independent audit only, not new A/B/C results'},
                'suggestion_pending_approval': {'companies': ['AAPL', 'MSFT'], 'arms': ['B', 'C'], 'runs': 4,
                                                'maximum_sends': 24, 'per_run': BUDGET, 'scope': None, 'token_allowance': None,
                                                'monetary_allowance': None, 'executable': False, 'executed': False},
                'input_hashes': inputs, 'files': []}
    for p in sorted(out.rglob('*')):
        if p.is_file():
            data = p.read_bytes()
            manifest['files'].append({'path': p.relative_to(out).as_posix(), 'sha256': digest(data), 'bytes': len(data)})
    put(out, 'manifest.json', manifest)
    put(out, 'seal.json', {'manifest_sha256': digest((out / 'manifest.json').read_bytes())})


def verify(out):
    m = read_json(out / 'manifest.json')
    if read_json(out / 'seal.json') != {'manifest_sha256': digest((out / 'manifest.json').read_bytes())}:
        raise ValueError('manifest seal mismatch')
    if m.get('live_execution_allowed') is not False or m.get('strict_pair_ready') is not False:
        raise ValueError('unauthorized readiness')
    for name, expected in m.get('input_hashes', {}).items():
        p = Path(name)
        if p.is_absolute() or '..' in p.parts or not (ROOT / p).resolve().is_relative_to(ROOT.resolve()):
            raise ValueError('invalid input path')
        data = (ROOT / p).read_bytes()
        if len(data) != expected['bytes'] or digest(data) != expected['sha256']:
            raise ValueError('input changed: ' + name)
    paths = set()
    for entry in m['files']:
        name = entry['path']
        p = Path(name)
        if p.is_absolute() or '..' in p.parts or name in paths:
            raise ValueError('invalid path')
        paths.add(name)
        target = out / p
        if not target.resolve().is_relative_to(out.resolve()) or target.is_symlink():
            raise ValueError('symlink')
        data = target.read_bytes()
        if len(data) != entry['bytes'] or digest(data) != entry['sha256']:
            raise ValueError('file mismatch: ' + name)
    actual = {p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file()}
    if actual != paths | {'manifest.json', 'seal.json'}:
        raise ValueError('unexpected or missing files')
    if m.get('version') == 'stage5.offline.2':
        inventory = read_json(out / 'question_inventory.json')
        if len(inventory) != 50 or len({row['id'] for row in inventory}) != 50:
            raise ValueError('denominator mismatch')
        for ticker in COMPANIES:
            task = read_json(out / ticker / 'common_task.json')
            capacities = read_json(out / ticker / 'capacity.json')
            if task['budget'] != BUDGET:
                raise ValueError('budget mismatch')
            for arm in ('B', 'C'):
                payload = read_json(out / ticker / (arm + '_candidate.json'))
                rebuilt, capacity = candidate(task, payload['evidence'])
                if payload != rebuilt or capacities[arm] != capacity:
                    raise ValueError('candidate capacity or common task mismatch')
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['build', 'verify'])
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    if args.command == 'build':
        build(args.directory)
    verify(args.directory)
    print('verified offline comparison package; live execution forbidden')


if __name__ == '__main__':
    main()
