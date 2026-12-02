"""Read-only audit of paid B/C artifacts, including unsuccessful cases."""
import argparse
import copy
import hashlib
import json
from decimal import Decimal
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'python'), str(ROOT / 'scripts')]
from finrun_agent.evidence_run_store import RunStore
from finrun_agent.evidence_role_adapter import decode, OfficialOfflineCounter
from finrun_agent.evidence_acceptance_projection import expand_reply
from finrun_agent.evidence_research_experimental import canonical, digest
from audit_evidence_acceptance_delivery import decode_evidence as old_decode

def decode_evidence(view):
    value = copy.deepcopy(view)
    defaults = value.pop("table_defaults", None)
    if defaults is not None:
        for _, _, overrides in value["rows"]:
            if isinstance(overrides.get("table_structure"), dict):
                overrides["table_structure"] = {**copy.deepcopy(defaults), **overrides["table_structure"]}
    return old_decode(value)


def load(path):
    return json.loads(path.read_bytes())


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('pack', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    pack = load(args.pack / 'pack.json')
    assert digest(pack) == load(args.pack / 'seal.json')['pack_sha256']
    for row in pack['files']:
        assert sha((ROOT / row['path']).read_bytes()) == row['sha256']
    home = ROOT / 'artifacts/acceptance' / pack['scope_id']
    scope = RunStore(home).load()
    batch = load(home / 'batch-result.json')
    assert batch['denominator'] == len(pack['cases']) == 4
    counter = OfficialOfflineCounter()
    rows, sends, known_cost = [], 0, Decimal(0)
    blocks, cells = 0, 0
    defaults = {'rowspan': 1, 'colspan': 1, 'tag': 'td', 'is_explicit_header': False,
                'header_refs': [], 'status': 'mapped'}
    for case in pack['cases']:
        run = home / case['run_id']
        state = RunStore(run).load()
        proof = load(run / 'supervisor-end.json')
        assert proof['reaped'] and not proof['automatic_retry']
        assert state['ledger']['sends'] <= 6 and state['ledger']['tools'] <= 32
        assert state['ledger']['searches'] <= 8 and state['ledger']['reads'] <= 12
        requests = []
        trace_by_wire = {t['wire_sha256']: t for t in state['trace']}
        for wire_path in sorted((run / 'frozen-requests').glob('*-wire.json')):
            number = wire_path.name.split('-')[0]
            wire = wire_path.read_bytes()
            wire_object = json.loads(wire)
            projected = load(wire_path.with_name(number + '-projected.json'))
            original = load(wire_path.with_name(number + '-original.json'))
            aliases = load(wire_path.with_name(number + '-aliases.json'))
            assert json.loads(wire_object['messages'][1]['content']) == projected
            assert wire_object == load(run / 'provider' / (number + '-request.json'))
            tokens = counter.count(wire_object['messages'])
            assert len(wire) <= 524288 and tokens <= 24000
            assert wire_object['model'] == 'deepseek-flash'
            assert wire_object['thinking'] == {'type': 'disabled'}
            if 'evidence' in projected['payload']:
                decoded = decode_evidence(projected['payload']['evidence'])
                catalog = original['payload']['evidence']
                assert len(decoded) == len(catalog) == len(aliases)
                for row in decoded:
                    source = catalog[aliases[row['ref']]]
                    block = source['block']
                    assert row['source_text'] == block['source_text']
                    for field in ('supported_periods', 'source_period_binding'):
                        assert row.get(field) == source.get(field)
                    for field in ('type', 'parse_status', 'source_links', 'unit_context',
                                  'footnote_context', 'period_context'):
                        assert row.get(field) == block.get(field)
                    assert (row.get('table_context') or {}) == {
                        k: v for k, v in (block.get('table_context') or {}).items() if k != 'raw_html'}
                    if block.get('table_structure'):
                        table = row['table_structure']
                        exceptions = {(r, c): value for r, c, value in table['semantic_exceptions']}
                        actual = []
                        for r, c, text in table['semantic_cells']:
                            cell = dict(defaults, row=r, column=c, text=text)
                            cell.update(exceptions.get((r, c), {}))
                            cell.update(cell.pop('other', {}))
                            actual.append(cell)
                        expected = []
                        for cell in block['table_structure']['cells']:
                            clean = {k: v for k, v in cell.items() if k != 'locator'}
                            if clean != dict(defaults, row=cell['row'], column=cell['column'], text=''):
                                expected.append(clean)
                        assert actual == expected
                        cells += len(actual)
                    blocks += 1
            raw_path = run / 'provider' / (number + '-raw-response.json')
            usage = None
            if raw_path.exists():
                provider = load(raw_path)
                usage = provider.get('usage')
                if usage:
                    known_cost += (Decimal(usage['prompt_tokens']) * Decimal('0.30') +
                                   Decimal(usage['completion_tokens']) * Decimal('1.20')) / 1000000
                trace = trace_by_wire.get(sha(wire))
                if trace:
                    assert trace['request'] == original and trace['aliases'] == aliases
                    assert trace['projected_request'] == projected
                    choice = provider['choices'][0]
                    decoded = decode(trace['role'], choice['message']['content'],
                                     choice['finish_reason'], choice['message'].get('tool_calls'))
                    assert expand_reply(decoded, aliases) == trace['reply']
                    assert digest(trace['reply']) == trace['reply_sha256']
            requests.append({'number': int(number), 'wire_bytes': len(wire),
                             'offline_input_tokens': tokens, 'usage': usage})
        sends += len(requests)
        assert len(requests) == state['ledger']['sends']
        rows.append({'run_id': case['run_id'], 'arm': case['arm'], 'phase': state['phase'],
                     'stop_reason': state['stop_reason'], 'ledger': state['ledger'],
                     'claims': len(state['claims']), 'requests': requests, 'worker_reaped': True})
    assert sends == scope['ledger']['sends'] <= 13
    assert known_cost == Decimal(scope['actual_cost_usd'])
    unknown_reserve = sum((Decimal(r['reserved_usd']) for r in scope['reservations'].values()
                           if r['status'] != 'confirmed'), Decimal(0))
    assert known_cost + unknown_reserve + Decimal('0.0478143') <= Decimal('0.30')
    result = {'scope_id': pack['scope_id'], 'denominator': 4,
              'reviewed': sum(r['phase'] == 'reviewed' for r in rows), 'real_sends': sends,
              'cumulative_sends_including_previous': sends + 11,
              'known_peak_estimate_usd': str(known_cost), 'scope_pending': scope['pending'],
              'new_unknown_reserved_usd': str(unknown_reserve),
              'previous_unknown_reserve_usd': '0.0121152',
              'cumulative_peak_estimate_plus_previous_unknown_usd': str(known_cost + Decimal('0.0478143')),
              'cumulative_known_estimate_plus_all_unknown_reserves_usd': str(known_cost + unknown_reserve + Decimal('0.0478143')),
              'decoded_source_block_appearances': blocks, 'decoded_semantic_cell_appearances': cells,
              'semantic_accuracy': None, 'production_operations': 0, 'runs': rows}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf8') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    print(json.dumps({k: result[k] for k in ('denominator', 'reviewed', 'real_sends', 'known_peak_estimate_usd')}))


if __name__ == '__main__':
    main()
