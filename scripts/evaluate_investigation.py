"""导出和评分 M5 离线调查评测；不联网、不调用模型、不切换生产。"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

import jsonschema

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))

from finrun_agent.investigation_evaluation import evaluate_artifact, finalize_scorecard
from finrun_agent.investigation import attach_replay_requests
from finrun_agent.research_validation import document_hash


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def write_json(path, value):
    with Path(path).open('x', encoding='utf-8', newline='\n') as file:
        json.dump(value, file, ensure_ascii=False, indent=2, sort_keys=True)
        file.write('\n')


def sealed(value):
    unsigned = {key: item for key, item in value.items() if key != 'content_hash'}
    if value.get('content_hash') != document_hash(unsigned):
        raise ValueError('EVALUATION_CONTENT_HASH_MISMATCH')
    return value


def project_path(value):
    path = Path(value)
    path = path if path.is_absolute() else ROOT / path
    path = path.resolve()
    if not path.is_relative_to(ROOT.resolve()):
        raise ValueError('EVALUATION_PATH_OUTSIDE_PROJECT')
    return path


def file_row(path):
    path = Path(path)
    return {'path': str(path.relative_to(ROOT)).replace('\\', '/'),
            'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}


def source_rows():
    return [file_row(ROOT / relative) for relative in (
        'python/finrun_agent/investigation_evaluation.py',
        'contracts/schemas/investigation-evaluation.schema.json',
        'scripts/evaluate_investigation.py',
    )]


def export(demo_directory, output):
    demo = project_path(demo_directory)
    output = project_path(output)
    output.mkdir(parents=True, exist_ok=False)
    summary = load(demo / 'summary.json')
    if (summary.get('model_mode') != 'mock' or summary.get('source_provenance') != 'synthetic'
            or summary.get('production_dispatch') is not False):
        raise ValueError('DEMO_PROVENANCE_INVALID')
    report_schema = load(ROOT / 'contracts/schemas/investigation-report.schema.json')
    automatic = {'schema_version': 'investigation-automatic.1', 'cases': []}
    worksheet = {'schema_version': 'investigation-annotation.1', 'cases': []}
    input_rows = []
    for case in summary['cases']:
        name = case['case']
        report = load(demo / name / 'report.json')
        replay = load(demo / name / 'replay.json')
        jsonschema.validate(report, report_schema)
        automatic_row, worksheet_row = evaluate_artifact(
            report, replay, f'{demo.name}:{name}', summary['source_provenance'])
        automatic['cases'].append(automatic_row)
        worksheet['cases'].append(worksheet_row)
        input_rows.extend([file_row(demo / name / 'report.json'), file_row(demo / name / 'replay.json')])
    automatic['content_hash'] = document_hash(automatic)
    worksheet['content_hash'] = document_hash(worksheet)
    write_json(output / 'automatic.json', automatic)
    write_json(output / 'annotation-worksheet.json', worksheet)
    manifest = {
        'schema_version': 'investigation-evaluation-export.1',
        'result': 'pass', 'model_mode': 'mock', 'external_model_calls': 0,
        'production_dispatch': False, 'real_quality_validated': False,
        'inputs': input_rows, 'outputs': [file_row(output / 'automatic.json'),
                                         file_row(output / 'annotation-worksheet.json')],
        'sources': source_rows(),
    }
    write_json(output / 'manifest.json', manifest)
    print(json.dumps({'output': str(output), 'cases': len(automatic['cases']),
                      'annotation_targets': sum(len(case['annotation_targets']) for case in automatic['cases']),
                      'external_model_calls': 0}, ensure_ascii=False, indent=2))


def export_run(report_path, replay_path, case_id, market, source_provenance, output):
    report_path = project_path(report_path)
    replay_path = project_path(replay_path)
    output = project_path(output)
    output.mkdir(parents=True, exist_ok=False)
    report = load(report_path)
    replay = load(replay_path)
    if (replay_path.parent / 'model-responses').is_dir():
        replay = attach_replay_requests(replay, replay_path.parent)
    schema_name = ('investigation-live-evaluation-report.schema.json'
                   if report.get('model_mode') == 'live_evaluation'
                   else 'investigation-report.schema.json')
    jsonschema.validate(report, load(ROOT / 'contracts/schemas' / schema_name))
    automatic_row, worksheet_row = evaluate_artifact(
        report, replay, case_id, source_provenance, market)
    automatic = {'schema_version': 'investigation-automatic.1', 'cases': [automatic_row]}
    worksheet = {'schema_version': 'investigation-annotation.1', 'cases': [worksheet_row]}
    automatic['content_hash'] = document_hash(automatic)
    worksheet['content_hash'] = document_hash(worksheet)
    write_json(output / 'automatic.json', automatic)
    write_json(output / 'annotation-worksheet.json', worksheet)
    manifest = {
        'schema_version': 'investigation-evaluation-export.1',
        'result': 'pass', 'model_mode': report['model_mode'], 'external_model_calls': 0,
        'production_dispatch': False, 'real_quality_validated': False,
        'inputs': [file_row(report_path), file_row(replay_path)],
        'outputs': [file_row(output / 'automatic.json'), file_row(output / 'annotation-worksheet.json')],
        'sources': source_rows(),
    }
    write_json(output / 'manifest.json', manifest)
    print(json.dumps({'output': str(output), 'case_id': case_id,
                      'model_mode': report['model_mode'], 'external_model_calls': 0},
                     ensure_ascii=False, indent=2))


def score(worksheet_path, output=None, user_tasks=None, comparison_status='not_run'):
    worksheet_path = project_path(worksheet_path)
    output = project_path(output) if output else worksheet_path.parent / 'scorecard.json'
    worksheet = sealed(load(worksheet_path))
    automatic = sealed(load(worksheet_path.parent / 'automatic.json'))
    user_task = load(project_path(user_tasks)) if user_tasks else None
    status = user_task.get('status', 'not_run') if user_task else 'not_run'
    result = finalize_scorecard(automatic, worksheet, status, user_task, comparison_status)
    schema = load(ROOT / 'contracts/schemas/investigation-evaluation.schema.json')
    jsonschema.validate(result, schema)
    write_json(output, result)
    manifest = {
        'schema_version': 'investigation-evaluation-score.1',
        'result': 'pass', 'release_decision': result['release_decision'],
        'release_reasons': result['release_reasons'], 'external_model_calls': 0,
        'production_dispatch': False,
        'inputs': [file_row(worksheet_path), file_row(worksheet_path.parent / 'automatic.json')],
        'outputs': [file_row(output)], 'sources': source_rows(),
    }
    write_json(output.parent / 'score-manifest.json', manifest)
    print(json.dumps({'output': str(output), 'release_decision': result['release_decision'],
                      'release_reasons': result['release_reasons'],
                      'annotation_complete': result['annotation_summary']['annotation_complete']},
                     ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    export_parser = commands.add_parser('export')
    export_parser.add_argument('demo_directory')
    export_parser.add_argument('--output', required=True)
    run_parser = commands.add_parser('export-run')
    run_parser.add_argument('report')
    run_parser.add_argument('replay')
    run_parser.add_argument('--case-id', required=True)
    run_parser.add_argument('--market', required=True, choices=('CN', 'HK', 'US'))
    run_parser.add_argument('--source-provenance', default='online')
    run_parser.add_argument('--output', required=True)
    score_parser = commands.add_parser('score')
    score_parser.add_argument('worksheet')
    score_parser.add_argument('--output')
    score_parser.add_argument('--user-tasks')
    score_parser.add_argument('--comparison-status', choices=('not_run', 'completed'), default='not_run')
    args = parser.parse_args()
    if args.command == 'export':
        export(args.demo_directory, args.output)
    elif args.command == 'export-run':
        export_run(args.report, args.replay, args.case_id, args.market,
                   args.source_provenance, args.output)
    else:
        score(args.worksheet, args.output, args.user_tasks, args.comparison_status)


if __name__ == '__main__':
    main()
