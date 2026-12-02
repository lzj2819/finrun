"""解析CN/HK官方PDF并准备独立真实调查run；不发送模型。"""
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
from finrun_data.filing_evidence_v1 import parse_pdf
from model_settings import load as load_settings

CASES = {
    'CN': {
        'company': '贵州茅台', 'period': '2025-12-31', 'case_id': 'CN-600519-2025-annual',
        'run_id': 'cn-moutai-live-001',
        'url': 'https://www.moutaichina.com/mtgf/articleFileDir/2026-04/17/1b9fae59825c41bf9a776892a00565f7.pdf',
        'filed_at': '2026-04-17', 'page_start': 8, 'page_end': 30,
    },
    'HK': {
        'company': 'Tencent Holdings Limited', 'period': '2024-12-31',
        'case_id': 'HK-00700-2024-annual', 'run_id': 'hk-tencent-live-001',
        'url': 'https://www1.hkexnews.hk/listedco/listconews/sehk/2025/0408/2025040800667.pdf',
        'filed_at': '2025-04-08', 'page_start': 2, 'page_end': 25,
    },
}


def write_json(path, value):
    with Path(path).open('x', encoding='utf-8', newline='\n') as file:
        json.dump(value, file, ensure_ascii=False, indent=2, sort_keys=True)
        file.write('\n')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('market', choices=('CN', 'HK'))
    parser.add_argument('pdf', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--ocr', action='store_true')
    args = parser.parse_args()
    case = CASES[args.market]
    output = args.output if args.output.is_absolute() else ROOT / args.output
    output.mkdir(parents=True, exist_ok=False)
    raw_sha = sha(args.pdf)
    source = {'official_url': case['url'], 'filed_at': case['filed_at'],
              'provenance': 'online', 'retrieved_at': dt.datetime.now(dt.UTC).isoformat()}
    document, manifest = parse_pdf(args.pdf, raw_sha, case['company'], case['period'], source,
                                   case['page_start'], case['page_end'], ocr=args.ocr)
    metrics = {name: {'state': 'unknown', 'value_decimal': None,
                      'reason': 'original_text_probe_only_not_numeric_evidence'}
               for name in ('revenue_ttm', 'operating_cash_flow_ttm')}
    snapshot = {'schema_version': 'history-analysis.1.0', 'company': {'name': case['company']},
                'periods': [{'period_end': case['period'], 'metrics': metrics}],
                'display_periods': [case['period']]}
    value = {'schema_version': 'investigation-live-input.1', 'case_id': case['case_id'],
             'market': args.market, 'source_provenance': 'online', 'snapshot': snapshot,
             'documents': [document], 'manifests': [manifest]}
    input_path = output / f'{args.market}-input.json'
    write_json(input_path, value)
    settings = load_settings()
    pack = EvidencePack(snapshot, [document], [manifest])
    metric_refs = {case['period'] + ':' + name for name in metrics}
    plan_data = {'node': 'planner', 'input_hash': document_hash(snapshot),
                 'evidence_hash': pack.manifest_hash, 'metric_refs': sorted(metric_refs),
                 'documents': [manifest]}
    model = type('RequestModel', (), {'model': settings.model, 'evaluation_mode': 'live_evaluation'})()
    planner_request = _request(model, 'planner', plan_data, PlanSelection.model_json_schema())
    write_json(output / f'{args.market}-planner-request.json', planner_request)
    approval = {
        'schema_version': 'investigation-live-approval.1', 'case_id': case['case_id'],
        'run_id': case['run_id'], 'approved': True,
        'approval_text': '用户批准CN/HK原文适配与真实补查验证，每市场最多1run/5发送',
        'approved_at': dt.datetime.now(dt.UTC).isoformat(),
        'model': settings.model, 'destination_host': urlparse(DEEPSEEK_URL).netloc,
        'input_sha256': sha(input_path), 'planner_request_sha256': document_hash(planner_request),
        'max_runs': 3, 'max_sends': 15, 'max_sends_this_run': 5,
        'no_automatic_retry': True, 'production_dispatch': False,
        'source_requests': 1, 'scope_id': 'm5-bilingual-live-20261115',
        'scope': f'{args.market} selected official filing pages only',
    }
    write_json(output / 'approval.json', approval)
    rows = [{'path': name, 'sha256': sha(output / name)} for name in (
        f'{args.market}-input.json', f'{args.market}-planner-request.json', 'approval.json')]
    rows.append({'path': 'source.pdf', 'sha256': raw_sha})
    write_json(output / 'prepare-manifest.json', {
        'schema_version': 'investigation-live-prepare.1', 'result': 'pass',
        'external_model_calls': 0, 'source_requests': 1, 'production_dispatch': False,
        'document_coverage': manifest['coverage'], 'artifacts': rows,
        'sources': [{'path': 'scripts/prepare_bilingual_filing.py',
                     'sha256': sha(ROOT / 'scripts/prepare_bilingual_filing.py')}],
    })
    print(json.dumps({'output': str(output), 'case_id': case['case_id'],
                      'blocks': len(document['blocks']), 'coverage': manifest['coverage'],
                      'planner_request_sha256': approval['planner_request_sha256'],
                      'external_model_calls': 0}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
