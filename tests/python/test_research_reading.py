"""Meaningful report regressions: selection, periods, unknown, provenance and export."""
from archive_support import require_archive
import asyncio
import copy
import io
import json
from pathlib import Path
import sys
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/'python'), str(ROOT/'scripts')]
from build_research28_fixtures import build, FROZEN
from finrun_agent.model import AgentError
from finrun_agent.research_v28.compiler import compile_findings
from finrun_agent.research_v28.validation import compile_plan
from finrun_agent.research_v28.feedback import ContractError
from finrun_agent.research_v28.profile import controlled_plan
from finrun_agent.research_v28.relations import relation_scope
from finrun_agent.research_v28.catalog import catalog_for
from finrun_agent.research_v28.semantics import semantic_catalog
from finrun_agent.research_v28.reading import build_reading
from finrun_agent.research_v28.formatting import format_fact
from finrun_agent.research_v28.reviewer import verify_revision_changed
from finrun_agent.research_v28.markdown import bundle, reading_markdown, validate_export_size


class ReadingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixtures = {m: asyncio.run(build(m)) for m in ('CN', 'HK', 'US')}

    def test_oversized_exports_stop_before_publication_without_truncation(self):
        report = self.fixtures['CN'][6]['report']
        with self.assertRaises(AgentError) as error:
            validate_export_size(report, '财' * (2 << 20))
        self.assertEqual(error.exception.code, 'RESEARCH_EFFECT_LIMIT')
        changed = copy.deepcopy(report)
        changed['oversized_fixture'] = 'x' * (4 << 20)
        with self.assertRaises(AgentError):
            validate_export_size(changed, self.fixtures['CN'][6]['markdown'])
        self.assertNotIn('oversized_fixture', report)

    def test_three_market_reports_cover_every_selected_atom(self):
        for market, (_, _, _, findings, _, _, result, _) in self.fixtures.items():
            with self.subTest(market=market):
                report, reading = result['report'], result['report']['reading']
                self.assertEqual(len(findings.facts), 28)
                self.assertEqual(set(reading['coverage_map']), {s['statement_id'] for s in findings.statements})
                self.assertEqual(reading['coverage'], findings.coverage)
                self.assertIn('受控模拟模型', result['markdown'])
                self.assertLessEqual(len(reading['charts']), 2)
                self.assertEqual(report['quality'], 'partial')

    def test_required_slots_cannot_be_omitted_or_replaced_by_definitions(self):
        session = self.fixtures['CN'][0]
        value = controlled_plan(session)
        value['questions'].pop(0)
        with self.assertRaises(ContractError) as error: compile_plan(value, session)
        self.assertEqual(error.exception.code, 'RESEARCH_PROFILE_INCOMPLETE')
        value = controlled_plan(session); value['questions'][0]['goal_code'] = 'accounting_definition'
        with self.assertRaises(ContractError) as error: compile_plan(value, session)
        self.assertEqual(error.exception.code, 'RESEARCH_SLOT_MISMATCH')

    def test_current_period_cannot_be_replaced_by_last_available(self):
        session = self.fixtures['US'][0]; value = controlled_plan(session)
        value['questions'][0]['required_metric_refs'][2] = '2026-03-28:net_profit_ttm'
        with self.assertRaises(ContractError): compile_plan(value, session)

    def test_relation_requires_both_operands_and_no_implicit_selection(self):
        session, plan, selection, _, _, _, _, _ = self.fixtures['CN']
        catalog = catalog_for(plan, session)
        changed = copy.deepcopy(selection)
        changed['themes'][0]['statements'] = [s for s in changed['themes'][0]['statements']
            if catalog['options'][s['option_id']]['question_id'] != 'q_growth_direction']
        with self.assertRaises(ContractError) as error: compile_findings(changed, session, plan)
        self.assertEqual(error.exception.code, 'RESEARCH_COVERAGE_INCOMPLETE')

    def test_growth_rule_all_nine_sign_combinations_and_scope_rejection(self):
        session, plan = self.fixtures['CN'][:2]
        catalog = catalog_for(plan, session)
        facts = {f['metric_ref']: copy.deepcopy(f) for f in catalog['facts'].values()}
        sem = semantic_catalog(session._data, facts)
        refs = ['2026-06-30:revenue_ttm_yoy', '2026-06-30:parent_net_profit_ttm_yoy']
        seen = set()
        for first in ('-1', '0', '1'):
            for second in ('-1', '0', '1'):
                facts[refs[0]]['value_decimal'], facts[refs[1]]['value_decimal'] = first, second
                scope = relation_scope('growth_direction_pair', refs, facts, sem, {})
                self.assertIsNone(scope['reason']); seen.update(scope['allowed_predicates'])
        self.assertEqual(len(seen), 9)
        facts[refs[1]]['currency'] = 'USD'
        self.assertEqual(relation_scope('growth_direction_pair', refs, facts, sem, {})['reason'], 'relation_scope_mismatch')
        facts[refs[1]]['currency'] = 'CNY'; sem[refs[1]]['intervals'][0]['stage'] = 'Q1'
        self.assertEqual(relation_scope('growth_direction_pair', refs, facts, sem, {})['reason'], 'relation_period_mismatch')

    def test_cashflow_requires_consolidated_matching_dependencies(self):
        session, plan = self.fixtures['CN'][:2]; catalog = catalog_for(plan, session)
        facts = {f['metric_ref']: copy.deepcopy(f) for f in catalog['facts'].values()}
        sem = semantic_catalog(session._data, facts)
        refs = ['2026-06-30:cashflow_profit_gap', '2026-06-30:cashflow_profit_coverage']
        seen = set()
        for value in ('-1', '0', '1'):
            facts[refs[0]]['value_decimal'] = value
            seen.update(relation_scope('cashflow_profit_relation', refs, facts, sem, {})['allowed_predicates'])
        self.assertEqual(seen, {'cashflow_above_profit','cashflow_below_profit','cashflow_equal_profit'})
        sem[refs[1]]['dependencies'] = []
        self.assertEqual(relation_scope('cashflow_profit_relation', refs, facts, sem, {})['reason'], 'relation_period_mismatch')
        sem[refs[1]]['dependencies'] = list(sem[refs[0]]['dependencies'])
        for item in (sem[refs[0]], sem[refs[1]]):
            for interval in item['intervals']: interval['basis'] = 'standalone_quarter'
        self.assertEqual(relation_scope('cashflow_profit_relation', refs, facts, sem, {})['reason'], 'relation_period_mismatch')

    def test_us_unknown_not_replaced_by_parent_profit(self):
        findings = self.fixtures['US'][3]
        relationship = next(s for s in findings.statements if s.get('relation',{}).get('rule') == 'cashflow-profit-relation.1.0')
        self.assertEqual(relationship['predicate'], 'relation_unavailable')
        row = next(r for r in self.fixtures['US'][6]['report']['reading']['key_metrics'] if r['metric']=='net_profit_ttm')
        self.assertEqual(row['state'], 'unknown')
        self.assertIsNone(row['value']['raw_decimal'])

    def test_hk_reporting_currency_not_changed_to_listing_currency(self):
        reading = self.fixtures['HK'][6]['report']['reading']
        row = next(r for r in reading['key_metrics'] if r['metric']=='revenue_ttm')
        self.assertEqual(row['value']['currency'], 'CNY')
        self.assertIn('人民币', row['value']['text'])

    def test_rounding_preserves_nonzero_sign_and_metric_specific_units(self):
        f = copy.deepcopy(self.fixtures['CN'][3].facts[0])
        f.update(metric_ref='2026-06-30:revenue_ttm_yoy', state='available', reason=None, value_decimal='-0.000000001', unit='ratio')
        formatted = format_fact(f)
        self.assertIn('-<', formatted['text']); self.assertNotIn('CNY', formatted['text'])
        f.update(metric_ref='2026-06-30:current_ratio', value_decimal='1.2')
        self.assertEqual(format_fact(f)['text'], '1.200倍')

    def test_legacy_reading_copy_keeps_unknown_and_verification_separate(self):
        require_archive(FROZEN.parent)
        path = FROZEN.parent/'CN-report.json'
        raw = path.read_bytes(); report = json.loads(raw); reading = build_reading(report)
        self.assertEqual(sum(len(g['members']) for g in reading['verification_groups']), 8)
        self.assertEqual(sum(f['state']=='unknown' for f in report['research']['analyst']['facts']), 12)
        self.assertEqual(set(reading['coverage_map']), {s['statement_id'] for s in report['research']['analyst']['statements']})
        self.assertEqual(raw, path.read_bytes())
        parent = next(r for r in reading['key_metrics'] if r['metric']=='parent_net_profit_ttm')
        self.assertEqual(parent['state'], 'not_analysed')

    def test_charts_only_use_accepted_facts_with_matching_raw_values(self):
        for fixture in self.fixtures.values():
            report = fixture[6]['report']; reading = report['reading']; accepted = {s['statement_id'] for s in fixture[3].statements}
            for chart in reading['charts']:
                self.assertGreaterEqual(len(chart['rows']), 3)
                if chart['kind']=='line': self.assertEqual(len(chart['edge_statement_ids']),len(chart['rows'])-1)
                for row in chart['rows']:
                    self.assertEqual(row['raw_decimal'], reading['evidence_index'][row['fact_id']]['display']['raw_decimal'])
                    self.assertLessEqual(set(row['source_statement_ids']), accepted)
                self.assertNotIn('<script', chart['svg'])

    def test_bundle_is_repeatable_and_contains_same_markdown_and_charts(self):
        report = self.fixtures['CN'][6]['report']; zipped = bundle(report)
        self.assertEqual(zipped, bundle(report))
        with zipfile.ZipFile(io.BytesIO(zipped)) as archive:
            self.assertEqual(archive.read('report.md').decode('utf-8'), reading_markdown(report, report['reading']))
            for chart in report['reading']['charts']:
                self.assertEqual(archive.read(chart['asset_name']).decode('utf-8'), chart['svg'])

    def test_reading_schema_matches_actual_tree(self):
        try: import jsonschema
        except ImportError: self.skipTest('jsonschema is a host-only development dependency')
        schema=json.loads((ROOT/'contracts/schemas/research-reading.schema.json').read_text(encoding='utf-8'))
        for fixture in self.fixtures.values(): jsonschema.Draft202012Validator(schema).validate(fixture[6]['report']['reading'])

    def test_node_schemas_match_runtime_and_reviewer_still_only_decisions(self):
        from finrun_agent.research_v28.contracts import shared_schema, ReviewSelection
        def semantic_schema(value):
            # Pydantic 2.10 emits redundant single-value enum+const; 2.14 emits const.
            if isinstance(value, list): return [semantic_schema(v) for v in value]
            if not isinstance(value, dict): return value
            result = {k:semantic_schema(v) for k,v in value.items() if k!='title'}
            if 'const' in result and result.get('enum')==[result['const']]: result.pop('enum')
            if result.get('additionalProperties') is True: result.pop('additionalProperties')
            return result
        declared=json.loads((ROOT/'contracts/schemas/research-node-2.8.schema.json').read_text(encoding='utf-8'))
        self.assertEqual(semantic_schema(shared_schema()), semantic_schema(declared))
        self.assertEqual(set(ReviewSelection.model_json_schema()['properties']), {'decisions'})
        self.assertFalse(ReviewSelection.model_json_schema()['additionalProperties'])

    def test_nonpositive_coverage_dependency_stays_unknown(self):
        session, plan = self.fixtures['CN'][:2]
        catalog = catalog_for(plan, session)
        facts = {f['metric_ref']: copy.deepcopy(f) for f in catalog['facts'].values()}
        sem = semantic_catalog(session._data, facts)
        refs = ['2026-06-30:cashflow_profit_gap', '2026-06-30:cashflow_profit_coverage']
        facts[refs[1]].update(state='unknown', value_decimal=None, reason='nonpositive_denominator')
        scope = relation_scope('cashflow_profit_relation', refs, facts, sem, {})
        self.assertEqual(scope['allowed_predicates'], ['relation_unavailable'])
        self.assertEqual(facts[refs[0]]['state'], 'available')

    def test_renaming_or_reordering_does_not_allow_another_review_send(self):
        session, plan, selected, findings, _, review, _, _ = self.fixtures['CN']
        changed = copy.deepcopy(selected)
        changed['themes'][0]['statements'].reverse()
        for row in changed['themes'][0]['statements']: row['statement_id'] = 'renamed_' + row['statement_id']
        with self.assertRaises(ContractError) as error: verify_revision_changed(findings,compile_findings(changed,session,plan),review)
        self.assertEqual(error.exception.code, 'RESEARCH_REVISION_UNCHANGED')


if __name__ == '__main__': unittest.main()
