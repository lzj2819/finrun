"""Independently decode compact model evidence and exact SDK wire artifacts."""
import copy
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))
from finrun_agent.evidence_run_store import RunStore


def load(path): return json.loads(path.read_text(encoding='utf8'))
def sha(raw): return hashlib.sha256(raw).hexdigest()
def canonical(v): return json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def decode_evidence(view):
    texts, result = {}, []
    for ref, source_text, values in view['rows']:
        def decode(value):
            if isinstance(value, dict) and set(value) == {'text_from', 'start', 'end'}:
                return texts[value['text_from']][value['start']:value['end']]
            if isinstance(value, dict): return {k: decode(v) for k, v in value.items()}
            if isinstance(value, list): return [decode(v) for v in value]
            return value
        full_text = decode(source_text)
        texts[ref] = full_text
        row = copy.deepcopy(view['defaults']); row.update(values)
        row.update(ref=ref, source_text=full_text)
        result.append(decode(row))
    return result


def main():
    directory = ROOT / 'artifacts/validation/financial-evidence-executable-approval-20261102-r8'
    output = ROOT / 'artifacts/validation/financial-evidence-executable-checks-20261102-r8'
    pack = load(directory / 'pack.json')
    assert sha(canonical(pack)) == load(directory / 'seal.json')['pack_sha256']
    for record in pack['files']:
        assert sha((ROOT / record['path']).read_bytes()) == record['sha256']
    home = ROOT / 'artifacts/acceptance' / (pack['scope_id'] + '-mock')
    scope = RunStore(home).load()
    assert scope['ledger']['sends'] == 12 and scope['pending'] is None
    assert not (ROOT / 'artifacts/acceptance' / pack['scope_id']).exists()
    checked_cells, checked_blocks, cases = 0, 0, []
    defaults = {'rowspan': 1, 'colspan': 1, 'tag': 'td', 'is_explicit_header': False, 'header_refs': [], 'status': 'mapped'}
    for case in pack['cases']:
        run = home / case['run_id']
        store = RunStore(run)
        state, manifest = store.load(), store.manifest()
        assert state['phase'] == 'reviewed' and manifest['model_mode'] == 'mock_acceptance'
        proof = load(run / 'supervisor-end.json')
        assert proof['reaped'] and proof['exit_code'] == 0
        for number, trace in enumerate(state['trace'], 1):
            archive = run / 'frozen-requests'
            wire = (archive / (str(number) + '-wire.json')).read_bytes()
            assert sha(wire) == trace['wire_sha256']
            assert load(archive / (str(number) + '-original.json')) == trace['request']
            assert load(archive / (str(number) + '-projected.json')) == trace['projected_request']
            assert load(archive / (str(number) + '-aliases.json')) == trace['aliases']
            model_request = json.loads(json.loads(wire)['messages'][1]['content'])
            assert model_request == trace['projected_request'] and trace['measurement']['capacity_passed_locally']
            payload = model_request['payload']
            original = trace['request']['payload']
            for key, fact in payload['facts'].items():
                assert all(original['facts'][key][k] == v for k, v in fact.items())
            if 'evidence' in payload:
                rows = decode_evidence(payload['evidence'])
                assert len(rows) == len(original['evidence']) == len(trace['aliases'])
                for row in rows:
                    ref = trace['aliases'][row['ref']]
                    source = original['evidence'][ref]
                    block = source['block']
                    assert row['source_text'] == block['source_text']
                    for field in ('supported_periods', 'source_period_binding'):
                        assert row.get(field) == source.get(field)
                    for field in ('type', 'parse_status', 'source_links', 'unit_context', 'footnote_context', 'period_context'):
                        assert row.get(field) == block.get(field)
                    context = {k: v for k, v in (block.get('table_context') or {}).items() if k != 'raw_html'}
                    assert (row.get('table_context') or {}) == context
                    if block.get('table_structure'):
                        table = row['table_structure']
                        changes = {(r, c): value for r, c, value in table['semantic_exceptions']}
                        decoded = []
                        for r, c, text in table['semantic_cells']:
                            cell = dict(defaults, row=r, column=c, text=text)
                            cell.update(changes.get((r, c), {})); cell.update(cell.pop('other', {})); decoded.append(cell)
                        expected = []
                        for cell in block['table_structure']['cells']:
                            cleaned = {k: v for k, v in cell.items() if k != 'locator'}
                            if cleaned != dict(defaults, row=cell['row'], column=cell['column'], text=''):
                                expected.append(cleaned)
                        assert decoded == expected
                        checked_cells += len(decoded)
                    checked_blocks += 1
            provider = load(run / 'provider' / (str(number) + '-reply.json'))
            reply = json.loads(provider['choices'][0]['message']['content'])
            for claim in reply.get('claims', []):
                claim['evidence_refs'] = [trace['aliases'][r] for r in claim['evidence_refs']]
            assert reply == trace['reply']
        cases.append({'run_id': case['run_id'], 'ledger': state['ledger'], 'passed': True,
                      'requests': [{'role': t['role'], 'wire_bytes': t['measurement']['wire_bytes'],
                                    'offline_tokens': t['measurement']['offline_tokens']} for t in state['trace']]})
    result = {'passed': True, 'cases': cases, 'independent_decoded_block_appearances': checked_blocks,
              'independent_decoded_cell_appearances': checked_cells, 'real_model_calls': 0, 'live_scope_exists': False,
              'scope': 'model payload semantic conservation and executable protocol proof, not financial accuracy'}
    with (output / 'independent-delivery-audit.json').open('x', encoding='utf8') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    print(json.dumps({'passed': True, 'runs': len(cases), 'blocks': checked_blocks, 'cells': checked_cells}))


if __name__ == '__main__': main()
