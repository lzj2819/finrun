"""Read-only, independently decode the exact frozen reviewer user payload."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))
from finrun_agent.evidence_mda_alias_projection import project_catalog
from finrun_agent.evidence_bc_candidate_adapter_v2 import OfficialOfflineCounter


def decode_evidence(payload):
    packed = payload['evidence']
    bindings = [dict(zip(packed['period_binding_fields'], values))
                for values in packed.get('period_binding_dictionary', [])]
    texts, decoded = {}, []

    def text_spans(value):
        if isinstance(value, dict) and set(value) == {'text_from', 'start', 'end'}:
            start, end = value['start'], value['end']
            source = texts[value['text_from']]
            assert type(start) is int and type(end) is int and 0 <= start <= end <= len(source)
            return source[start:end]
        if isinstance(value, dict): return {k: text_spans(v) for k, v in value.items()}
        if isinstance(value, list): return [text_spans(v) for v in value]
        return value

    for ref, source_text, overrides in packed['rows']:
        row = {**copy.deepcopy(packed['defaults']), **copy.deepcopy(overrides)}
        if 'b' in row:
            index = row.pop('b')
            assert type(index) is int and 0 <= index < len(bindings)
            row['source_period_binding'] = copy.deepcopy(bindings[index])
        if bindings:
            row['supported_periods'] = copy.deepcopy(row['source_period_binding']['periods'])
        if 'table_defaults' in packed and isinstance(row.get('table_structure'), dict):
            row['table_structure'] = {**copy.deepcopy(packed['table_defaults']), **row['table_structure']}
        row.update(ref=ref, source_text=text_spans(source_text))
        assert ref not in texts
        texts[ref] = row['source_text']
        decoded.append(text_spans(row))
    return decoded


def audit(directory):
    counter = OfficialOfflineCounter()
    results = []
    for path in sorted(directory.glob('*_current_MDA.json')):
        packet = json.loads(path.read_bytes())
        wire = bytes.fromhex(packet['wire_hex'])
        assert hashlib.sha256(wire).hexdigest() == packet['wire_sha256']
        sdk = json.loads(wire)
        assert len(sdk['messages']) == 2 and sdk['model'] == 'deepseek-flash'
        assert sdk['max_tokens'] == 4096 and sdk['stream'] is False
        assert sdk['thinking'] == {'type': 'disabled'}
        request = json.loads(sdk['messages'][1]['content'])
        assert request == packet['projected']
        rows = decode_evidence(request['payload'])
        expected, aliases = project_catalog(packet['evidence'])
        assert aliases == packet['aliases']
        assert {r['ref']: r for r in rows} == {r['ref']: r for r in expected}
        for row in rows:
            original = packet['evidence'][aliases[row['ref']]]['block']
            assert row['source_text'] == original['source_text']
            assert hashlib.sha256(row['source_text'].encode()).hexdigest() == original['chunk_sha256']
        for key in ('claims', 'context_notes', 'excluded_notes'):
            restored = copy.deepcopy(request['payload'][key])
            for row in restored:
                row['evidence_refs'] = [aliases[r] for r in row['evidence_refs']]
            assert restored == packet['request']['payload'][key]
        tokens = counter.count(sdk['messages'])
        assert tokens == packet['measurement']['offline_tokens']
        assert tokens + 128 <= 24000 and len(wire) <= 524288
        assert packet['measurement']['capacity_passed_locally'] is True
        for row in packet['source_files']:
            assert hashlib.sha256((ROOT / row['path']).read_bytes()).hexdigest() == row['sha256']
        results.append({'case': path.stem, 'wire_bytes': len(wire), 'offline_tokens': tokens,
                        'headroom_tokens': 128, 'decoded_blocks': len(rows),
                        'semantic_cells': sum(len((r.get('table_structure') or {}).get('semantic_cells', [])) for r in rows),
                        'context_notes': len(packet['request']['payload']['context_notes']),
                        'excluded_notes': len(packet['request']['payload']['excluded_notes'])})
    assert len(results) == 4
    return {'mode': 'offline_exact_wire_independent_decoder', 'cases': results,
            'real_model_calls': 0, 'financial_accuracy': None,
            'server_tokenizer_equivalence_verified': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('directory', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    result = audit(args.directory)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    print(json.dumps(result, ensure_ascii=False))
