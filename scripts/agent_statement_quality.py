"""Statement-level quality signals from archived research reports.

Answers two visibility gaps: (a) how much of a report is "data unavailable"
sentences (missing_dependency / relation_unavailable) versus analysed ones —
a rising share means the source is degrading, not that the report is bad; and
(b) how repetitive the generated sentences are (same-opening share and
predicate variety). These are signals for inspection, never release gates.

  python scripts/agent_statement_quality.py [--pattern agent-a28]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
ROLES_MARKETS = ('CN', 'HK', 'US')
HEAD_CHARS = 10


def blocked(predicate: str) -> bool:
    return predicate.startswith('missing_') or predicate.endswith('_unavailable')


def market_stats(report):
    findings = report['research']['analyst']
    statements = findings['statements']
    by_id = {s['statement_id']: s for s in statements}
    predicates = [s['predicate'] for s in statements]
    heads = {}
    for s in statements:
        heads[s['text'][:HEAD_CHARS]] = heads.get(s['text'][:HEAD_CHARS], 0) + 1
    themes = []
    for theme in findings['themes']:
        rows = [by_id[sid] for sid in theme['statement_ids'] if sid in by_id]
        analysed = sum(1 for row in rows if not blocked(row['predicate']))
        themes.append({'theme_id': theme['theme_id'], 'statements': len(rows),
                       'analysed': analysed, 'blocked': len(rows) - analysed})
    return {
        'statements': len(statements),
        'blocked': sum(1 for p in predicates if blocked(p)),
        'blocked_share': round(sum(1 for p in predicates if blocked(p)) / max(1, len(statements)), 4),
        'missing_dependency': sum(1 for p in predicates if p == 'missing_dependency'),
        'relation_unavailable': sum(1 for p in predicates if p == 'relation_unavailable'),
        'predicate_variety': len(set(predicates)),
        'same_opening': sum(c for c in heads.values() if c > 1),
        'same_opening_share': round(sum(c for c in heads.values() if c > 1) / max(1, len(statements)), 4),
        'themes': themes,
    }


def main() -> int:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser()
    parser.add_argument('--pattern', default='agent-a28')
    args = parser.parse_args()
    out = {}
    for directory in sorted(ROOT.glob(f'artifacts/validation/{args.pattern}*')):
        for market in ROLES_MARKETS:
            path = directory / f'{market}-detail.json'
            if not path.exists():
                continue
            try:
                report = json.loads(path.read_text(encoding='utf-8'))['data']['report']
            except (OSError, ValueError, KeyError):
                continue
            out.setdefault(market, []).append({'source': directory.name, **market_stats(report)})
    for market, rows in out.items():
        for row in rows:
            print('%s %-64s statements=%d blocked=%.0f%% (missing=%d unavailable=%d) '
                  'predicates=%d same_opening=%.0f%%'
                  % (market, row['source'], row['statements'], 100 * row['blocked_share'],
                     row['missing_dependency'], row['relation_unavailable'],
                     row['predicate_variety'], 100 * row['same_opening_share']))
            for theme in row['themes']:
                print('   theme %-24s analysed=%d blocked=%d' % (theme['theme_id'], theme['analysed'], theme['blocked']))
    print(json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
