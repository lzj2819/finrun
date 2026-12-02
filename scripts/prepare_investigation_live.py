"""准备Apple真实评测输入与批准绑定；只读冻结公开工件，不联网。"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import sys
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'python'), str(ROOT / 'scripts')]

from finrun_agent.investigation import EvidencePack, PlanSelection, _request
from finrun_agent.model import DEEPSEEK_URL
from finrun_agent.research_validation import document_hash
from model_settings import load as load_settings

PACK = ROOT / 'artifacts/validation/financial-evidence-executable-approval-20261102-r8/pack.json'


def write_json(path, value):
    with Path(path).open('x', encoding='utf-8', newline='\n') as file:
        json.dump(value, file, ensure_ascii=False, indent=2, sort_keys=True)
        file.write('\n')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    output = args.output if args.output.is_absolute() else ROOT / args.output
    output.mkdir(parents=True, exist_ok=False)
    pack = json.loads(PACK.read_text(encoding='utf-8'))
    case = next(item for item in pack['cases'] if item['run_id'] == 'AAPL-B_current_MDA')
    manifest = case['manifest']
    documents = []
    for row in manifest['indices']:
        path = ROOT / row['path']
        if sha(path) != row['sha256']:
            raise ValueError('FROZEN_INDEX_HASH_MISMATCH')
        documents.append(json.loads(path.read_text(encoding='utf-8')))
    public_documents = {row['raw_sha256']: row for row in manifest['documents']}
    manifests = []
    for document in documents:
        sha256 = document['document_sha256']
        public = public_documents[sha256]
        manifests.append({
            'document_sha256': sha256, 'company': 'Apple',
            'report_period': manifest['frozen']['document_periods'][sha256],
            'parser_version': document['parser_version'],
            'source': {'official_url': public['official_url'], 'accession': public['accession'],
                       'filed_at': public['filed_at'], 'provenance': 'online'},
            'sections': [{'locator': section['locator'], 'heading': section['heading']}
                         for section in document['sections']],
        })
    periods = {}
    for name, metric in manifest['calculations'].items():
        period = max(metric['periods'])
        periods.setdefault(period, {'period_end': period, 'metrics': {}})['metrics'][name] = {
            'state': 'available', 'value_decimal': metric['value_decimal'],
            'formula_id': metric['formula_id'],
        }
    snapshot = {'schema_version': 'history-analysis.1.0', 'company': {'name': 'Apple'},
                'periods': [periods[key] for key in sorted(periods, reverse=True)],
                'display_periods': sorted(periods, reverse=True)}
    case_id = 'US-AAPL-B-current-MDA'
    value = {'schema_version': 'investigation-live-input.1', 'case_id': case_id,
             'market': 'US', 'source_provenance': 'online', 'snapshot': snapshot,
             'documents': documents, 'manifests': manifests}
    input_path = output / 'US-input.json'
    write_json(input_path, value)

    settings = load_settings()
    pack_view = EvidencePack(snapshot, documents, manifests)
    input_hash = document_hash(snapshot)
    metric_refs = {period['period_end'] + ':' + name
                   for period in snapshot['periods'] for name in period['metrics']}
    plan_data = {'node': 'planner', 'input_hash': input_hash,
                 'evidence_hash': pack_view.manifest_hash,
                 'metric_refs': sorted(metric_refs), 'documents': manifests}
    model = type('RequestModel', (), {'model': settings.model, 'evaluation_mode': 'live_evaluation'})()
    planner_request = _request(model, 'planner', plan_data, PlanSelection.model_json_schema())
    write_json(output / 'US-planner-request.json', planner_request)
    approval = {
        'schema_version': 'investigation-live-approval.1',
        'case_id': case_id, 'run_id': 'us-aapl-live-001',
        'approved': True, 'approval_text': '可以批准开始真实流程测试',
        'approved_at': dt.datetime.now(dt.UTC).isoformat(),
        'model': settings.model, 'destination_host': urlparse(DEEPSEEK_URL).netloc,
        'input_sha256': sha(input_path), 'planner_request_sha256': document_hash(planner_request),
        'max_runs': 3, 'max_sends': 15, 'max_sends_this_run': 5,
        'no_automatic_retry': True, 'production_dispatch': False,
        'source_requests': 0, 'scope': 'US frozen public filings only; CN/HK not prepared',
    }
    write_json(output / 'approval.json', approval)
    manifest_rows = []
    for name in ('US-input.json', 'US-planner-request.json', 'approval.json'):
        manifest_rows.append({'path': name, 'sha256': sha(output / name)})
    write_json(output / 'prepare-manifest.json', {
        'schema_version': 'investigation-live-prepare.1', 'result': 'pass',
        'external_model_calls': 0, 'source_requests': 0, 'production_dispatch': False,
        'artifacts': manifest_rows,
        'sources': [{'path': 'scripts/prepare_investigation_live.py',
                     'sha256': sha(ROOT / 'scripts/prepare_investigation_live.py')}],
    })
    print(json.dumps({'output': str(output), 'case_id': case_id, 'model': settings.model,
                      'destination_host': approval['destination_host'],
                      'planner_request_sha256': approval['planner_request_sha256'],
                      'external_model_calls': 0}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
