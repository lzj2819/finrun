"""把已核验的 investigation-live-input.1 显式适配为生产 canary 冻结输入；不联网、不调用模型。"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))

from finrun_agent.investigation_v1.effects import projection
from finrun_agent.model import canonical


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    for name in ('market', 'code', 'company', 'exchange', 'source-company-id'):
        parser.add_argument('--' + name, required=True)
    args = parser.parse_args()
    old = json.loads(args.input.read_text(encoding='utf-8'))
    if old.get('schema_version') != 'investigation-live-input.1' or old.get('source_provenance') not in ('sample', 'online'):
        raise ValueError('INVESTIGATION_ADAPTER_INPUT')
    identity = {'market': args.market, 'code': args.code, 'company': args.company,
                'exchange': args.exchange, 'source_company_id': args.source_company_id}
    snapshot = old['snapshot']
    snapshot['company'] = {**snapshot.get('company', {}), **identity}
    manifests = old['manifests']
    for manifest in manifests:
        manifest.update(market=args.market, code=args.code, source_company_id=args.source_company_id)
    registry = []
    for manifest in manifests:
        source = manifest.get('source') or {}
        row = {'kind': 'official_filing'}
        for key in ('official_url', 'filed_at', 'accession'):
            if key in source:
                row['url' if key == 'official_url' else key] = source[key]
        registry.append(row)
    def normalize(item):
        if isinstance(item, float):
            if not math.isfinite(item):
                raise ValueError('INVESTIGATION_NONFINITE_NUMBER')
            return format(item, '.8f')
        if isinstance(item, dict):
            return {key: normalize(nested) for key, nested in item.items()}
        if isinstance(item, list):
            return [normalize(nested) for nested in item]
        return item

    value = {'schema_version': 'investigation-canary-input.1', 'snapshot': snapshot,
             'documents': old['documents'], 'manifests': manifests, 'identity': identity,
             'provenance': {'source_mode': old['source_provenance'], 'source_registry': registry}}
    value = normalize(value)
    checked = projection(value)
    if checked['input_hash'] != document_hash_for(value):
        raise ValueError('INVESTIGATION_ADAPTER_HASH')
    with args.output.open('x', encoding='utf-8', newline='\n') as file:
        file.write(canonical(value).decode('utf-8') + '\n')
    print(json.dumps({'output': str(args.output), 'input_hash': checked['input_hash'],
                      'documents': len(value['documents']), 'external_model_calls': 0}, ensure_ascii=False))


def document_hash_for(value):
    import hashlib
    return hashlib.sha256(canonical(value)).hexdigest()


if __name__ == '__main__':
    main()
