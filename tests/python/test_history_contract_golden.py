"""Both agent chains share one golden file; this side pins Python to it."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))
from finrun_data.history_model import signal_hash, validate_envelope
from finrun_tools.history_metrics import calculate

FIXTURES = Path(__file__).resolve().parents[2] / 'contracts' / 'fixtures'


def golden():
    return json.loads((FIXTURES / 'history-rule-golden.json').read_text(encoding='utf-8'))


class GoldenContractTests(unittest.TestCase):
    def test_envelope_dataset_signals_match_golden_in_both_languages(self):
        for name, expected in golden()['dataset_signals'].items():
            envelope = json.loads((FIXTURES / name).read_text(encoding='utf-8'))
            validate_envelope(envelope)
            self.assertEqual(envelope['signal_hash'], signal_hash(envelope['dataset']), name)
            self.assertEqual(envelope['signal_hash'], expected, name)

    def test_rule_projection_matches_golden_exactly(self):
        data = golden()
        plan = json.loads((FIXTURES / data['analysis_fixture']).read_text(encoding='utf-8'))
        result = calculate(plan)
        projection = data['projection']
        self.assertEqual(result['effective_hash'], projection['effective_hash'])
        self.assertEqual(result['signal_hash'], projection['signal_hash'])
        self.assertEqual(result['analysis_quality'], projection['analysis_quality'])
        self.assertEqual(result['rules'], projection['rules'])

    def test_signal_of_plan_fixture_ignores_provenance_churn(self):
        data = golden()
        plan = json.loads((FIXTURES / data['analysis_fixture']).read_text(encoding='utf-8'))
        base = calculate(plan)['signal_hash']
        for period in plan['periods']:
            for field in period['fields'].values():
                field['source_field'] = (field.get('source_field') or 'x') + '_V2'
            for item in period['plans'].values():
                item['evidence_id'] = 'changed:' + item['evidence_id']
        self.assertEqual(calculate(plan)['signal_hash'], base)
        self.assertEqual(calculate(plan)['signal_hash'], data['projection']['signal_hash'])


if __name__ == '__main__':
    unittest.main()
