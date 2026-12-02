"""Business-signal fingerprints: implementation churn must not mint versions."""
from __future__ import annotations

import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))
from finrun_data.errors import DataError
from finrun_data.history_model import effective_hash, signal_hash, validate_envelope
from finrun_tools.history import observation
from finrun_tools.history_metrics import calculate

from test_history_data import cn_envelope
from test_history_metrics import golden


class DatasetSignalTests(unittest.TestCase):
    def test_implementation_details_never_change_the_signal(self):
        env = cn_envelope()
        base_signal = signal_hash(env['dataset'])
        changed = copy.deepcopy(env['dataset'])
        changed['acquisition'] = {'akshare': '9.9.9'}
        changed['company']['name'] = '改名后的银行'
        for period in changed['periods']:
            for field in period['fields'].values():
                if field.get('source_label'):
                    field['source_label'] += '改名'
                if field.get('source_field'):
                    field['source_field'] += '_V2'
        self.assertEqual(signal_hash(changed), base_signal)
        self.assertNotEqual(effective_hash(changed), effective_hash(env['dataset']))

    def test_business_changes_flip_the_signal(self):
        env = cn_envelope()
        base = signal_hash(env['dataset'])
        def mutated(fn):
            value = copy.deepcopy(env['dataset'])
            fn(value)
            return value
        cases = {
            'value_revision': lambda d: d['periods'][0]['fields']['total_assets'].update(value_decimal='9007199254740993.02'),
            'value_becomes_missing': lambda d: d['periods'][0]['fields']['total_assets'].update(value_decimal=None, missing_reason='source_field_absent', source_ref=None, currency=None, source_field=None, source_label=None),
            'currency_change': lambda d: d['periods'][0]['fields']['total_assets'].update(currency='USD'),
            'period_start_change': lambda d: d['periods'][0]['fields']['total_assets'].update(period_start='2025-07-01'),
            'mapping_change': lambda d: d.update(mapping_version='sdk-native-seventeen.2'),
        }
        for name, fn in cases.items():
            self.assertNotEqual(signal_hash(mutated(fn)), base, name)
            self.assertNotEqual(effective_hash(mutated(fn)), effective_hash(env['dataset']), name)

    def test_finish_carries_signal_and_validation_accepts_both_forms(self):
        env = cn_envelope()
        self.assertEqual(env['signal_hash'], signal_hash(env['dataset']))
        validate_envelope(env)
        legacy = copy.deepcopy(env)
        del legacy['signal_hash']
        validate_envelope(legacy)
        corrupt = copy.deepcopy(env)
        corrupt['signal_hash'] = 'f' * 64
        with self.assertRaises(DataError):
            validate_envelope(corrupt)


class MetricsSignalTests(unittest.TestCase):
    def test_signal_is_stable_across_implementation_churn(self):
        base = calculate(golden())
        changed = copy.deepcopy(golden())
        for period in changed['periods']:
            for field in period['fields'].values():
                field['source_field'] = field['source_field'] + '_V2'
            for plan in period['plans'].values():
                plan['reason'] = 'display_only_note'
        out = calculate(changed)
        self.assertEqual(out['signal_hash'], base['signal_hash'])
        self.assertNotEqual(out['effective_hash'], base['effective_hash'])

    def test_signal_tracks_business_relevant_plan_changes(self):
        base = calculate(golden())
        changed = copy.deepcopy(golden())
        changed['periods'][0]['plans']['revenue']['state'] = 'unknown'
        self.assertNotEqual(calculate(changed)['signal_hash'], base['signal_hash'])
        changed = copy.deepcopy(golden())
        changed['periods'][0]['fields']['revenue']['value_decimal'] = '61'
        self.assertNotEqual(calculate(changed)['signal_hash'], base['signal_hash'])

    def test_display_only_observation_carries_signal(self):
        data = golden()
        data['eligibility'] = {'state': 'financial'}
        out = observation(data)
        self.assertTrue(out['signal_hash'])
        changed = copy.deepcopy(data)
        for period in changed['periods']:
            for field in period['fields'].values():
                field['source_field'] = field['source_field'] + '_V2'
        self.assertEqual(observation(changed)['signal_hash'], out['signal_hash'])
        changed = copy.deepcopy(data)
        changed['periods'][0]['fields']['revenue']['value_decimal'] = '61'
        self.assertNotEqual(observation(changed)['signal_hash'], out['signal_hash'])


if __name__ == '__main__':
    unittest.main()
