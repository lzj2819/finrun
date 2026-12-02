"""Summarize model-send budgets and planner outcomes from archived live runs.

Reads offline-audit JSONs under artifacts/validation (agent-a28-* by default)
and reports request_bytes p50/p95/max, planner second-attempt usage and the
rejection-code distribution. These are measurements of ARCHIVED runs, not
production telemetry; worker stderr carries the same fields going forward.

  python scripts/agent_send_metrics.py [--pattern agent-a28]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def percentile(values, fraction):
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(fraction * (len(ordered) - 1))))
    return ordered[index]


def main() -> int:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser()
    parser.add_argument('--pattern', default='agent-a28')
    args = parser.parse_args()

    request_bytes, planner_sends, codes = [], {}, {}
    by_node = {}
    runs = 0
    for path in sorted(ROOT.glob(f'artifacts/validation/{args.pattern}*/offline-audit-*.json')):
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        for case in data.get('cases', []):
            if not isinstance(case, dict):
                continue
            runs += 1
            for node in case.get('nodes', []):
                if isinstance(node, dict) and node.get('error_code'):
                    codes[node['error_code']] = codes.get(node['error_code'], 0) + 1
            for row in case.get('responses', []):
                step = row.get('step', '')
                size = row.get('request_audit', {}).get('request_bytes')
                if isinstance(size, int):
                    request_bytes.append(size)
                    parts = step.split('_')
                    if len(parts) >= 2 and parts[0] == 'r' and parts[1] in ('planner', 'analyst', 'reviewer'):
                        by_node.setdefault(parts[1], []).append(size)
                if step.startswith('r_planner_'):
                    planner_sends[case.get('market', '?')] = planner_sends.get(case.get('market', '?'), 0) + 1

    if not request_bytes:
        print('no archived sends matched; nothing to summarize')
        return 0
    total_market_runs = max(1, runs)
    second_attempts = sum(1 for count in planner_sends.values() if count > 1)
    print('runs:', runs)
    print('request_bytes: n=%d p50=%d p95=%d max=%d limit=524288 share_of_limit=%.1f%%'
          % (len(request_bytes), percentile(request_bytes, 0.5), percentile(request_bytes, 0.95),
             max(request_bytes), 100.0 * max(request_bytes) / 524288))
    for node in ('planner', 'analyst', 'reviewer'):
        sizes = by_node.get(node, [])
        if sizes:
            print('  %-8s n=%d p50=%d p95=%d max=%d share_of_limit=%.1f%%'
                  % (node, len(sizes), percentile(sizes, 0.5), percentile(sizes, 0.95),
                     max(sizes), 100.0 * max(sizes) / 524288))
    print('planner second attempts: %d/%d market runs' % (second_attempts, total_market_runs))
    print('rejection codes:', json.dumps(dict(sorted(codes.items(), key=lambda kv: -kv[1])), ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
