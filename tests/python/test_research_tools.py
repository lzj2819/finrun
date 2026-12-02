"""A1b frozen financial tools: numerical semantics, wire and replay boundaries."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))

from test_history_reports import inputs
from test_research_contracts import controlled
from finrun_tools.history import supplemental
from finrun_tools.history_metrics import calculate, digest, canonical
from finrun_tools.research import FrozenResearchData, ResearchToolError, REGISTRY, execute_request, MAX_INPUT_BYTES
from finrun_agent.research_tools import ResearchToolSession
from finrun_agent.research_validation import validate_findings, document_hash, ResearchContractError
from finrun_agent.research_prompts import build_node_request


def research_input():
    data = inputs()[0]
    data['metadata_hash'] = 'c' * 64
    data['company']['sector_template'] = 'controlled_nonfinancial'
    data['eligibility'].update(classification='controlled_nonfinancial', source_ref='a' * 64, source_field='controlled')
    return data


def frozen(data=None):
    data = research_input() if data is None else data
    return FrozenResearchData.create(data, snapshot_id='controlled-research-tool', input_hash=digest(data))


def arguments(*refs):
    return {'metric_refs': list(refs), 'period_ids': sorted({ref.split(':')[0] for ref in refs}, reverse=True)}


def request(name='analyze_cashflow_quality', refs=('2026-06-30:cashflow_profit_gap',), data=None):
    source = frozen(data)
    return {'schema_version': 'research-tool.2.0', 'tool_name': name, 'call_id': 'controlled-tool',
            'binding': source.binding, 'arguments': arguments(*refs), 'analysis_input': source.analysis_input}


def session_plan():
    data = research_input()
    session = ResearchToolSession.from_snapshot(data, snapshot_id='controlled-research-tool', input_hash=digest(data))
    _, plan, findings, _, _ = controlled()
    plan['binding'] = session.context.binding.model_dump(mode='json')
    findings['binding'] = copy.deepcopy(plan['binding'])
    findings['plan_hash'] = document_hash(plan)
    return session, plan, findings


class ResearchToolTests(unittest.TestCase):
    def assert_code(self, code, function, *args, **kwargs):
        with self.assertRaises(ResearchToolError) as caught:
            function(*args, **kwargs)
        self.assertEqual(str(caught.exception), code)

    def test_catalog_contains_only_twelve_periods_and_existing_twenty_plus_six(self):
        source = frozen()
        evidence = source.evidence()
        self.assertEqual(len(evidence['subjects']), 312)
        self.assertEqual({s['period_end'] for s in evidence['subjects'].values()}, set(source.analysis_input['display_periods']))
        self.assertEqual(set(REGISTRY), {'financial_context', 'compare_period_metrics', 'analyze_cashflow_quality', 'analyze_debt_liquidity'})
        self.assertNotIn('2022-12-31:revenue_ttm', evidence['subjects'])

    def test_base_metrics_and_latest_supplemental_match_existing_values(self):
        data = research_input()
        evidence = frozen(data).evidence()['subjects']
        for row in calculate(data)['periods']:
            for name, metric in row['metrics'].items():
                subject = evidence[row['period_end'] + ':' + name]
                self.assertEqual(subject['value_decimal'], metric['value_decimal'])
                self.assertEqual(subject['evidence_ids'], [metric['evidence_id']])
        for name in ('history_cashflow_analysis', 'history_debt_analysis'):
            for field, metric in supplemental(data, name)['metrics'].items():
                subject = evidence['2026-06-30:' + field]
                self.assertEqual(subject['value_decimal'], metric['value_decimal'])
                self.assertEqual(subject['evidence_ids'], [metric['evidence_id']])

    def test_older_period_cashflow_gap_and_debt_fields_are_not_latest_values(self):
        source = frozen()
        result = source.execute('analyze_cashflow_quality', arguments('2026-06-30:cashflow_profit_gap', '2025-06-30:cashflow_profit_gap'))
        self.assertEqual(result['metrics']['2026-06-30:cashflow_profit_gap']['value_decimal'], '-15')
        self.assertEqual(result['metrics']['2025-06-30:cashflow_profit_gap']['value_decimal'], '10')
        result = source.execute('analyze_debt_liquidity', arguments('2026-06-30:total_liabilities', '2025-06-30:total_liabilities'))
        self.assertEqual([v['value_decimal'] for v in result['metrics'].values()], ['10', '150'])

    def test_financial_context_projects_actual_ttm_dependencies_not_all_facts(self):
        result = frozen().execute('financial_context', arguments('2026-06-30:revenue_ttm'))
        self.assertEqual(len(result['fields']), 3)
        self.assertEqual({v['period_end'] for v in result['fields'].values()}, {'2026-06-30', '2025-12-31', '2025-06-30'})
        self.assertEqual({v['field'] for v in result['fields'].values()}, {'revenue'})
        self.assertEqual(result['metrics']['2026-06-30:revenue_ttm']['value_decimal'], '120')
        self.assertNotIn('raw_responses', json.dumps(result))

    def test_native_currency_is_preserved_for_all_three_controlled_markets(self):
        for market, mapping, currency in [('CN', 'sdk-native-seventeen.1', 'CNY'), ('HK', 'hk-total-revenue.2', 'USD'), ('US', 'sdk-native-seventeen.1', 'USD')]:
            data = research_input()
            data['company']['market'] = market
            data['mapping_version'] = mapping
            for period in data['periods']:
                for fact in period['fields'].values():
                    fact['currency'] = currency
            result = frozen(data).execute('financial_context', arguments('2026-06-30:revenue_ttm'))
            with self.subTest(market=market):
                self.assertEqual(result['snapshot_context']['company']['market'], market)
                self.assertEqual(result['metrics']['2026-06-30:revenue_ttm']['currency'], currency)
                self.assertEqual(result['metrics']['2026-06-30:revenue_ttm']['value_decimal'], '120')

    def test_missing_consolidated_profit_does_not_use_parent_profit_or_zero(self):
        data = research_input()
        data['periods'][0]['fields']['net_profit'].update(value_decimal=None, missing_reason='absent')
        result = frozen(data).execute('analyze_cashflow_quality', arguments('2026-06-30:cashflow_profit_gap'))
        metric = result['metrics']['2026-06-30:cashflow_profit_gap']
        self.assertIsNone(metric['value_decimal'])
        self.assertEqual(metric['state'], 'unknown')
        self.assertEqual({f['field'] for f in result['fields'].values()}, {'net_profit', 'operating_cash_flow'})

    def test_mismatched_currency_or_scope_keeps_cashflow_relationship_unknown(self):
        for field, value in [('currency', 'USD'), ('scope', 'parent_only')]:
            data = research_input()
            target = data['periods'][0]['fields']['net_profit'] if field == 'currency' else data['periods'][0]['plans']['net_profit']
            target[field] = value
            result = frozen(data).execute('analyze_cashflow_quality', arguments('2026-06-30:cashflow_profit_gap'))
            self.assertEqual(result['metrics']['2026-06-30:cashflow_profit_gap']['state'], 'unknown')

    def test_large_decimal_gap_is_exact_without_default_context_rounding(self):
        data = research_input()
        data['periods'][0]['fields']['operating_cash_flow']['value_decimal'] = '9' * 100
        data['periods'][0]['fields']['net_profit']['value_decimal'] = '1'
        result = frozen(data).execute('analyze_cashflow_quality', arguments('2026-06-30:cashflow_profit_gap'))
        self.assertEqual(result['metrics']['2026-06-30:cashflow_profit_gap']['value_decimal'], '9' * 99 + '8')
        # Derived TTM may legitimately need more characters than a raw amount.
        session = ResearchToolSession.from_snapshot(data, snapshot_id='large-controlled', input_hash=digest(data))
        self.assertGreater(len(session.context.subjects['2026-06-30:operating_cash_flow_ttm'].value_decimal), 100)

    def test_debt_amounts_remain_separate_and_missing_is_unknown(self):
        data = research_input()
        data['periods'][0]['fields']['monetary_funds'].update(value_decimal=None, missing_reason='absent')
        refs = ['2026-06-30:' + name for name in ('total_liabilities', 'short_term_borrowings', 'long_term_borrowings', 'noncurrent_liabilities_due_one_year', 'monetary_funds')]
        result = frozen(data).execute('analyze_debt_liquidity', arguments(*refs))
        self.assertEqual(len(result['metrics']), 5)
        self.assertIsNone(result['metrics'][refs[-1]]['value_decimal'])
        self.assertEqual(result['data_state'], 'partial')
        self.assertNotIn('total_debt', json.dumps(result))

    def test_comparison_is_per_metric_and_same_stage(self):
        result = frozen().execute('compare_period_metrics', arguments('2026-06-30:net_margin', '2025-06-30:net_margin'))
        self.assertEqual(result['comparison_groups'][0]['state'], 'comparable')
        self.assertEqual(result['fields'], {})
        self.assertNotIn('delta', result['comparison_groups'][0])
        result = frozen().execute('compare_period_metrics', arguments('2026-06-30:net_margin', '2025-12-31:net_margin'))
        self.assertEqual(result['comparison_groups'][0]['reason'], 'different_fiscal_stage')

    def test_ttm_and_instant_balances_can_compare_across_stages_without_new_formula(self):
        for metric in ('revenue_ttm', 'total_liabilities'):
            result = frozen().execute('compare_period_metrics', arguments('2026-06-30:' + metric, '2025-12-31:' + metric))
            self.assertEqual(result['comparison_groups'][0]['state'], 'comparable')

    def test_comparison_rejects_definition_currency_scope_and_calendar_mismatch(self):
        for key, value in [('definition', 'other_definition'), ('currency', 'USD'), ('scope', 'parent_only'), ('calendar', 'changed_fiscal_regime')]:
            data = research_input()
            for period in data['periods']:
                if period['period_end'] == '2025-06-30':
                    if key == 'currency':
                        for field in ('net_profit', 'revenue'):
                            period['fields'][field][key] = value
                    else:
                        for field in ('net_profit', 'revenue'):
                            period['plans'][field][key] = value
            result = frozen(data).execute('compare_period_metrics', arguments('2026-06-30:net_margin', '2025-06-30:net_margin'))
            with self.subTest(key=key):
                self.assertEqual(result['comparison_groups'][0]['state'], 'incomparable')

    def test_missing_metric_prevents_comparison_but_single_period_is_explicit(self):
        data = research_input()
        data['periods'][0]['fields']['current_liabilities']['value_decimal'] = '0'
        result = frozen(data).execute('compare_period_metrics', arguments('2026-06-30:current_ratio', '2025-06-30:current_ratio'))
        self.assertEqual(result['comparison_groups'][0]['state'], 'unknown')
        result = frozen().execute('compare_period_metrics', arguments('2026-06-30:current_ratio'))
        self.assertEqual(result['comparison_groups'][0]['state'], 'single_period')

    def test_legacy_hk_unverified_total_stays_unknown_without_blocking_debt(self):
        data = research_input()
        data['company']['market'] = 'HK'
        for period in data['periods']:
            period['plans']['revenue'].update(state='unknown', reason='total_revenue_unconfirmed')
        source = frozen(data)
        result = source.execute('financial_context', arguments('2026-06-30:revenue_ttm'))
        self.assertIsNone(result['metrics']['2026-06-30:revenue_ttm']['value_decimal'])
        self.assertTrue(all(field['value_decimal'] is None for field in result['fields'].values()))
        result = source.execute('analyze_debt_liquidity', arguments('2026-06-30:debt_ratio'))
        self.assertEqual(result['metrics']['2026-06-30:debt_ratio']['value_decimal'], '0.75')
        data['periods'][0]['plans']['revenue']['state'] = 'verified'
        self.assert_code('RESEARCH_TOOL_LEGACY_REVENUE_CONTEXT', frozen, data)

    def test_snapshot_hash_display_only_and_mutation_boundaries(self):
        data = research_input()
        source = frozen(data)
        data['periods'][0]['fields']['net_profit']['value_decimal'] = '999'
        self.assertEqual(source.execute('analyze_cashflow_quality', arguments('2026-06-30:cashflow_profit_gap'))['metrics']['2026-06-30:cashflow_profit_gap']['value_decimal'], '-15')
        self.assert_code('RESEARCH_TOOL_INPUT_HASH', FrozenResearchData.create, data, snapshot_id='controlled', input_hash=source.binding['input_hash'])
        for state in ('financial', 'unconfirmed'):
            value = research_input()
            value['eligibility']['state'] = state
            self.assert_code('RESEARCH_TOOL_DISPLAY_ONLY', frozen, value)

    def test_corrupt_numeric_period_and_duplicate_field_evidence_rejected(self):
        for mutation in ('float', 'bool', 'period', 'duplicate_evidence'):
            data = research_input()
            if mutation in ('float', 'bool'):
                data['periods'][0]['fields']['net_profit']['value_decimal'] = 1.5 if mutation == 'float' else True
            elif mutation == 'period':
                data['periods'][0]['fields']['net_profit']['period_end'] = '2020-01-01'
            else:
                data['periods'][0]['plans']['net_profit']['evidence_id'] = data['periods'][0]['plans']['revenue']['evidence_id']
            with self.subTest(mutation=mutation), self.assertRaises(ResearchToolError):
                frozen(data)

    def test_arguments_reject_extra_authority_execution_paths_unknown_and_duplicate(self):
        source = frozen()
        base = arguments('2026-06-30:cashflow_profit_gap')
        for key, value in [('owner', 'other'), ('sql', 'SELECT 1'), ('url', 'https://example.invalid'), ('snapshot_id', 'other')]:
            candidate = {**base, key: value}
            self.assert_code('RESEARCH_TOOL_ARGUMENTS', source.execute, 'financial_context', candidate)
        for name in ('shell', 'python', '../financial_context'):
            self.assert_code('RESEARCH_TOOL_UNKNOWN', source.execute, name, base)
        for args in ({'period_ids': [], 'metric_refs': []}, arguments('2026-06-30:invented'), arguments('2022-12-31:revenue_ttm')):
            with self.assertRaises(ResearchToolError):
                source.execute('financial_context', args)
        candidate = arguments('2026-06-30:cashflow_profit_gap')
        candidate['metric_refs'] *= 2
        self.assert_code('RESEARCH_TOOL_ARGUMENTS', source.execute, 'financial_context', candidate)
        candidate = arguments('2026-06-30:cashflow_profit_gap')
        candidate['period_ids'] = ['2025-06-30']
        self.assert_code('RESEARCH_TOOL_PERIOD_MISMATCH', source.execute, 'financial_context', candidate)

    def test_task_scope_prevents_cashflow_tool_from_accepting_debt_metric(self):
        source = frozen()
        self.assert_code('RESEARCH_TOOL_METRIC_SCOPE', source.execute, 'analyze_cashflow_quality', arguments('2026-06-30:debt_ratio'))
        self.assert_code('RESEARCH_TOOL_METRIC_SCOPE', source.execute, 'analyze_debt_liquidity', arguments('2026-06-30:cashflow_profit_gap'))

    def test_calculation_has_no_network_process_or_model_dependency(self):
        source = frozen()
        with patch('socket.socket', side_effect=AssertionError('network forbidden')), patch('subprocess.Popen', side_effect=AssertionError('process forbidden')):
            result = source.execute('analyze_cashflow_quality', arguments('2026-06-30:cashflow_profit_gap'))
        self.assertEqual(result['metrics']['2026-06-30:cashflow_profit_gap']['value_decimal'], '-15')

    def test_result_is_deterministic_and_returned_mutation_cannot_change_next_call(self):
        wire = request()
        before = execute_request(wire['tool_name'], wire)
        changed = copy.deepcopy(before)
        changed['result']['metrics'].clear()
        self.assertEqual(before, execute_request(wire['tool_name'], wire))
        self.assertEqual(before['tool_result_ref'], digest({k: v for k, v in before.items() if k != 'tool_result_ref'}))


class ResearchToolSessionTests(unittest.TestCase):
    def test_registry_descriptions_are_snapshot_scoped_and_cannot_mutate_permissions(self):
        session, _, _ = session_plan()
        descriptions = session.registry_description()
        self.assertEqual({item['name'] for item in descriptions}, set(REGISTRY))
        self.assertEqual(len(descriptions[0]['argument_schema']['properties']['period_ids']['items']['enum']), 12)
        descriptions[0]['argument_schema']['properties']['period_ids']['items']['enum'].append('1900-01-01')
        self.assertNotIn('1900-01-01', session.registry_description()[0]['argument_schema']['properties']['period_ids']['items']['enum'])
        self.assertEqual(next(item for item in session.registry_description() if item['name'] == 'analyze_debt_liquidity')['metric_names'], sorted(REGISTRY['analyze_debt_liquidity'].metric_names))

    def test_planner_receives_actual_registry_and_bounded_full_catalog(self):
        session, _, _ = session_plan()
        request_value = build_node_request('planner', model='controlled', context=session.context, tool_session=session)
        text = request_value['messages'][1]['content']
        data = json.loads(text.split('INPUT_DATA\n', 1)[1].split('\nOUTPUT_SCHEMA\n', 1)[0])
        self.assertEqual(data['tool_registry'], session.registry_description())
        self.assertEqual(len(data['metric_catalog']), 312)
        self.assertLessEqual(len(canonical(request_value)), 128 << 10)

    def test_analyst_and_reviewer_receive_only_replayed_selected_tool_evidence(self):
        session, plan, findings = session_plan()
        _, _, _, review, _ = controlled()
        review.update(binding=session.context.binding.model_dump(mode='json'), findings_hash=document_hash(findings))
        responses = [execute_request(item['tool_name'], item) for item in session.prepare_requests(plan)]
        for node in ('analyst', 'reviewer'):
            req = build_node_request(node, model='controlled', context=session.context, plan=plan,
                                     findings=findings, review=review, tool_session=session, tool_results=responses)
            data = json.loads(req['messages'][1]['content'].split('INPUT_DATA\n', 1)[1].split('\nOUTPUT_SCHEMA\n', 1)[0])
            self.assertEqual(set(data['tool_results']), {'cashflow-tool'})
            self.assertNotIn('analysis_input', data['tool_results']['cashflow-tool'])
            self.assertEqual(data['tool_results']['cashflow-tool']['tool_result_ref'], responses[0]['tool_result_ref'])

    def test_request_constructor_requires_results_session_and_matching_context(self):
        session, plan, _ = session_plan()
        with self.assertRaises(ResearchContractError) as caught:
            build_node_request('analyst', model='controlled', context=session.context, plan=plan, tool_session=session)
        self.assertEqual(caught.exception.code, 'RESEARCH_TOOL_RESULTS_REQUIRED')
        with self.assertRaises(ResearchContractError):
            build_node_request('planner', model='controlled', context=session.context, tool_results=[])
        other_data = research_input()
        other_data['observed_at'] = '2026-10-21T00:00:00Z'
        other = ResearchToolSession.from_snapshot(other_data, snapshot_id='other-run', input_hash=digest(other_data))
        with self.assertRaises(ResearchContractError) as caught:
            build_node_request('planner', model='controlled', context=other.context, tool_session=session)
        self.assertEqual(caught.exception.code, 'RESEARCH_TOOL_CONTEXT_MISMATCH')

    def test_forged_results_cannot_enter_node_request(self):
        session, plan, _ = session_plan()
        responses = [execute_request(item['tool_name'], item) for item in session.prepare_requests(plan)]
        responses[0]['result']['data_state'] = 'invented'
        with self.assertRaises(ResearchToolError):
            build_node_request('analyst', model='controlled', context=session.context, plan=plan,
                               tool_session=session, tool_results=responses)

    def test_preparation_does_not_execute_and_results_feed_validated_findings(self):
        session, plan, findings = session_plan()
        with patch.object(FrozenResearchData, 'execute', side_effect=AssertionError('preparation is pure')):
            prepared = session.prepare_requests(plan)
        responses = [execute_request(item['tool_name'], item) for item in prepared]
        checked = session.validate_results(plan, responses)
        self.assertEqual(set(checked), {'cashflow-tool'})
        validate_findings(findings, session.context, plan)
        build_node_request('analyst', model='controlled', context=session.context, plan=plan)

    def test_new_gap_and_debt_references_are_available_before_planning(self):
        session, plan, findings = session_plan()
        ref = '2025-06-30:cashflow_profit_gap'
        plan['questions'][0]['required_metric_refs'] = [ref]
        plan['tool_intents'][0].update(metric_refs=[ref], period_ids=['2025-06-30'])
        findings['plan_hash'] = document_hash(plan)
        findings['facts'][0].update(metric_refs=[ref], evidence_refs=list(session.context.subjects[ref].evidence_refs))
        findings['verification_questions'][0]['related_metric_refs'] = [ref]
        self.assertEqual(len(session.prepare_requests(plan)), 1)
        validate_findings(findings, session.context, plan)
        self.assertEqual(len(session.context.subjects), 312)

    def test_entire_plan_scope_is_validated_before_any_request_is_returned(self):
        session, plan, _ = session_plan()
        plan['questions'][0]['required_metric_refs'].append('2026-06-30:debt_ratio')
        other = copy.deepcopy(plan['tool_intents'][0])
        other.update(intent_id='invalid-extra-tool', metric_refs=['2026-06-30:debt_ratio'])
        plan['tool_intents'].append(other)
        with self.assertRaises(ResearchToolError) as caught:
            session.prepare_requests(plan)
        self.assertEqual(str(caught.exception), 'RESEARCH_TOOL_METRIC_SCOPE')

    def test_result_tamper_even_rehashed_or_another_run_is_rejected(self):
        session, plan, _ = session_plan()
        prepared = session.prepare_requests(plan)[0]
        original = execute_request(prepared['tool_name'], prepared)
        for change in ('value', 'binding', 'arguments_hash'):
            response = copy.deepcopy(original)
            if change == 'value':
                next(iter(response['result']['metrics'].values()))['value_decimal'] = '999'
            elif change == 'binding':
                response['binding']['snapshot_id'] = 'another-run'
            else:
                response['arguments_hash'] = 'f' * 64
            response['tool_result_ref'] = digest({k: v for k, v in response.items() if k != 'tool_result_ref'})
            with self.subTest(change=change), self.assertRaises(ResearchToolError):
                session.validate_results(plan, [response])

    def test_missing_extra_duplicate_or_error_results_are_not_silently_used(self):
        session, plan, _ = session_plan()
        wire = session.prepare_requests(plan)[0]
        response = execute_request(wire['tool_name'], wire)
        for responses in ([], [response, response], [{**response, 'call_id': 'invented'}], [{'call_id': 'cashflow-tool', 'status': 'error'}]):
            with self.assertRaises(ResearchToolError):
                session.validate_results(plan, responses)
        plan['tool_intents'] = []
        self.assertEqual(session.validate_results(plan, []), {})


class ResearchToolWireTests(unittest.TestCase):
    def invoke(self, wire, name='analyze_cashflow_quality', *, raw=None):
        env = {**os.environ, 'PYTHONPATH': str(ROOT / 'python')}
        return subprocess.run([sys.executable, '-S', '-m', 'finrun_tools.research', name], cwd=ROOT, env=env,
                              input=canonical(wire) + b'\n' if raw is None else raw, capture_output=True, timeout=10)

    def test_real_cli_runs_without_site_packages_and_matches_registered_calculation(self):
        wire = request()
        process = self.invoke(wire)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(json.loads(process.stdout), execute_request(wire['tool_name'], wire))

    def test_cli_rejects_multiple_frames_duplicate_keys_and_unknown_entrypoint(self):
        raw_cases = [b'{}\n{}\n', b'{"schema_version":1,"schema_version":2}\n', b'{"secret":"do-not-echo"}\n', b'{}']
        for raw in raw_cases:
            process = self.invoke({}, raw=raw)
            self.assertEqual(process.returncode, 2)
            self.assertEqual(json.loads(process.stdout)['status'], 'error')
            self.assertNotIn(b'do-not-echo', process.stdout)
        process = self.invoke({}, name='shell & echo do-not-execute')
        self.assertEqual(process.returncode, 2)
        self.assertNotIn(b'do-not-execute', process.stdout)

    def test_request_identity_hash_and_frame_limit_are_enforced(self):
        wire = request()
        wire['binding']['input_hash'] = 'f' * 64
        self.assertEqual(json.loads(self.invoke(wire).stdout)['error']['code'], 'RESEARCH_TOOL_INPUT_HASH')
        wire = request()
        wire['tool_name'] = 'analyze_debt_liquidity'
        self.assertEqual(json.loads(self.invoke(wire).stdout)['error']['code'], 'RESEARCH_TOOL_REQUEST')
        process = self.invoke({}, raw=b'x' * MAX_INPUT_BYTES + b'\n')
        self.assertEqual(json.loads(process.stdout)['error']['code'], 'RESEARCH_TOOL_FRAME')

    def test_oversized_source_context_does_not_escape_output_limit(self):
        data = research_input()
        data['company']['name'] = 'x' * (70 << 10)
        wire = request(data=data)
        process = self.invoke(wire)
        self.assertEqual(process.returncode, 2)
        self.assertEqual(json.loads(process.stdout)['error']['code'], 'RESEARCH_TOOL_OUTPUT_LIMIT')
        self.assertLess(len(process.stdout), 1024)

    def test_shared_schemas_validate_four_tools_and_error_response(self):
        from jsonschema import Draft202012Validator
        from referencing import Registry, Resource
        schemas = [json.loads(p.read_text(encoding='utf-8')) for p in (ROOT / 'contracts/schemas').glob('*.json')]
        registry = Registry().with_resources((schema['$id'], Resource.from_contents(schema)) for schema in schemas if '$id' in schema)
        by_name = {schema['$id'].rsplit('/', 1)[-1]: schema for schema in schemas if '$id' in schema}
        request_validator = Draft202012Validator(by_name['research-tool-request.schema.json'], registry=registry)
        response_validator = Draft202012Validator(by_name['research-tool-response.schema.json'], registry=registry)
        for name, refs in [('financial_context', ('2026-06-30:revenue_ttm',)),
                           ('compare_period_metrics', ('2026-06-30:net_margin', '2025-06-30:net_margin')),
                           ('analyze_cashflow_quality', ('2026-06-30:cashflow_profit_gap',)),
                           ('analyze_debt_liquidity', ('2026-06-30:monetary_funds',))]:
            with self.subTest(tool=name):
                wire = request(name, refs)
                request_validator.validate(wire)
                response_validator.validate(execute_request(name, wire))
        response_validator.validate(json.loads(self.invoke({}, raw=b'{}\n').stdout))
        stored_request = json.loads((ROOT / 'contracts/fixtures/research-tool-request-synthetic.json').read_text(encoding='utf-8'))
        stored_response = json.loads((ROOT / 'contracts/fixtures/research-tool-response-synthetic.json').read_text(encoding='utf-8'))
        request_validator.validate(stored_request)
        response_validator.validate(stored_response)
        self.assertEqual(stored_response, execute_request(stored_request['tool_name'], stored_request))


if __name__ == '__main__':
    unittest.main()
