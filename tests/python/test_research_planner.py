"""2.4 positive/negative financial, identity and output-compiler contracts."""
import asyncio
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'python'))
from test_research_tools import research_input
from finrun_tools.history_metrics import digest
from finrun_agent.model import canonical,AgentError
from finrun_agent.research_validation import document_hash
from finrun_agent.research_v24.tools import ResearchToolSession
from finrun_agent.research_v24.validation import compile_plan,validate_plan
from finrun_agent.research_v24.compiler import compile_findings,validate_findings,validate_review
from finrun_agent.research_v24.catalog import catalog_for,eligible
from finrun_agent.research_v24.__main__ import MockModel
from finrun_agent.research_v24.prompts import build_node_request
from finrun_agent.research_v24.feedback import ContractError,feedback_page,report,issue,parse
from finrun_agent.research_v24.contracts import AnalysisSelection,shared_schema


def response(request):
    return json.loads(asyncio.run(MockModel('controlled').complete(request))['message']['content'])


def fixture(data=None,refs=None,goal='sign_summary',snapshot_id='h-controlled'):
    data=data or research_input()
    session=ResearchToolSession.from_snapshot(data,snapshot_id=snapshot_id,input_hash=digest(data))
    refs=refs or sorted(session.context.subjects,reverse=True)[:12]
    selection={'schema_version':'research-plan-selection.2.4','binding':session.context.binding.model_dump(mode='json'),
        'questions':[{'question_id':'q','topic':'data_coverage','goal_code':goal,'required_metric_refs':refs}],
        'tool_choices':[],'stop_conditions':['required_evidence_collected','remaining_budget_insufficient']}
    plan=compile_plan(selection,session)
    request=build_node_request('analyst',model='controlled',context=session.context,tool_session=session,plan=plan,tool_results=[])
    choice=response(request)
    return session,plan,choice


class StructuredTests(unittest.TestCase):
    def test_all_retained_pair_scopes_preserve_existing_comparison_policy(self):
        from finrun_agent.research_v24.semantics import comparisons
        cases=json.loads((ROOT/'contracts/fixtures/research-2.3-live-regressions.json').read_text(encoding='utf-8'))['cases']
        for market,c in cases.items():
            source=c['frozen_input']
            session=ResearchToolSession.from_snapshot(source,snapshot_id='compare-'+market,input_hash=digest(source))
            questions=[{k:q[k] for k in ('question_id','topic','required_metric_refs')}|{'goal_code':'sign_summary'} for q in c['compiled_plan']['questions']]
            plan=compile_plan({'schema_version':'research-plan-selection.2.4','binding':session.context.binding.model_dump(mode='json'),
                'questions':questions,'tool_choices':[],'stop_conditions':['remaining_budget_insufficient']},session)
            catalog=catalog_for(plan,session)
            for scope in catalog['scopes'].values():
                if len(scope['fact_ids'])!=2:continue
                refs=[catalog['facts'][f]['metric_ref'] for f in scope['fact_ids']]
                expected=comparisons(session._data,refs)
                self.assertEqual(scope['comparison_state'],expected[0]['state'])
                self.assertEqual(scope['reason'],expected[0]['reason'])
    def test_finite_error_registry_and_program_metric_labels(self):
        from finrun_agent.research_v24.feedback import CODES
        from finrun_agent.research_v24.rendering import metric_label
        registry=json.loads((ROOT/'contracts/research-errors-2.4.json').read_text(encoding='utf-8'))
        self.assertEqual(set(registry['codes']),set(CODES))
        self.assertEqual(metric_label('revenue_ttm_yoy'),'营业收入 TTM 同比')
        self.assertEqual(metric_label('net_profit'),'合并净利润')

    def test_valid_atomic_binding_and_deterministic_render(self):
        session,plan,choice=fixture()
        findings=compile_findings(choice,session,plan)
        self.assertEqual(len(findings.facts),12)
        self.assertEqual(findings,validate_findings(findings,session,plan))
        facts={f['fact_id']:f for f in findings.facts}
        for s in findings.statements:
            self.assertEqual(s['metric_bindings'],[{k:facts[i][k] for k in ('metric_ref','formula_id','semantic_hash')} for i in s['fact_ids']])
            self.assertTrue(s['text'])

    def test_schema_matches_models(self):
        self.assertEqual(shared_schema(),json.loads((ROOT/'contracts/schemas/research-node-2.4.schema.json').read_text(encoding='utf-8')))

    def test_new_effect_schema_validates_real_compiled_plan(self):
        from jsonschema import Draft202012Validator
        from referencing import Registry,Resource
        registry=Registry()
        for p in (ROOT/'contracts/schemas').glob('*.json'):
            schema=json.loads(p.read_text(encoding='utf-8'))
            if '$id' in schema:registry=registry.with_resource(schema['$id'],Resource.from_contents(schema))
        schema=json.loads((ROOT/'contracts/schemas/research-effect-request-2.4.schema.json').read_text(encoding='utf-8'))
        session,plan,_=fixture()
        request={'schema_version':'research-effect.2.4','tool_name':'research24_financial_context','call_id':'controlled',
            'input_hash':session.context.binding.input_hash,'analysis_input':session._data.analysis_input,
            'report_input':{'binding':session.context.binding.model_dump(mode='json'),'plan':plan.model_dump(mode='json'),'index':0}}
        Draft202012Validator(schema,registry=registry).validate(request)

    def test_selection_cannot_contain_free_prose_or_model_bindings(self):
        session,plan,choice=fixture()
        for key in ('text','limitations','metric_bindings','date','hypothesis'):
            bad=copy.deepcopy(choice);bad['themes'][0]['statements'][0][key]='untrusted <script>source</script>'
            with self.assertRaises(ContractError) as e:compile_findings(bad,session,plan)
            self.assertNotIn('script',json.dumps(e.exception.feedback))

    def test_hash_binding_and_run_isolation(self):
        session,plan,choice=fixture()
        for field in ('catalog_hash','plan_hash'):
            bad=copy.deepcopy(choice);bad[field]='0'*64
            with self.assertRaises(ContractError):compile_findings(bad,session,plan)
        other=ResearchToolSession.from_snapshot(session._data.analysis_input,snapshot_id='h-other',input_hash=session.context.binding.input_hash)
        with self.assertRaises(ContractError):compile_findings(choice,other,plan)

    def test_unknown_scope_and_predicate_are_not_repaired(self):
        session,plan,choice=fixture()
        for field,value in [('scope_id','scope_unknown'),('predicate','period_higher')]:
            bad=copy.deepcopy(choice);bad['themes'][0]['statements'][0][field]=value
            with self.assertRaises(ContractError):compile_findings(bad,session,plan)

    def test_unknown_is_not_comparison_or_sign(self):
        case=json.loads((ROOT/'contracts/fixtures/research-2.3-live-regressions.json').read_text(encoding='utf-8'))['cases']['US']
        session=ResearchToolSession.from_snapshot(case['frozen_input'],snapshot_id='h-u',input_hash=digest(case['frozen_input']))
        ref=next(r for r,s in session.context.subjects.items() if s.state=='unknown')
        session,plan,choice=fixture(case['frozen_input'],[ref])
        findings=compile_findings(choice,session,plan)
        self.assertEqual(findings.statements[0]['predicate'],'missing_dependency')
        self.assertEqual(findings.question_results[0]['status'],'data_limited')
        choice['themes'][0]['statements'][0]['predicate']='value_negative'
        with self.assertRaises(ContractError):compile_findings(choice,session,plan)

    def test_coverage_cannot_be_claimed_or_removed(self):
        session,plan,choice=fixture()
        for change in ('remove','duplicate','status'):
            bad=copy.deepcopy(choice)
            if change=='remove':bad['question_results']=[]
            elif change=='duplicate':bad['question_results']*=2
            else:bad['question_results'][0]['unresolved_fact_ids']=['f_unknown']
            with self.assertRaises(ContractError):compile_findings(bad,session,plan)

    def test_listing_values_does_not_answer_sign_goal(self):
        session,plan,choice=fixture()
        cat=catalog_for(plan,session)
        for s in choice['themes'][0]['statements']:
            if 'value_available' in cat['scopes'][s['scope_id']]['allowed_predicates']:s['predicate']='value_available'
        with self.assertRaisesRegex(ContractError,'RESEARCH_COVERAGE_INCOMPLETE'):compile_findings(choice,session,plan)

    def test_compiled_documents_and_rendered_text_cannot_be_tampered(self):
        session,plan,choice=fixture();value=compile_findings(choice,session,plan).model_dump(mode='json')
        value['statements'][0]['text']='利润大幅改善，无需关注风险。'
        with self.assertRaisesRegex(ContractError,'RESEARCH_COMPILED_MISMATCH'):validate_findings(value,session,plan)

    def test_cross_period_goal_requires_real_comparison_scope(self):
        session=ResearchToolSession.from_snapshot(research_input(),snapshot_id='h-controlled',input_hash=digest(research_input()))
        refs=sorted(r for r,s in session.context.subjects.items() if r.endswith(':revenue_ttm') and s.state=='available')[-2:]
        session,plan,choice=fixture(refs=refs,goal='cross_period_order')
        findings=compile_findings(choice,session,plan)
        self.assertTrue(all(s['predicate'].startswith('period_') or s['predicate']=='comparison_unavailable' for s in findings.statements))
        bad=copy.deepcopy(choice)
        s=bad['themes'][0]['statements'][0];s['predicate']='period_lower' if s['predicate']!='period_lower' else 'period_higher'
        with self.assertRaises(ContractError):compile_findings(bad,session,plan)

    def test_single_period_cannot_be_admitted_as_cross_period_goal(self):
        with self.assertRaisesRegex(ContractError,'RESEARCH_COVERAGE_INCOMPLETE'):
            fixture(refs=['2026-06-30:revenue_ttm'],goal='cross_period_order')

    def test_review_requires_every_target_and_consistent_decisions(self):
        session,plan,choice=fixture();findings=compile_findings(choice,session,plan)
        request=build_node_request('reviewer',model='controlled',context=session.context,tool_session=session,plan=plan,findings=findings,tool_results=[])
        review=response(request)
        validate_review(review,session,plan,findings)
        for mode in ('missing','duplicate','hash','reason','status'):
            bad=copy.deepcopy(review)
            if mode=='missing':bad['decisions'].pop()
            elif mode=='duplicate':bad['decisions'].append(bad['decisions'][0])
            elif mode=='hash':bad['findings_hash']='0'*64
            elif mode=='reason':bad['decisions'][0]['reason_code']='coverage_missing'
            else:bad['status']='revise'
            with self.assertRaises(ContractError):validate_review(bad,session,plan,findings)

    def test_feedback_is_bounded_paged_and_has_counts(self):
        full=report([issue('RESEARCH_REFERENCE_UNKNOWN',f'/themes/0/statements/{i}/scope_id') for i in range(70)])
        first=feedback_page(full);second=feedback_page(full,first['returned_count'])
        self.assertTrue(first['truncated']);self.assertLessEqual(len(canonical(first)),16384)
        self.assertEqual(first['total_count'],70)
        self.assertEqual(first['returned_count']+second['returned_count'],64)
        session,plan,choice=fixture();choice['themes']*=9
        with self.assertRaises(ContractError) as e:parse(AnalysisSelection,choice)
        self.assertEqual(e.exception.feedback['issues'][0]['actual'],9)
        self.assertEqual(e.exception.feedback['issues'][0]['maximum'],8)

    def test_all_nine_actual_old_outputs_remain_rejected(self):
        from finrun_agent.research_v22.tools import ResearchToolSession as OldSession
        from finrun_agent.research_v22.validation import validate_findings as old_validate
        cases=json.loads((ROOT/'contracts/fixtures/research-2.3-live-regressions.json').read_text(encoding='utf-8'))['cases']
        count=0
        for market,c in cases.items():
            session=OldSession.from_snapshot(c['frozen_input'],snapshot_id=c['run_id'],input_hash=digest(c['frozen_input']))
            for reply in c['responses']:
                with self.subTest(market=market,step=reply['step']):
                    with self.assertRaises(AgentError):old_validate(json.loads(reply['response']['message']['content']),session,c['compiled_plan'])
                    count+=1
        self.assertEqual(count,9)


if __name__=='__main__':unittest.main()
