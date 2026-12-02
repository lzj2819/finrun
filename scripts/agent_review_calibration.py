"""Reviewer calibration scaffold: export targets for human annotation, score.

The all-pass tendency (附H #6) cannot be proven or refuted by the model's own
pass rate. This tool exports every review target from archived runs into a
worksheet for human should-flag annotation, then computes false_pass_rate —
the only metric that directly answers "is the review doing anything" — plus
objection_rate and stop_rate as drift signals.

  python scripts/agent_review_calibration.py export [--pattern agent-a28] [--out <file>]
  python scripts/agent_review_calibration.py score  <filled-worksheet.json>

Annotation is human work (about one day for ~105 targets); this tool only
removes everything mechanical around it.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
MARKETS = ('CN', 'HK', 'US')


def load_runs(pattern):
    for directory in sorted(ROOT.glob(f'artifacts/validation/{pattern}*')):
        for market in MARKETS:
            path = directory / f'{market}-detail.json'
            if not path.exists():
                continue
            try:
                detail = json.loads(path.read_text(encoding='utf-8'))
                report = detail['data']['report']
            except (OSError, ValueError, KeyError):
                continue
            yield directory.name, market, detail.get('run', {}).get('id', ''), report


def worksheet_rows(report):
    findings = report['research']['analyst']
    review = report['research']['reviewer']
    statements = {s['statement_id']: s for s in findings['statements']}
    questions = {q['question_id']: q for q in findings['question_results']}
    rows = []
    for decision in review['decisions']:
        target = decision['target_id']
        if target in statements:
            kind, subject = 'statement', statements[target]
            summary = subject.get('text', '')
            fact_ids = subject.get('fact_ids', [])
        elif target in questions:
            kind, subject = 'question', questions[target]
            summary = subject.get('question_id', '')
            fact_ids = []
        else:
            kind, summary, fact_ids = 'unknown', '', []
        rows.append({
            'target_id': target, 'kind': kind, 'summary': summary, 'fact_ids': fact_ids,
            'model_decision': decision['decision'], 'reason_code': decision.get('reason_code'),
            'objections': decision.get('objections', []),
            # Human fills: should this target have been flagged (true/false)?
            'should_flag': '',
        })
    return rows


def export(pattern, out_path):
    runs, rows = [], 0
    for source, market, run_id, report in load_runs(pattern):
        targets = worksheet_rows(report)
        runs.append({'source': source, 'market': market, 'run_id': run_id,
                     'review_status': report['research']['reviewer']['status'],
                     'objections': sum(len(d.get('objections', [])) for d in report['research']['reviewer']['decisions']),
                     'targets': targets})
        rows += len(targets)
    out_path.write_text(json.dumps({'schema_version': 'review-calibration.1', 'runs': runs}, ensure_ascii=False, indent=1),
                        encoding='utf-8')
    stopped = sum(1 for run in runs if run['review_status'] == 'stop')
    print(f'exported {rows} targets across {len(runs)} runs '
          f'(objection_rate={sum(r["objections"] for r in runs) / max(1, len(runs)):.2f}/run '
          f'stop_rate={stopped}/{len(runs)})')
    print('annotate each target: should_flag = true | false, then run: '
          f'python scripts/agent_review_calibration.py score {out_path}')


def score(worksheet_path):
    data = json.loads(Path(worksheet_path).read_text(encoding='utf-8'))
    flagged = false_passes = annotated = 0
    for run in data['runs']:
        for target in run['targets']:
            if target['should_flag'] not in (True, False):
                continue
            annotated += 1
            if target['should_flag'] is True:
                flagged += 1
                if target['model_decision'] == 'accept':
                    false_passes += 1
    runs = data['runs']
    stopped = sum(1 for run in runs if run['review_status'] == 'stop')
    result = {
        'annotated_targets': annotated,
        'should_flag_count': flagged,
        'false_passes': false_passes,
        'false_pass_rate': round(false_passes / flagged, 4) if flagged else None,
        'objection_rate_per_run': round(sum(r['objections'] for r in runs) / max(1, len(runs)), 4),
        'stop_rate': round(stopped / max(1, len(runs)), 4),
    }
    print(json.dumps(result, ensure_ascii=False, indent=1))
    if flagged == 0:
        print('no positively annotated targets: a clean batch proves nothing about leniency '
              '(annotate more runs, or plant known-defect samples)')


def main() -> int:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='command', required=True)
    export_parser = sub.add_parser('export')
    export_parser.add_argument('--pattern', default='agent-a28')
    export_parser.add_argument('--out', default=str(ROOT / 'artifacts/validation/review-calibration-worksheet.json'))
    score_parser = sub.add_parser('score')
    score_parser.add_argument('worksheet')
    args = parser.parse_args()
    if args.command == 'export':
        export(args.pattern, Path(args.out))
    else:
        score(args.worksheet)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
