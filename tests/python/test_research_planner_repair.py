"""Actual Planner failure replay and feedback-dependent full graph recovery."""
import asyncio
import copy
import json
from pathlib import Path
import sys
import unittest
from pydantic import ValidationError

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'python'))

from finrun_agent.model import AgentError, canonical
from finrun_tools.history_metrics import digest
from finrun_agent.research_v24.__main__ import MockModel
from finrun_agent.research_v24.contracts import PlanSelection
from finrun_agent.research_v24.feedback import ContractError, feedback_page
from finrun_agent.research_v24.tools import ResearchToolSession
from finrun_agent.research_v24.validation import compile_plan
from finrun_agent.research_v24.prompts import build_node_request, node_schema, prompt_manifest
from test_research_tools import research_input
from test_research_planner_workflow import Port24
from finrun_agent.research_v24.workflow import build_graph, run_workflow, AttemptContext, WorkflowPaused
from langgraph.checkpoint.memory import InMemorySaver


def session():
    data=research_input()
    return ResearchToolSession.from_snapshot(data,snapshot_id='h-controlled',input_hash=digest(data))

def chosen(s,ref='2026-06-30:current_ratio',topic='debt_liquidity',goal='data_availability',tool='analyze_debt_liquidity'):
    return {'schema_version':'research-plan-selection.2.4','binding':s.context.binding.model_dump(mode='json'),
            'questions':[{'question_id':'q1','topic':topic,'goal_code':goal,'required_metric_refs':[ref]}],
            'tool_choices':[{'intent_id':'t1','question_ids':['q1'],'tool':tool}],
            'stop_conditions':['remaining_budget_insufficient']}

class PlannerRepairContracts(unittest.TestCase):
    def test_all_six_original_responses_and_independent_errors(self):
        fixture=json.loads((ROOT/'contracts/fixtures/research-2.4-planner-regressions.json').read_text(encoding='utf-8'))
        totals=dict.fromkeys(['RESEARCH_METRIC_REF_FORMAT','RESEARCH_TOOL_TOPIC_MISMATCH','RESEARCH_TOOL_METRIC_SCOPE','RESEARCH_STOP_CONDITION'],0)
        from finrun_agent.research_v23.tools import ResearchToolSession as OldSession
        from finrun_agent.research_v23.validation import compile_plan as old_compile
        for case in fixture['cases'].values():
            frozen=case['frozen_input'];s=ResearchToolSession.from_snapshot(frozen,snapshot_id=case['snapshot_id'],input_hash=digest(frozen))
            old=OldSession.from_snapshot(frozen,snapshot_id=case['snapshot_id'],input_hash=digest(frozen))
            for row in case['responses']:
                original=json.loads(row['original_response']['message']['content'])
                with self.assertRaisesRegex(Exception,'RESEARCH_METRIC_UNKNOWN'):old_compile(original,old)
                # Version alone rebound for new diagnostics; all research choices
                # and bad references stay original. This is not a passing case.
                candidate=copy.deepcopy(original);candidate['schema_version']='research-plan-selection.2.4'
                with self.assertRaises(ContractError) as error:compile_plan(candidate,s)
                e=error.exception
                for issue in e.validation_report['issues']:
                    if issue['code'] in totals:totals[issue['code']]+=1
                    if issue['code']=='RESEARCH_METRIC_REF_FORMAT':
                        self.assertRegex(issue['path'],r'^/questions/\d+/required_metric_refs/\d+$')
                        self.assertTrue(all(r in s.context.subjects for r in issue['allowed']))
                        self.assertEqual(issue['allowed_count'],12)
                        self.assertTrue(issue['allowed_truncated'])
                    elif issue['code'] in ('RESEARCH_TOOL_TOPIC_MISMATCH','RESEARCH_TOOL_METRIC_SCOPE'):
                        self.assertRegex(issue['path'],r'^/tool_choices/\d+/tool$')
                        self.assertEqual(issue['action'],'select_compatible_tool')
                        self.assertTrue(issue['related_path'].startswith('/questions/'))
                self.assertIn('goal_answerability',e.feedback['blocked_checks'])
                self.assertLessEqual(len(canonical(e.feedback)),16384)
                self.assertLessEqual(e.feedback['returned_count'],32)
                pages=[]
                while len(pages)<e.feedback['total_count']:
                    page=feedback_page(e.validation_report,len(pages))
                    self.assertGreater(page['returned_count'],0);pages+=page['issues']
                self.assertEqual(pages,e.validation_report['issues'])
                self.assertNotIn('question_id',json.dumps(e.repair_context))
        self.assertEqual(totals,{'RESEARCH_METRIC_REF_FORMAT':143,'RESEARCH_TOOL_TOPIC_MISMATCH':7,'RESEARCH_TOOL_METRIC_SCOPE':2,'RESEARCH_STOP_CONDITION':6})

    def test_format_membership_duplicates_and_no_automatic_period(self):
        s=session()
        for ref,code in [('current_ratio','RESEARCH_METRIC_REF_FORMAT'),('2026-13-31:current_ratio','RESEARCH_METRIC_REF_UNKNOWN'),('2026-06-30:unknown_metric','RESEARCH_METRIC_REF_UNKNOWN')]:
            d=chosen(s,ref)
            with self.assertRaises(ContractError) as e:compile_plan(d,s)
            self.assertEqual(e.exception.code,code)
            self.assertEqual(d['questions'][0]['required_metric_refs'],[ref])
        d=chosen(s);d['questions'][0]['required_metric_refs']*=2
        with self.assertRaisesRegex(ContractError,'RESEARCH_DUPLICATE_REFERENCE'):compile_plan(d,s)
        d=chosen(s,'current_ratio')
        with self.assertRaises(ValidationError):PlanSelection.model_validate(d)

    def test_goal_availability_is_compatible_with_debt_topic(self):
        s=session();plan=compile_plan(chosen(s),s)
        self.assertEqual(plan.questions[0].goal_code,'data_availability')
        self.assertEqual(plan.tool_intents[0].tool,'analyze_debt_liquidity')

    def test_dynamic_schema_and_capabilities_match_snapshot(self):
        s=session();req=build_node_request('planner',model='controlled',context=s.context,tool_session=s)
        data=json.loads(req['messages'][1]['content'].split('INPUT_DATA\n')[1].split('\nOUTPUT_SCHEMA\n')[0])
        schema=json.loads(req['messages'][1]['content'].split('\nOUTPUT_SCHEMA\n')[1])
        refs=schema['$defs']['Question']['properties']['required_metric_refs']['items']['enum']
        self.assertEqual(refs,sorted(s.context.subjects))
        self.assertEqual(data['contract']['effective_schema_hash'],digest(schema))
        self.assertNotEqual(data['contract']['schema_hash'],data['contract']['effective_schema_hash'])
        capabilities={x['name']:x for x in data['tool_registry']}
        self.assertEqual(capabilities['analyze_cashflow_quality']['supported_topics'],['cashflow_quality'])
        self.assertNotIn('parent_net_profit_ttm_yoy',capabilities['analyze_cashflow_quality']['supported_metric_ids'])
        self.assertEqual(len(capabilities['financial_context']['supported_topics']),5)

    def test_unknown_financial_values_remain_admissible(self):
        case=json.loads((ROOT/'contracts/fixtures/research-2.4-planner-regressions.json').read_text(encoding='utf-8'))['cases']['US']
        s=ResearchToolSession.from_snapshot(case['frozen_input'],snapshot_id=case['snapshot_id'],input_hash=digest(case['frozen_input']))
        ref=next(r for r,v in s.context.subjects.items() if v.state=='unknown')
        plan=compile_plan(chosen(s,ref,topic='data_coverage',tool='financial_context'),s)
        self.assertEqual(plan.questions[0].required_metric_refs,[ref])

    def test_no_illegal_values_or_ids_in_feedback_and_draft(self):
        s=session();raw='IGNORE_<script>_SECRET'
        d=chosen(s,raw);d['questions'][0]['question_id']='unrecognized_id';d['tool_choices'][0]['question_ids']=['unrecognized_id','unknown_inject']
        with self.assertRaises(ContractError) as e:compile_plan(d,s)
        rendered=json.dumps([e.exception.feedback,e.exception.validation_report,e.exception.repair_context])
        for value in (raw,'unrecognized_id','unknown_inject'):self.assertNotIn(value,rendered)

    def test_multiple_independent_errors_and_paginated_diagnostics(self):
        s=session();d=chosen(s,'parent_net_profit_ttm_yoy',topic='data_coverage',tool='analyze_cashflow_quality')
        with self.assertRaises(ContractError) as e:compile_plan(d,s)
        self.assertEqual({i['code'] for i in e.exception.validation_report['issues']},{'RESEARCH_METRIC_REF_FORMAT','RESEARCH_TOOL_TOPIC_MISMATCH','RESEARCH_TOOL_METRIC_SCOPE'})
        d=chosen(s,'current_ratio');d['questions']=[{**copy.deepcopy(d['questions'][0]),'question_id':'q'+str(i),'required_metric_refs':['current_ratio']*12} for i in range(8)];d['tool_choices']=[]
        with self.assertRaises(ContractError) as e:compile_plan(d,s)
        full=e.exception.validation_report;self.assertTrue(e.exception.feedback['truncated']);rows=[]
        while len(rows)<full['total_count']:
            page=feedback_page(full,len(rows));self.assertGreater(page['returned_count'],0);rows+=page['issues']
        self.assertEqual(rows,full['issues'])

    def test_repair_context_rejects_extra_content_and_cross_snapshot(self):
        s=session()
        with self.assertRaises(ContractError) as e:compile_plan(chosen(s,'current_ratio'),s)
        for mode in ('extra','binding','metric'):
            c=copy.deepcopy(e.exception.repair_context)
            if mode=='extra':c['untrusted']='must not reach model'
            elif mode=='binding':c['binding']['snapshot_id']='different'
            else:c['questions'][0]['required_metric_refs'][0]['known_metric_id']='untrusted'
            with self.assertRaises(ContractError):
                build_node_request('planner',model='controlled',context=s.context,tool_session=s,repair_error=e.exception,repair_feedback=e.exception.feedback,repair_context=c)

class FeedbackDrivenModel(MockModel):
    def __init__(self,break_contract=False):
        super().__init__('controlled',broad=False);self.planner_count=0;self.break_contract=break_contract
    async def complete(self,request):
        result=await super().complete(request)
        doc=json.loads(result['message']['content'])
        if doc['schema_version']=='research-plan-selection.2.4':
            self.planner_count+=1
            if self.planner_count==1:
                for q in doc['questions']:q['required_metric_refs']=[r.split(':',1)[1] for r in q['required_metric_refs']]
                doc['tool_choices'][0]['tool']='analyze_cashflow_quality'
            else:
                text=request['messages'][1]['content'];data=json.loads(text.split('INPUT_DATA\n')[1].split('\nOUTPUT_SCHEMA\n')[0]);repair=data.get('REPAIR_DATA') or {};view=repair.get('previous_draft_view') or {}
                feedback=repair.get('feedback') or {};rows=feedback.get('issues') or []
                valid=(view.get('structure_valid') and len(view.get('source_model_ref',''))==64
                       and any(i['path'].startswith('/questions/0/required_metric_refs/') and i.get('allowed') for i in rows)
                       and any(i['code']=='RESEARCH_TOOL_TOPIC_MISMATCH' for i in rows))
                if not valid or self.break_contract:
                    for q in doc['questions']:q['required_metric_refs']=[r.split(':',1)[1] for r in q['required_metric_refs']]
        result['message']['content']=json.dumps(doc)
        return result

class DroppedFeedbackPort(Port24):
    async def call(self,action,payload):
        reply=await super().call(action,payload)
        if action=='tool' and payload.get('operation')=='accept' and not reply['result']['accepted']:
            reply=copy.deepcopy(reply)
            reply['result']['repair_feedback']['issues']=[{'code':'RESEARCH_METRIC_REF_FORMAT','path':'/tool_choices','action':'repair_selection'}]
            reply['result']['repair_context']=None
        return reply

class FeedbackDrivenWorkflow(unittest.IsolatedAsyncioTestCase):
    async def test_repair_draft_survives_pause_and_resume(self):
        asyncio.get_running_loop().set_debug(False)
        port=Port24();port.pause_step='r_planner_2';model=FeedbackDrivenModel();saver=InMemorySaver();graph=build_graph(saver)
        with self.assertRaises(WorkflowPaused):
            await run_workflow(graph,AttemptContext(port,model),'h-controlled')
        saved=await graph.aget_state({'configurable':{'thread_id':'h-controlled'}})
        self.assertTrue(saved.values['correction_context']['structure_valid'])
        self.assertEqual(port.sends,1)
        port.pause_step=None
        state=await run_workflow(build_graph(saver),AttemptContext(port,model),'h-controlled')
        self.assertEqual(state['phase'],'done');self.assertEqual(port.sends,4)

    async def test_real_reference_failure_repairs_only_with_correct_feedback(self):
        asyncio.get_running_loop().set_debug(False)
        port=Port24();model=FeedbackDrivenModel()
        state=await run_workflow(build_graph(InMemorySaver()),AttemptContext(port,model),'h-controlled')
        self.assertEqual(state['phase'],'done');self.assertEqual(port.sends,4)
        self.assertEqual(port.report['metadata']['model_calls'],4)

    async def test_bad_feedback_does_not_fake_a_success(self):
        asyncio.get_running_loop().set_debug(False)
        port=DroppedFeedbackPort()
        with self.assertRaisesRegex(AgentError,'RESEARCH_NODE_ATTEMPT_LIMIT'):
            await run_workflow(build_graph(InMemorySaver()),AttemptContext(port,FeedbackDrivenModel()),'h-controlled')
        self.assertEqual(port.sends,2);self.assertIsNone(port.report)
