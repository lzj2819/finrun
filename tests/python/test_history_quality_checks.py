"""Advisory checks use exact amounts and only supported source scope."""
import base64
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))
from finrun_data.errors import DataError
from finrun_data.history_provider import normalize_cn
from finrun_data.history_quality import check_balance_sheet
from test_history_data import cn_envelope, record, END


def source_view(assets='100.01', liabilities='60', equity='40.01', consolidated=True):
    original = cn_envelope()
    context = copy.deepcopy(original['normalization_context'])
    records = copy.deepcopy(original['raw_responses'])
    row = json.loads(base64.b64decode(records[0]['body_base64']))['data'][0]
    row.update(TOTAL_ASSETS=assets, TOTAL_LIABILITIES=liabilities, TOTAL_EQUITY=equity)
    if consolidated:
        row['CONSOLIDATION'] = '合并'
    records[0] = record('balance_sheet', {'data': [row]})
    return normalize_cn(context['company'], [END], records, context)


class HistoryQualityTests(unittest.TestCase):
    def test_balanced_exact_and_unrounded_difference(self):
        value = check_balance_sheet(source_view())
        from jsonschema import Draft202012Validator
        schema = json.loads((Path(__file__).resolve().parents[2] / 'contracts/schemas/history-quality-checks.schema.json').read_text(encoding='utf-8'))
        Draft202012Validator(schema).validate(value)
        self.assertEqual(value['checks'][0]['state'], 'pass')
        value = check_balance_sheet(source_view(assets='9007199254740993.01', liabilities='9007199254740993', equity='0'))
        check = value['checks'][0]
        self.assertEqual((check['state'], check['reason'], check['delta']),
                         ('not_evaluable', 'difference_requires_precision_review', '0.01'))

    def test_missing_and_unproven_scope_are_not_passed(self):
        self.assertEqual(check_balance_sheet(source_view(consolidated=False))['checks'][0]['reason'], 'common_consolidated_scope_unproven')
        self.assertEqual(check_balance_sheet(source_view(equity=None))['checks'][0]['reason'], 'missing_input')

    def test_tampered_input_cannot_be_checked(self):
        value = source_view()
        value['dataset']['periods'][0]['fields']['total_assets']['value_decimal'] = '1000'
        with self.assertRaises(DataError):
            check_balance_sheet(value)


class QualityCLITests(unittest.IsolatedAsyncioTestCase):
    async def test_cli_writes_advisory_artifact_bound_to_frozen_data(self):
        from finrun_data.history_cli import run
        value = source_view()
        value['cache'] = {'state': 'controlled'}
        service = SimpleNamespace(run=AsyncMock(return_value=value))
        with tempfile.TemporaryDirectory() as directory:
            args = SimpleNamespace(list_versions=False, market='CN', code='600036', refresh=False,
                                   cached_version=None, output=Path(directory))
            with patch('finrun_data.history_cli.default_service', return_value=service), patch('builtins.print'):
                self.assertEqual(await run(args), 0)
            paths = list(Path(directory).glob('CN-600036/*/quality-checks.json'))
            self.assertEqual(len(paths), 1)
            result = json.loads(paths[0].read_text(encoding='utf-8'))
            self.assertEqual(result['history_input_hash'], value['input_hash'])
            self.assertEqual(result['checks'][0]['state'], 'pass')

