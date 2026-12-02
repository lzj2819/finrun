"""Program-owned review identity, immutable originals and semantic boundaries."""
import asyncio
import copy
import hashlib
import json
from pathlib import Path
import unittest

from test_research_tools import research_input
from finrun_tools.history_metrics import digest
from finrun_agent.model import AgentError, canonical
from finrun_agent.research_v27.tools import ResearchToolSession
from finrun_agent.research_v27.validation import compile_plan
from finrun_agent.research_v27.compiler import compile_findings
from finrun_agent.research_v27.contracts import ReviewSelection, Review
from finrun_agent.research_v27.prompts import build_node_request, node_schema
from finrun_agent.research_v27.reviewer import compile_review, validate_review, review_contract_for, review_request_hash, verify_revision_changed
from finrun_agent.research_v27.catalog import catalog_for
from finrun_agent.research_v27.feedback import ContractError
from finrun_agent.research_v27.__main__ import MockModel

ROOT = Path(__file__).resolve().parents[2]


def source_for(session, request, *, node_refs=None, tool_refs=None, step='r_reviewer_1', model_ref='a'*64):
    refs = node_refs or {'planner': 'b'*64, 'analyst': 'c'*64}
    tools = tool_refs or {}
    context = {'schema_version': 'research-review-source.2.7', 'binding': session.context.binding.model_dump(mode='json'),
               'model_step': step, 'request': request, 'node_refs': refs, 'tool_refs': tools}
    return {'context': context, 'context_ref': digest(context), 'model_step': step, 'model_ref': model_ref,
            'operation_id': 'o_controlled', 'attempt_id': 'a_controlled',
            'input_hash': review_request_hash(session.context.binding, request, refs, tools)}


def fixture(goal='cross_period_order', minimal=False):
    data = research_input()
    session = ResearchToolSession.from_snapshot(data, snapshot_id='h-controlled', input_hash=digest(data))
    refs = sorted(r for r in session.context.subjects if r.endswith(':current_ratio'))[-4:]
    selection = {'schema_version': 'research-plan-selection.2.7', 'binding': session.context.binding.model_dump(mode='json'),
        'questions': [{'question_id': 'q', 'topic': 'data_coverage', 'goal_code': goal, 'required_metric_refs': refs}],
        'tool_choices': [], 'stop_conditions': ['required_evidence_collected', 'remaining_budget_insufficient']}
    plan = compile_plan(selection, session)
    model = MockModel('controlled')
    request = build_node_request('analyst', model=model.model, context=session.context, tool_session=session, plan=plan, tool_results=[])
    choice = json.loads(asyncio.run(model.complete(request))['message']['content'])
    if minimal: choice['themes'][0]['statements'].pop()
    findings = compile_findings(choice, session, plan)
    request = build_node_request('reviewer', model=model.model, context=session.context, tool_session=session, plan=plan, findings=findings, tool_results=[])
    review = json.loads(asyncio.run(model.complete(request))['message']['content'])
    return session, plan, choice, findings, request, review, source_for(session, request)


class EnvelopeTests(unittest.TestCase):
    def test_model_schema_only_allows_decisions_and_hides_identity_hashes(self):
        session, plan, _, findings, request, raw, source = fixture()
        self.assertEqual(set(raw), {'decisions'})
        schema = node_schema('reviewer', session.context, review_contract_for(findings, catalog_for(plan, session)))
        self.assertEqual(set(schema['properties']), {'decisions'})
        self.assertFalse(schema['additionalProperties'])
        data = json.loads(request['messages'][1]['content'].split('INPUT_DATA\n')[1].split('\nOUTPUT_SCHEMA')[0])
        self.assertNotIn('expected_binding', data)
        for obj in (data['contract'], data['review_contract'], data['compiled_findings']):
            for name in ('binding', 'schema_hash', 'catalog_hash', 'findings_hash', 'expected_findings_hash'):
                self.assertNotIn(name, obj)
        checked = compile_review(raw, session, plan, findings, source)
        self.assertEqual(checked.status, 'pass')
        self.assertEqual(checked.source.model_ref, source['model_ref'])
        self.assertEqual(checked.source.selection_hash, digest(raw))
        self.assertEqual(checked.review_contract_hash, review_contract_for(findings, catalog_for(plan, session))['catalog_hash'])

    def test_extra_model_identity_or_status_never_silently_overwritten(self):
        session, plan, _, findings, _, raw, source = fixture()
        for field in ('binding', 'schema_version', 'findings_hash', 'review_contract_hash', 'status', 'source'):
            with self.subTest(field=field), self.assertRaises(ContractError) as error:
                compile_review({**raw, field: 'untrusted'}, session, plan, findings, source)
            self.assertEqual(error.exception.code, 'RESEARCH_NODE_SCHEMA')

    def test_missing_foreign_parent_or_tampered_dispatch_is_integrity_failure(self):
        session, plan, _, findings, _, raw, source = fixture()
        variants = [None]
        for path, value in ((('input_hash',), 'f'*64), (('context','binding','snapshot_id'), 'other'),
                            (('context','node_refs','analyst'), 'd'*64),
                            (('context','request','messages',1,'content'), 'other'),
                            (('model_step',), 'r_reviewer_2')):
            v = copy.deepcopy(source); current=v
            for key in path[:-1]: current=current[key]
            current[path[-1]]=value; variants.append(v)
        for v in variants:
            with self.subTest(source=v is None), self.assertRaises(AgentError) as error:
                compile_review(raw, session, plan, findings, v)
            self.assertEqual(error.exception.code, 'RESEARCH_MODEL_CONTEXT_MISMATCH')

    def test_rebound_request_with_wrong_findings_is_rejected(self):
        session, plan, choice, findings, request, raw, _ = fixture(minimal=True)
        choice['themes'][0]['statements'][0]['statement_id'] = 'changed_id'
        changed = compile_findings(choice, session, plan)
        with self.assertRaises(AgentError) as error:
            compile_review(raw, session, plan, changed, source_for(session, request))
        self.assertEqual(error.exception.code, 'RESEARCH_MODEL_CONTEXT_MISMATCH')

    def test_derived_status_and_grounded_addition_noop_policy(self):
        session, plan, choice, findings, _, raw, source = fixture(minimal=True)
        contract = review_contract_for(findings, catalog_for(plan, session))
        oid = contract['targets']['q']['allowed_addition_option_ids'][0]
        row = next(d for d in raw['decisions'] if d['target_id'] == 'q')
        row.update(decision='repair', coverage='fail', reason_code='selection_bias', objections=[{
            'kind':'selection_bias', 'check':'coverage', 'fact_ids':contract['addition_options'][oid]['fact_ids'],
            'statement_ids':[], 'action':'add_option', 'option_id':oid}])
        review = compile_review(raw, session, plan, findings, source)
        self.assertEqual(review.status, 'revise')
        with self.assertRaises(ContractError) as error: verify_revision_changed(findings, findings, review)
        self.assertEqual(error.exception.code, 'RESEARCH_REVISION_UNCHANGED')
        choice['themes'][0]['statements'].append({'statement_id':'added', 'option_id':oid})
        verify_revision_changed(findings, compile_findings(choice, session, plan), review)
        row.update(decision='stop', evidence_support='fail', coverage='pass', reason_code='unsupported_statement', objections=[{
            'kind':'unsupported_statement','check':'evidence_support','fact_ids':findings.statements[0]['fact_ids'],
            'statement_ids':[findings.statements[0]['statement_id']],'action':'stop','option_id':None}])
        self.assertEqual(compile_review(raw, session, plan, findings, source).status, 'stop')

    def test_content_errors_return_safe_feedback_not_integrity_errors(self):
        session, plan, _, findings, _, raw, source = fixture(goal='sign_summary')
        raw['decisions'][0]['comparability']='fail'
        with self.assertRaises(ContractError) as caught: compile_review(raw, session, plan, findings, source)
        self.assertEqual(caught.exception.code, 'RESEARCH_REVIEW_CONTRADICTION')
        self.assertIsNotNone(caught.exception.repair_context)
        self.assertIn('not_applicable',caught.exception.validation_report['issues'][0]['allowed'])

    def test_compiled_source_and_selection_tampering_rejected(self):
        session, plan, _, findings, _, raw, source=fixture()
        checked=compile_review(raw,session,plan,findings,source).model_dump(mode='json')
        checked['source']['selection_hash']='0'*64
        with self.assertRaises(AgentError):validate_review(checked,session,plan,findings)
        checked['source']['selection_hash']=digest(raw);checked['status']='revise'
        with self.assertRaises(ContractError):validate_review(checked,session,plan,findings)

    def test_original_26_replies_stay_failed_and_requests_reconstruct(self):
        from finrun_agent.research_v26.tools import ResearchToolSession as OldSession
        from finrun_agent.research_v26.contracts import CompiledPlan
        from finrun_agent.research_v26.compiler import validate_review as old_review
        from finrun_agent.research_v26.prompts import build_node_request as old_request
        from finrun_agent.research_v26.feedback import ContractError as OldError
        fixture = json.loads((ROOT/'contracts/fixtures/research-2.7-envelope-regressions.json').read_text('utf-8'))
        count=0
        for case in fixture['cases'].values():
            session=OldSession.from_snapshot(case['frozen'],snapshot_id=case['run_id'],input_hash=digest(case['frozen']))
            plan=findings=last=None; tools=[]
            for step in case['steps']:
                raw=case['objects'][step['result_ref']]
                self.assertEqual(hashlib.sha256(raw.encode()).hexdigest(),step['result_ref'])
                obj=json.loads(raw);name=step['step']
                if name.startswith('r_tool_'):tools.append(obj['stdout']['result'])
                elif name.startswith('r_accept_'):
                    result=obj['stdout']['result'];last=None if result['accepted'] else result
                    if result['accepted'] and 'planner' in name:plan=CompiledPlan.model_validate(result['document'])
                    if result['accepted'] and 'analyst' in name:findings=result['document']
                elif step['kind']=='model':
                    node=name.split('_')[1]
                    req=old_request(node,model='deepseek-flash',context=session.context,tool_session=session,plan=plan,findings=findings,
                        tool_results=tools if node!='planner' else None,repair_error=OldError(last['error_code']) if last else None,
                        repair_feedback=last.get('repair_feedback') if last else None,repair_context=last.get('repair_context') if last else None)
                    self.assertEqual(digest({'snapshot_hash':digest(case['frozen']),'request':req}),step['input_hash'])
                    if node=='reviewer':
                        with self.assertRaises(OldError) as error:old_review(json.loads(obj['message']['content']),session,plan,findings)
                        self.assertEqual(error.exception.code,'RESEARCH_REVIEW_CONTRACT_MISMATCH');count+=1
        self.assertEqual(count,9)

    def test_shared_schemas_match_runtime_selection_and_envelope(self):
        import jsonschema
        from finrun_agent.research_v27.contracts import shared_schema
        schema=json.loads((ROOT/'contracts/schemas/research-node-2.7.schema.json').read_text('utf-8'))
        self.assertEqual(schema,shared_schema())
        session,plan,_,findings,_,raw,source=fixture()
        jsonschema.validate(raw,schema)
        jsonschema.validate(compile_review(raw,session,plan,findings,source).model_dump(mode='json'),schema)

    def test_target_coverage_and_grounding_remain_strict(self):
        session,plan,_,findings,_,raw,source=fixture()
        variants=[]
        missing=copy.deepcopy(raw);missing['decisions'].pop();variants.append(missing)
        duplicate=copy.deepcopy(raw);duplicate['decisions'].append(copy.deepcopy(duplicate['decisions'][0]));variants.append(duplicate)
        foreign=copy.deepcopy(raw);foreign['decisions'][0]['target_id']='unknown';variants.append(foreign)
        ungrounded=copy.deepcopy(raw);ungrounded['decisions'][0].update(decision='repair',coverage='fail',reason_code='coverage_missing');variants.append(ungrounded)
        for value in variants:
            with self.subTest(kind=len(value['decisions'])),self.assertRaises(ContractError):
                compile_review(value,session,plan,findings,source)

    def test_reviewer_effect_schema_and_compiled_provenance(self):
        import jsonschema
        from referencing import Registry,Resource
        from finrun_agent.research_v27.effects import execute
        session,plan,_,findings,_,raw,source=fixture()
        schemas=[json.loads(p.read_text('utf-8')) for p in (ROOT/'contracts/schemas').glob('*.json')]
        registry=Registry().with_resources((s['$id'],Resource.from_contents(s)) for s in schemas if '$id' in s)
        effect_schema=next(s for s in schemas if s.get('$id', '').endswith('research-effect-request-2.7.schema.json'))
        request={'schema_version':'research-effect.2.7','tool_name':'research27_validate_node','call_id':'controlled',
            'input_hash':session.context.binding.input_hash,'analysis_input':session._data.analysis_input,'report_input':{
                'binding':session.context.binding.model_dump(mode='json'),'node':'reviewer',
                'response':{'model':'controlled','finish_reason':'stop','usage':None,'message':{'role':'assistant','content':canonical(raw).decode()}},
                'documents':{'planner':plan.model_dump(mode='json'),'analyst':findings.model_dump(mode='json')},'tool_results':[],
                'provenance':{'node':'reviewer','model_step':source['model_step'],'model_ref':source['model_ref'],
                    'node_refs':source['context']['node_refs'],'tool_refs':{}},'review_source':source}}
        validator=jsonschema.Draft202012Validator(effect_schema,registry=registry)
        validator.validate(request)
        result=execute(request['tool_name'],request)['result']
        self.assertTrue(result['accepted'])
        self.assertEqual(result['document']['source']['operation_id'],source['operation_id'])
        self.assertEqual(result['document']['review_contract_hash'],result['provenance']['contract']['schema_catalog_hash'])
        del request['report_input']['review_source']
        with self.assertRaises(jsonschema.ValidationError):validator.validate(request)
        with self.assertRaises(AgentError):execute(request['tool_name'],request)

    def test_old_judgements_can_be_selected_without_copying_any_old_hash(self):
        fixture=json.loads((ROOT/'contracts/fixtures/research-2.7-envelope-regressions.json').read_text('utf-8'))
        count=0
        for case in fixture['cases'].values():
            session=ResearchToolSession.from_snapshot(case['frozen'],snapshot_id=case['run_id'],input_hash=digest(case['frozen']))
            plan=findings=None;tools=[]
            for step in case['steps']:
                obj=json.loads(case['objects'][step['result_ref']]);name=step['step']
                if name.startswith('r_tool_'):tools.append(obj['stdout']['result'])
                elif name=='r_accept_planner_1':
                    value=obj['stdout']['result']['document']['selection'];value['schema_version']='research-plan-selection.2.7'
                    plan=compile_plan(value,session)
                elif name=='r_accept_analyst_1':
                    value=obj['stdout']['result']['document']['selection'];catalog=catalog_for(plan,session)
                    value.update(schema_version='research-analysis-selection.2.7',plan_hash=digest(plan.model_dump(mode='json')),catalog_hash=catalog['catalog_hash'])
                    findings=compile_findings(value,session,plan)
                elif name.startswith('r_reviewer_'):
                    old=json.loads(obj['message']['content']);value={'decisions':old['decisions']}
                    request=build_node_request('reviewer',model='controlled',context=session.context,tool_session=session,plan=plan,findings=findings,tool_results=tools)
                    compiled=compile_review(value,session,plan,findings,source_for(session,request))
                    self.assertEqual(compiled.status,'pass');self.assertNotEqual(compiled.review_contract_hash,old['review_contract_hash']);count+=1
        self.assertEqual(count,9)  # Offline content compatibility only; no original run is promoted.


if __name__=='__main__':unittest.main()
