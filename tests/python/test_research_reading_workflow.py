"""Actual 2.8 graph with durable-Go simulation and feedback-dependent review."""
import asyncio
import copy
import json
import unittest

from langgraph.checkpoint.memory import InMemorySaver
from test_research_workflow import FakeGo
from test_research_reading_workflow_helpers import source_for
from finrun_tools.history_metrics import digest
from finrun_agent.model import AgentError, canonical
from finrun_agent.research_v28 import WORKFLOW_VERSION, PROMPT_VERSION
from finrun_agent.research_v28.effects import execute
from finrun_agent.research_v28.__main__ import MockModel
from finrun_agent.research_v28.workflow import AttemptContext, WorkflowPaused, build_graph, run_workflow


class Port28(FakeGo):
    def __init__(self):
        super().__init__()
        self.bindings={}
        self.corrupt_context=False

    async def call(self, action, payload):
        if action=='model_begin' and (payload['step_id'].startswith('r_reviewer_') or payload['step_id'].startswith('r_interpreter_')):
            from finrun_agent.research_v28.reviewer import FAIRNESS_SOURCE_VERSION
            from finrun_agent.research_v28.interpreter import INTERPRET_SOURCE_VERSION
            value={'schema_version':INTERPRET_SOURCE_VERSION if payload['step_id'].startswith('r_interpreter_') else FAIRNESS_SOURCE_VERSION,
                'binding':{'snapshot_id':'h-controlled','input_hash':digest(self.frozen)},
                'model_step':payload['step_id'],'request':payload['review_request'],
                'node_refs':payload['node_refs'],'tool_refs':payload['tool_refs']}
            expected=digest({'snapshot_hash':digest(self.frozen),'request':value['request'],
                'node_refs':value['node_refs'],'tool_refs':value['tool_refs']})
            if expected!=payload['input_hash']:raise AgentError('RESEARCH_MODEL_CONTEXT_MISMATCH')
            old=self.bindings.setdefault(payload['step_id'],copy.deepcopy(value))
            if old!=value:raise AgentError('RESEARCH_MODEL_CONTEXT_MISMATCH')
        if action=='propose':
            self.calls.append((action,copy.deepcopy(payload)))
            docs={key:self.records[ref]['document'] for key,ref in payload['node_refs'].items()}
            tools=[self.records[ref] for _,ref in sorted(payload['tool_refs'].items())]
            meta={'run_id':'h-controlled','workflow_version':WORKFLOW_VERSION,'prompt_version':PROMPT_VERSION,
                  'model_mode':'mock','model_calls':self.sends,'generated_at':'2026-10-24T00:00:00Z',
                  'node_refs':payload['node_refs'],'tool_refs':payload['tool_refs'],'model_refs':payload['model_refs']}
            result=self.effect('research_validate_candidate',payload['step_id'],{'documents':docs,'tool_results':tools,'metadata':meta})['result']
            self.report,self.markdown=result['report'],result['markdown']
            return {'accepted':True,'report_ref':digest(self.report),'markdown_ref':digest({'markdown':self.markdown})}
        return await super().call(action,payload)

    def effect(self,name,key,data):
        from finrun_agent.research_v28.tools import ResearchToolSession
        name=name.replace('research_','research28_',1)
        if data.get('node') in ('reviewer','interpreter'):
            from finrun_agent.research_v28.reviewer import review_request_hash
            context=self.bindings[data['provenance']['model_step']]
            session=ResearchToolSession.from_snapshot(self.frozen,snapshot_id='h-controlled',input_hash=digest(self.frozen))
            source={'context':context,'context_ref':digest(context),'model_step':context['model_step'],
                    'model_ref':data['provenance']['model_ref'],'operation_id':'o_controlled','attempt_id':'a_controlled',
                    'input_hash':review_request_hash(session.context.binding,context['request'],context['node_refs'],context['tool_refs'])}
            if self.corrupt_context:source['input_hash']='0'*64
            data={**data,'review_source':source}
        data={**data,'binding':{'snapshot_id':'h-controlled','input_hash':digest(self.frozen)}}
        request={'schema_version':'research-effect.2.8','tool_name':name,'call_id':'h-controlled.'+key,
                 'input_hash':digest(self.frozen),'analysis_input':self.frozen,'report_input':data}
        result=execute(name,request)['result'];ref=digest({'key':key,'result':result});self.records[ref]=result
        return {'tool_ref':ref,'result':result}


class FeedbackModel(MockModel):
    def __init__(self,drop_feedback=False):
        super().__init__('controlled',broad=False)
        self.review_count=0;self.drop_feedback=drop_feedback;self.repair_inputs=[]

    async def complete(self,request):
        reply=await super().complete(request);value=json.loads(reply['message']['content'])
        if value.get('schema_version')=='research-review-fairness.1':
            self.review_count+=1
            data=json.loads(request['messages'][1]['content'].split('INPUT_DATA\n')[1].split('\nOUTPUT_SCHEMA')[0])
            feedback=data.get('REPAIR_DATA',{});self.repair_inputs.append(feedback)
            ready=bool((feedback.get('feedback') or {}).get('issues'))
            if self.review_count==1 or self.drop_feedback or not ready:
                # Era 3.0 defect injection: name an option that is not in the
                # question's addable set — a grounding error the compiler
                # rejects with bounded, repairable feedback.
                row=next(v for v in value['verdicts'])
                row.update(verdict='add_option',add_option_id='opt_not_addable_for_this_question')
            reply['message']['content']=canonical(value).decode()
        return reply


class RevisionModel(MockModel):
    def __init__(self,mode='add'):
        super().__init__('controlled',broad=True);self.mode=mode;self.reviews=0

    async def complete(self,request):
        reply=await super().complete(request);value=json.loads(reply['message']['content'])
        data=json.loads(request['messages'][1]['content'].split('INPUT_DATA\n')[1].split('\nOUTPUT_SCHEMA')[0])
        if value.get('schema_version')=='research-analysis-selection.2.8':
            history = [s for s in value['themes'][0]['statements'] if data['catalog']['options'][s['option_id']]['question_id']=='q_history']
            # First-to-last edge is redundant with the adjacent coverage edges.
            refs = {f['fact_id']:f['metric_ref'] for f in data['catalog']['facts'].values()}
            revenue = [s for s in history if all(refs[f].endswith(':revenue_ttm') for f in data['catalog']['options'][s['option_id']]['fact_ids'])]
            removed = max(revenue,key=lambda s:abs(__import__('datetime').date.fromisoformat(refs[data['catalog']['options'][s['option_id']]['fact_ids'][1]].split(':')[0]).toordinal()-__import__('datetime').date.fromisoformat(refs[data['catalog']['options'][s['option_id']]['fact_ids'][0]].split(':')[0]).toordinal()))
            value['themes'][0]['statements'].remove(removed)
            if 'revision' in data:
                value=copy.deepcopy(data['revision']['selection'])
                if self.mode=='add':
                    oid=next(o['option_id'] for d in data['revision']['review']['decisions'] for o in d['objections'])
                    value['themes'][0]['statements'].append({'statement_id':'required_added','option_id':oid})
                elif self.mode=='rename':
                    for row in value['themes'][0]['statements']:row['statement_id']='renamed_'+row['statement_id']
        elif value.get('schema_version')=='research-review-fairness.1':
            self.reviews+=1
            if self.reviews==1:
                # Era 3.0 defect flag: the dropped pair is addable for its
                # question; the first review demands it back.
                target=next(q for q in data['fairness_contract']['questions'] if q['addable_options'])
                oid=target['addable_options'][0]['option_id']
                row=next(v for v in value['verdicts'] if v['question_id']==target['question_id'])
                row.update(verdict='add_option',add_option_id=oid)
        reply['message']['content']=canonical(value).decode();return reply


class EnvelopeWorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        asyncio.get_running_loop().set_debug(False)

    async def run_case(self,port=None,model=None,saver=None):
        port=port or Port28();model=model or MockModel('controlled',broad=False)
        state=await run_workflow(build_graph(saver or InMemorySaver()),AttemptContext(port,model),'h-controlled')
        return port,model,state

    async def test_normal_three_sends_program_envelope_and_actual_report(self):
        port,_,state=await self.run_case()
        self.assertEqual(port.sends,4);self.assertEqual(state['phase'],'done')
        self.assertEqual(port.report['schema_version'],'history-report.2.8')
        review=port.report['research']['reviewer'];self.assertEqual(review['status'],'pass')
        self.assertEqual(review['source']['node_refs']['analyst'],port.report['metadata']['node_refs']['analyst'])
        self.assertTrue(port.markdown.startswith('#'))

    async def test_feedback_recovers_in_five_sends_and_repeated_error_stops_at_four(self):
        port,model,_=await self.run_case(model=FeedbackModel())
        self.assertEqual(port.sends,5)
        # Era 3.0: reviewer rejections carry bounded issue feedback (no legacy
        # draft view); the second attempt must have seen the grounding issue.
        self.assertTrue(model.repair_inputs[-1]['feedback']['issues'])
        port=Port28()
        with self.assertRaises(AgentError) as failure:
            await self.run_case(port,FeedbackModel(drop_feedback=True))
        self.assertEqual(failure.exception.code, 'RESEARCH_REPAIR_EXHAUSTED')
        self.assertEqual(port.sends,4)
        self.assertIsNone(port.report)

    async def test_integrity_error_stops_without_paid_repair(self):
        port=Port28();port.corrupt_context=True
        with self.assertRaises(AgentError) as error:await self.run_case(port)
        self.assertEqual(error.exception.code,'RESEARCH_MODEL_CONTEXT_MISMATCH')
        self.assertEqual(port.sends,3);self.assertIsNone(port.report)

    async def test_grounded_revision_new_request_binds_new_parent_and_completes(self):
        port,_,_=await self.run_case(model=RevisionModel())
        self.assertEqual(port.sends,6)
        first,last=port.bindings['r_reviewer_1'],port.bindings['r_reviewer_2']
        self.assertNotEqual(first['node_refs']['analyst'],last['node_refs']['analyst'])
        self.assertEqual(port.report['research']['reviewer']['source']['model_step'],'r_reviewer_2')

    async def test_noop_or_id_only_revision_stops_before_reviewer_send(self):
        for mode in ('unchanged','rename'):
            port=Port28();model=RevisionModel(mode)
            with self.subTest(mode=mode),self.assertRaises(AgentError) as error:await self.run_case(port,model)
            self.assertEqual(error.exception.code,'RESEARCH_REVISION_UNCHANGED')
            self.assertEqual(port.sends,4);self.assertEqual(model.reviews,1);self.assertIsNone(port.report)

    async def test_pause_before_review_restores_exact_request_context(self):
        saver=InMemorySaver();port=Port28();model=MockModel('controlled',broad=False)
        port.pause_step='r_reviewer_1'
        with self.assertRaises(WorkflowPaused):await self.run_case(port,model,saver)
        self.assertEqual(port.sends,2);port.pause_step=None
        port.latest['company']['name']='Changed live data must not replace frozen data'
        _,_,state=await self.run_case(port,model,saver)
        self.assertEqual(state['phase'],'done');self.assertEqual(port.sends,4)

    async def test_lost_model_finish_unknown_never_resent(self):
        saver=InMemorySaver();port=Port28();port.pause_step='r_reviewer_1'
        with self.assertRaises(WorkflowPaused):await self.run_case(port,None,saver)
        port.pause_step=None;port.drop_finish=True
        with self.assertRaises(AgentError):await self.run_case(port,None,saver)
        port.drop_finish=False
        with self.assertRaises(AgentError):await self.run_case(port,None,saver)
        self.assertEqual(port.sends,3);self.assertIsNone(port.report)

    async def test_completed_reply_callback_loss_reuses_bound_operation(self):
        saver=InMemorySaver();port=Port28();port.pause_step='r_reviewer_1'
        with self.assertRaises(WorkflowPaused):await self.run_case(port,None,saver)
        port.pause_step=None;port.drop_after_finish=True
        with self.assertRaises(AgentError):await self.run_case(port,None,saver)
        await self.run_case(port,None,saver)
        self.assertEqual(port.sends,4);self.assertEqual(port.report['research']['reviewer']['status'],'pass')


if __name__=='__main__':unittest.main()
