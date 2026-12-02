"""提交并验收一次真实历史研究；同目录重跑只读取原run，不重复提交。"""
from __future__ import annotations

import argparse
import datetime as dt
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import time
import uuid
import zipfile

import httpx

ROOT = Path(__file__).resolve().parents[1]
ACTIVE = {'queued', 'starting', 'running', 'pausing', 'cancelling', 'stopping', 'checkpoint_saved'}
TERMINAL = {'succeeded', 'failed', 'cancelled', 'interrupted'}


def write_json(path, value):
    with Path(path).open('w', encoding='utf-8', newline='\n') as file:
        json.dump(value, file, ensure_ascii=False, indent=2, sort_keys=True)
        file.write('\n')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--market', default='HK')
    parser.add_argument('--code', default='00700')
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--timeout-seconds', type=int, default=1200)
    parser.add_argument('--numeric-profile', choices=('tencent', 'generic'), default='tencent')
    parser.add_argument('--query-id')
    args = parser.parse_args()
    output = args.output if args.output.is_absolute() else ROOT / args.output
    output.mkdir(parents=True, exist_ok=True)
    base = 'http://127.0.0.1:8080'
    headers = {'Accept': 'application/json', 'Origin': base, 'Referer': base + '/'}
    with httpx.Client(base_url=base, headers=headers, trust_env=False, timeout=60) as client:
        client.get('/v1/me').raise_for_status()
        csrf = client.cookies.get('finrun_csrf')
        if not csrf:
            raise RuntimeError('CSRF_COOKIE_MISSING')
        submission_path = output / 'submission.json'
        if submission_path.exists():
            submission = json.loads(submission_path.read_text(encoding='utf-8'))
            run_id = submission['run']['run']['id'] if 'run' in submission else submission['run_id']
        else:
            request_key = str(uuid.uuid4())
            body = {'request_key': request_key}
            if args.query_id:
                body['query_id'] = args.query_id
            else:
                body.update(market=args.market, code=args.code)
            response = client.post('/v1/runs', headers={'X-CSRF-Token': csrf}, json=body)
            if response.status_code >= 400:
                write_json(output / 'submission-error.json', {
                    'status_code': response.status_code, 'error': response.json().get('error'),
                    'retry': False,
                })
                raise RuntimeError('RESEARCH_SUBMISSION_REJECTED')
            submission = response.json()
            submission['request_key'] = request_key
            submission['submitted_at'] = dt.datetime.now(dt.UTC).isoformat()
            write_json(submission_path, submission)
            run_id = submission['run']['run']['id']
        deadline = time.monotonic() + args.timeout_seconds
        while True:
            response = client.get(f'/v1/runs/{run_id}')
            response.raise_for_status()
            detail = response.json()
            status = detail['run']['status']
            print(json.dumps({'run_id': run_id, 'status': status,
                              'model_budget_used': detail['run'].get('model_budget_used')}, ensure_ascii=False))
            if status in TERMINAL:
                break
            if status not in ACTIVE or time.monotonic() >= deadline:
                write_json(output / 'run-detail.json', detail)
                raise RuntimeError('RESEARCH_POLLING_TIMEOUT_OR_UNKNOWN')
            time.sleep(5)
        write_json(output / 'run-detail.json', detail)
        if status != 'succeeded':
            write_json(output / 'result.json', {'result': 'failed', 'run_id': run_id,
                                                'status': status, 'error_code': detail['run'].get('error_code')})
            raise RuntimeError('RESEARCH_RUN_NOT_SUCCEEDED')
        report = detail['data']['report']
        write_json(output / 'report.json', report)
        for fmt, name in (('markdown', 'report.md'), ('bundle', 'reading-bundle.zip')):
            response = client.get(f'/v1/runs/{run_id}/report', params={'format': fmt})
            response.raise_for_status()
            (output / name).write_bytes(response.content)
        with zipfile.ZipFile(output / 'reading-bundle.zip') as bundle:
            bundle_names = bundle.namelist()
        markdown = (output / 'report.md').read_text(encoding='utf-8')
        latest = report['reading']['latest_period_end']
        metrics = next(row for row in report['periods'] if row['period_end'] == latest)['metrics']
        ttm_gap = expected = None
        if (metrics.get('operating_cash_flow_ttm', {}).get('value_decimal') is not None
                and metrics.get('net_profit_ttm', {}).get('value_decimal') is not None):
            ttm_gap = (Decimal(metrics['operating_cash_flow_ttm']['value_decimal'])
                       - Decimal(metrics['net_profit_ttm']['value_decimal']))
            expected = ttm_gap.quantize(Decimal('0.01'))
        wrong_ttm = [text for text in strings(report['reading'])
                     if args.numeric_profile == 'tencent'
                     and all(value in text for value in ('3058.48', '2414.01', '366.92'))
                     and ('TTM' in text or '最近12个月' in text)]
        correct_ttm = [text for text in strings(report['reading']) if '644.47' in text]
        cumulative_correct = any('366.92' in text and '累计' in text
                                 for text in strings(report['reading']))
        numeric = {
            'latest_period_end': latest,
            'ttm_gap_raw': str(ttm_gap) if ttm_gap is not None else None,
            'ttm_gap_expected_display': str(expected) if expected is not None else None,
            'correct_ttm_text_found': bool(correct_ttm), 'wrong_ttm_texts': wrong_ttm,
            'cumulative_gap_correct': cumulative_correct,
            'markdown_mentions_644_47': '644.47' in markdown,
            'prompt_version': report.get('metadata', {}).get('prompt_version'),
            'reading_version': report['reading']['schema_version'],
            'model_mode': report.get('metadata', {}).get('model_mode'),
            'model_budget_used': detail['run'].get('model_budget_used'),
        }
        write_json(output / 'numeric-check.json', numeric)
        passed = (report['reading']['schema_version'] == 'research-reading.5.0'
                  and report.get('metadata', {}).get('prompt_version') == 'research-nodes.3.2'
                  and report.get('metadata', {}).get('model_mode') == 'live' and not wrong_ttm)
        if args.numeric_profile == 'tencent':
            passed = passed and expected == Decimal('64447000000.00') and cumulative_correct
        result = {'result': 'pass' if passed else 'fail', 'run_id': run_id,
                  'status': status, 'report_period': latest,
                  'numeric_profile': args.numeric_profile,
                  'source_quality': report.get('source_quality'), 'analysis_quality': report.get('analysis_quality'),
                  'bundle_files': bundle_names, 'old_report_modified': False,
                  'numeric_check_passed': passed}
        write_json(output / 'result.json', result)
        rows = [{'path': name, 'sha256': sha(output / name)} for name in (
            'submission.json', 'run-detail.json', 'report.json', 'report.md',
            'reading-bundle.zip', 'numeric-check.json', 'result.json')]
        write_json(output / 'manifest.json', {
            'schema_version': 'history-live-acceptance.1', 'result': result['result'],
            'run_id': run_id, 'artifacts': rows})
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
