"""Regenerate the shared cross-language golden fixtures.

Outputs:
  - contracts/fixtures/history-*-controlled.json gain a verified signal_hash.
  - contracts/fixtures/history-rule-golden.json pins the rule projection both
    languages must agree on. Any rule-semantics change requires regenerating
    this file deliberately; tests on both sides fail otherwise.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))

from finrun_data.history_model import signal_hash
from finrun_tools.history_metrics import calculate

FIXTURES = ROOT / 'contracts' / 'fixtures'
ENVELOPES = ['history-cn-controlled.json', 'history-hk-controlled.json', 'history-us-controlled.json']
PLAN = 'history-analysis-plan-controlled.json'


def main() -> int:
    dataset_signals = {}
    for name in ENVELOPES:
        path = FIXTURES / name
        value = json.loads(path.read_text(encoding='utf-8'))
        value['signal_hash'] = signal_hash(value['dataset'])
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        dataset_signals[name] = value['signal_hash']
        print(name, value['signal_hash'][:16])
    plan = json.loads((FIXTURES / PLAN).read_text(encoding='utf-8'))
    result = calculate(plan)
    projection = {
        'schema_version': 'history-rule-projection.1.0',
        'rules': result['rules'],
        'effective_hash': result['effective_hash'],
        'signal_hash': result['signal_hash'],
        'analysis_quality': result['analysis_quality'],
    }
    golden = {'analysis_fixture': PLAN, 'projection': projection, 'dataset_signals': dataset_signals}
    out = FIXTURES / 'history-rule-golden.json'
    out.write_text(json.dumps(golden, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('rules:', [(r['rule_id'], r['state']) for r in result['rules']])
    print('effective:', result['effective_hash'][:16], 'signal:', result['signal_hash'][:16])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
