"""Reversible offline compression of stage 5 evidence, without model calls."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'artifacts/validation/financial-evidence-stage5-preparation-20261102-r1/comparison-pack-r7'

def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')

def pack(value):
    keys, strings = Counter(), Counter()
    def count(v):
        if isinstance(v, dict):
            keys.update(v.keys())
            for item in v.values(): count(item)
        elif isinstance(v, list):
            for item in v: count(item)
        elif isinstance(v, str): strings[v] += 1
    count(value)
    key_list = sorted(keys, key=lambda k: (-keys[k], k))
    # Only intern repeated strings when their saved bytes exceed dictionary and reference cost.
    string_list = sorted((s for s, n in strings.items() if n > 1 and (len(s.encode('utf-8')) - 12) * (n - 1) > 16), key=lambda s: (-strings[s], s))
    ki = {s: str(i) for i, s in enumerate(key_list)}
    si = {s: i for i, s in enumerate(string_list)}
    def enc(v):
        if isinstance(v, dict): return {ki[k]: enc(x) for k, x in v.items()}
        if isinstance(v, list): return [enc(x) for x in v]
        if isinstance(v, str) and v in si: return {'~': si[v]}
        return v
    return {'format': 'stage5-compact.1', 'keys': key_list, 'strings': string_list, 'data': enc(value)}

def unpack(packed):
    if packed['format'] != 'stage5-compact.1': raise ValueError('unsupported format')
    def dec(v):
        if isinstance(v, dict):
            if set(v) == {'~'}: return packed['strings'][v['~']]
            return {packed['keys'][int(k)]: dec(x) for k, x in v.items()}
        if isinstance(v, list): return [dec(x) for x in v]
        return v
    return dec(packed['data'])

def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(canonical(value) + b'\n')

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    out = args.directory
    out.mkdir(parents=False, exist_ok=False)
    results = {}
    for ticker in ('AAPL', 'MSFT'):
        target = out / ticker
        target.mkdir()
        shutil.copyfile(SOURCE / ticker / 'evidence_supply.json', target / 'audit_original_structure.json')
        supply = json.loads((target / 'audit_original_structure.json').read_text(encoding='utf8'))
        sections = supply['B']['sections']
        groups = {}
        for s in sections:
            section = s['section']
            # Physical ranges are recorded without asserting logical continuation.
            key = s['file'].rsplit('-candidate', 1)[0]
            groups.setdefault(key, []).append({'start': section['source_start'], 'end': section['source_end'], 'heading': section['heading']})
        write(target / 'sections_analysis.json', {'groups': groups, 'interpretation': 'All indexed ranges are retained. Repeated headings may be page headers or continuations; unique logical chapter completeness remains unknown. Overlapping blocks are deduplicated by document and block identity in the source candidate.', 'logical_completeness': 'unknown'})
        results[ticker] = {}
        for arm in ('B', 'C'):
            source = json.loads((SOURCE / ticker / (arm + '_candidate.json')).read_text(encoding='utf8'))
            evidence = source['evidence']
            packed = pack(evidence)
            if unpack(packed) != evidence: raise ValueError('roundtrip failure')
            result = dict(source, evidence=packed, representation='stage5-compact.1', decoding_instructions='Evidence uses a reversible dictionary: keys contains original object field names in index order; numeric object keys reference keys. An object containing only ~ references the zero-based index in strings. Arrays retain their order and all other values are literal. Decode recursively before interpreting source_text, table_structure, spans, headers, units, periods, footnotes, parse status and source locators. An unknown status remains unknown.')
            write(target / (arm + '_candidate.json'), result)
            size = len(canonical(result))
            results[ticker][arm] = {'canonical_candidate_bytes': size, 'limit_bytes': 524288, 'capacity': 'blocked_byte_limit' if size > 524288 else 'token_capacity_unknown', 'tokens': None, 'provider_wire_bytes': None, 'truncated': False, 'roundtrip_equal': True, 'source_candidate_sha256': hashlib.sha256(canonical(source)).hexdigest()}
        write(target / 'capacity.json', results[ticker])
    write(out / 'manifest.json', {'version': 'stage5-compact.1', 'source': str(SOURCE.relative_to(ROOT)), 'live_execution_allowed': False, 'strict_pair_ready': False, 'results': results, 'limitations': ['tokenizer, provider framing and actual request capacity unknown', 'logical chapter completeness unknown', 'historical C reads are mock references', 'no paid scope authorized']})
    print(json.dumps(results, indent=2))

if __name__ == '__main__': main()
