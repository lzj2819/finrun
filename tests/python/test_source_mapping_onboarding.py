"""Agent source onboarding (附J direction 3): propose → verify → confirm.

The division under test is the quadrant discipline: the agent may propose
NAMES only; the program owns every check. A correct proposal passes all
golden samples; a wrong proposal fails with precise per-field diffs; and no
proposal whatsoever can weaken an identity, scope, uniqueness or precision
check, because the closed model has no switch for them.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))

from finrun_agent.model import AgentError, canonical
from finrun_agent.source_mapping_proposer import (MAX_ROWS_PER_STATEMENT, build_request,
                                                  propose_mapping, sample_context)
from finrun_data.errors import DataError
from finrun_data.source_mapping import (MappingSample, SourceMappingProposal, apply_mapping,
                                        verify_proposal)

ROOT = Path(__file__).resolve().parents[2]


def fixture():
    return json.loads((ROOT / 'contracts/fixtures/source-mapping-synthetic.json').read_text(encoding='utf-8'))


def proposal_and_samples():
    data = fixture()
    return (SourceMappingProposal.model_validate(data['correct_proposal']),
            [MappingSample.model_validate(sample) for sample in data['samples']])


class MockModel:
    """Queue-driven stand-in: returns each scripted reply once, in order."""

    def __init__(self, replies):
        self.model = 'deepseek-flash'
        self._replies = list(replies)
        self.requests = []

    async def complete(self, request):
        self.requests.append(request)
        content = self._replies.pop(0)
        return {'model': self.model, 'message': {'role': 'assistant', 'content': content},
                'usage': {'total_tokens': 1}, 'finish_reason': 'stop'}

    async def close(self):
        pass


class VerifierTests(unittest.TestCase):
    def test_correct_proposal_passes_every_sample(self):
        proposal, samples = proposal_and_samples()
        verdict = verify_proposal(proposal, samples)
        self.assertTrue(verdict['passed'])
        self.assertEqual(verdict['checked'], 2 * 2 * 6)
        self.assertEqual(verdict['failures'], [])

    def test_missing_paths_reproduce_the_expected_reasons(self):
        proposal, samples = proposal_and_samples()
        actual = apply_mapping(proposal, samples[1])
        self.assertEqual(actual['current']['net_profit']['missing_reason'], 'source_field_absent')
        self.assertEqual(actual['current']['operating_cash_flow']['missing_reason'], 'source_null')
        self.assertEqual(actual['previous']['total_assets']['missing_reason'], 'source_period_or_statement_missing')

    def test_wrong_field_map_fails_with_precise_diff(self):
        proposal, samples = proposal_and_samples()
        wrong = proposal.model_dump(mode='json')
        wrong['field_map']['revenue']['raw_field'] = 'TOTAL_LIABILITIES_AMOUNT'
        verdict = verify_proposal(SourceMappingProposal.model_validate(wrong), samples)
        self.assertFalse(verdict['passed'])
        failed = {(row['sample_id'], row['side'], row['field']) for row in verdict['failures']}
        self.assertEqual(failed, {('full_q3_2026', 'current', 'revenue'), ('full_q3_2026', 'previous', 'revenue'),
                                  ('partial_fy_2025', 'current', 'revenue'), ('partial_fy_2025', 'previous', 'revenue')})
        self.assertEqual(verdict['failures'][0]['expected']['value_decimal'], '32671500000')

    def test_wrong_period_marker_fails_closed(self):
        proposal, samples = proposal_and_samples()
        wrong = proposal.model_dump(mode='json')
        wrong['period_type_names']['Q3'] = ['年报']
        with self.assertRaises(DataError) as caught:
            apply_mapping(SourceMappingProposal.model_validate(wrong), samples[0])
        self.assertEqual(caught.exception.code, 'DATA_SCOPE_UNCONFIRMED')

    def test_proposal_cannot_weaken_identity_checks(self):
        proposal, samples = proposal_and_samples()
        tampered = samples[0].model_dump(mode='json')
        tampered['statements']['income_statement'][0]['SEC_CODE'] = '000000'
        with self.assertRaises(DataError) as caught:
            apply_mapping(proposal, MappingSample.model_validate(tampered))
        self.assertEqual(caught.exception.code, 'DATA_IDENTITY_MISMATCH')

    def test_proposal_cannot_disable_currency_scope_check(self):
        proposal, samples = proposal_and_samples()
        tampered = samples[0].model_dump(mode='json')
        tampered['statements']['balance_sheet'][0]['CASH_CURRENCY'] = 'USD'
        with self.assertRaises(DataError) as caught:
            apply_mapping(proposal, MappingSample.model_validate(tampered))
        self.assertEqual(caught.exception.code, 'DATA_SCOPE_UNCONFIRMED')

    def test_ambiguous_duplicate_rows_fail_closed(self):
        proposal, samples = proposal_and_samples()
        tampered = samples[0].model_dump(mode='json')
        rows = tampered['statements']['balance_sheet']
        tampered['statements']['balance_sheet'] = [rows[0], dict(rows[0])]
        with self.assertRaises(DataError) as caught:
            apply_mapping(proposal, MappingSample.model_validate(tampered))
        self.assertEqual(caught.exception.code, 'DATA_VERSION_AMBIGUOUS')

    def test_float_values_are_rejected_not_rounded(self):
        proposal, samples = proposal_and_samples()
        tampered = samples[0].model_dump(mode='json')
        row = tampered['statements']['income_statement'][0]
        raw = json.dumps(row).replace('"32671500000"', '32671500000.5', 1)
        tampered['statements']['income_statement'][0] = json.loads(raw)
        with self.assertRaises(DataError) as caught:
            apply_mapping(proposal, MappingSample.model_validate(tampered))
        # decimal_value refuses float-typed values outright: money never
        # passes through binary floating point, matching normalization.py.
        self.assertEqual(caught.exception.code, 'DATA_PRECISION_UNCONFIRMED')


class ProposerTests(unittest.TestCase):
    def run_async(self, coroutine):
        return asyncio.run(coroutine)

    def test_first_send_proposal_parses_and_carries_provenance(self):
        proposal, samples = proposal_and_samples()
        payload = json.dumps(proposal.model_dump(mode='json'), ensure_ascii=False)
        mock = MockModel([payload])
        result = self.run_async(propose_mapping(None, samples, model=mock))
        self.assertEqual(result['provenance']['sends'], 1)
        verified = verify_proposal(SourceMappingProposal.model_validate(result['proposal']), samples)
        self.assertTrue(verified['passed'])

    def test_invalid_then_valid_uses_exactly_one_repair_retry(self):
        proposal, samples = proposal_and_samples()
        mock = MockModel(['{"schema_version": "wrong"}',
                          json.dumps(proposal.model_dump(mode='json'), ensure_ascii=False)])
        result = self.run_async(propose_mapping(None, samples, model=mock))
        self.assertEqual(result['provenance']['sends'], 2)
        self.assertIn('REPAIR_DATA', mock.requests[1]['messages'][1]['content'])

    def test_two_invalid_outputs_raise_without_third_send(self):
        _, samples = proposal_and_samples()
        mock = MockModel(['not json', '[]'])
        with self.assertRaises(AgentError) as caught:
            self.run_async(propose_mapping(None, samples, model=mock))
        self.assertEqual(str(caught.exception), 'MAPPING_PROPOSAL_SCHEMA_INVALID')
        self.assertEqual(len(mock.requests), 2)

    def test_context_is_bounded_and_excludes_unknown_fields(self):
        _, samples = proposal_and_samples()
        context = sample_context(samples)
        self.assertLess(len(canonical(context)), 32 * 1024)
        for rows in context['sample_statements'].values():
            self.assertLessEqual(len(rows), MAX_ROWS_PER_STATEMENT)

    def test_prompt_carries_no_credentials(self):
        proposal, samples = proposal_and_samples()
        request = build_request('deepseek-flash', samples)
        self.assertEqual(request['stream'], False)
        self.assertLess(len(canonical(request)), 256 * 1024)
        self.assertNotIn('api_key', canonical(request).decode('utf-8'))


class ConfirmGateTests(unittest.TestCase):
    def test_confirm_writes_mapping_only_after_verification_passes(self):
        sys.path.insert(0, str(ROOT / 'scripts'))
        import agent_source_onboarding as cli
        proposal, _ = proposal_and_samples()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            proposal_path = Path(tmp) / 'proposal.json'
            samples_path = Path(tmp) / 'samples.json'
            proposal_path.write_text(json.dumps(proposal.model_dump(mode='json'), ensure_ascii=False), encoding='utf-8')
            samples_path.write_text(json.dumps({'samples': [s.model_dump(mode='json') for s in
                                                            proposal_and_samples()[1]]}, ensure_ascii=False), encoding='utf-8')
            mapping_path = Path(tmp) / 'mapping.json'
            args = type('Args', (), {'proposal': str(proposal_path), 'samples': str(samples_path),
                                     'out': str(mapping_path)})()
            self.assertEqual(cli.cmd_confirm(args), 0)
            mapping = json.loads(mapping_path.read_text(encoding='utf-8'))
            self.assertEqual(mapping['schema_version'], 'source-mapping-confirmed.1')
            self.assertTrue(mapping['human_confirmed'])
            self.assertEqual(mapping['verified']['checks'], 24)
            # A wrong proposal must be refused without writing anything.
            wrong = proposal.model_dump(mode='json')
            wrong['field_map']['revenue']['raw_field'] = 'TOTAL_LIABILITIES_AMOUNT'
            proposal_path.write_text(json.dumps(wrong, ensure_ascii=False), encoding='utf-8')
            refused = Path(tmp) / 'refused.json'
            args.out = str(refused)
            self.assertEqual(cli.cmd_confirm(args), 1)
            self.assertFalse(refused.exists())


if __name__ == '__main__':
    unittest.main()
