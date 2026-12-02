"""Acquire only the two frozen development cases through the bounded CLI."""
from __future__ import annotations

import datetime as dt
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--expansion', action='store_true', help='Acquire only the three remaining frozen companies')
    args = parser.parse_args()
    group = 'expansion' if args.expansion else 'development'
    output = ROOT / 'artifacts/validation' / ('financial-evidence-' + group + '-' + dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    output.mkdir(exist_ok=False)
    env = os.environ.copy()
    env['PYTHONPATH'] = str(ROOT / 'python')
    results = []
    cases = [('AAPL', '0000320193', ['2024-09-28', '2025-09-27']), ('MSFT', '0000789019', ['2024-06-30', '2025-06-30'])]
    if args.expansion:
        cases = [('NVDA', '0001045810', ['2024-01-28', '2025-01-26']), ('AMZN', '0001018724', ['2024-12-31', '2025-12-31']), ('COST', '0000909832', ['2024-09-01', '2025-08-31'])]
    for ticker, cik, periods in cases:
        command = [sys.executable, '-m', 'finrun_data.sec_documents', '--cik', cik, '--output', str(output / ticker)]
        for period in periods:
            command.extend(['--period', period])
        completed = subprocess.run(command, env=env, cwd=ROOT, capture_output=True, timeout=130)
        (output / (ticker + '-stdout.json')).write_bytes(completed.stdout)
        (output / (ticker + '-stderr.log')).write_bytes(completed.stderr)
        results.append({'ticker': ticker, 'exit_code': completed.returncode})
        if completed.returncode:
            break
    result = {'kind': 'real_source_' + group + '_acquisition', 'cases': results, 'result': 'acquired_pending_independent_identity_review' if len(results) == len(cases) and all(r['exit_code'] == 0 for r in results) else 'failed', 'model_calls': 0, 'production_touched': False}
    (output / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'output': str(output), **result}))
    return 0 if result['result'] != 'failed' else 2


if __name__ == '__main__':
    raise SystemExit(main())
