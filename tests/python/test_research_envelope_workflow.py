"""Actual 2.7 graph with durable-Go simulation and feedback-dependent review."""
import asyncio
import copy
import json
import unittest

from langgraph.checkpoint.memory import InMemorySaver
from test_research_workflow import FakeGo
from test_research_envelope import source_for
from finrun_tools.history_metrics import digest
from finrun_agent.model import AgentError, canonical
from finrun_agent.research_v27 import WORKFLOW_VERSION, PROMPT_VERSION
from finrun_agent.research_v27.effects import execute
from finrun_agent.research_v27.__main__ import MockModel
from finrun_agent.research_v27.workflow import AttemptContext, WorkflowPaused, build_graph, run_workflow


class Port27(FakeGo):
    def __init__(self):
        super().__init__()
        self.bindings={}
        self.corrupt_context=False

    async def call(self, action, payload):
        if action=='model_begin' and payload['step_id'].startswith('r_reviewer_'):
            value={'schema_version':'research-review-source.2.7',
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
        from finrun_agent.research_v27.tools import ResearchToolSession
        name=name.replace('research_','research27_',1)
        if data.get('node')=='reviewer':
            context=self.bindings[data['provenance']['model_step']]
            session=ResearchToolSession.from_snapshot(self.frozen,snapshot_id='h-controlled',input_hash=digest(self.frozen))
            source=source_for(session,context['request'],node_refs=context['node_refs'],tool_refs=context['tool_refs'],
                step=context['model_step'],model_ref=data['provenance']['model_ref'])
            if self.corrupt_context:source['input_hash']='0'*64
            data={**data,'review_source':source}
        data={**data,'binding':{'snapshot_id':'h-controlled','input_hash':digest(self.frozen)}}
        request={'schema_version':'research-effect.2.7','tool_name':name,'call_id':'h-controlled.'+key,
                 'input_hash':digest(self.frozen),'analysis_input':self.frozen,'report_input':data}
        result=execute(name,request)['result'];ref=digest({'key':key,'result':result});self.records[ref]=result
        return {'tool_ref':ref,'result':result}


class FeedbackModel(MockModel):
    def __init__(self,drop_feedback=False):
        super().__init__('controlled',broad=False)
        self.review_count=0;self.drop_feedback=drop_feedback;self.repair_inputs=[]

    async def complete(self,request):
        reply=await super().complete(request);value=json.loads(reply['message']['content'])
        if set(value)=={'decisions'}:
            self.review_count+=1
            data=json.loads(request['messages'][1]['content'].split('INPUT_DATA\n')[1].split('\nOUTPUT_SCHEMA')[0])
            feedback=data.get('REPAIR_DATA',{});self.repair_inputs.append(feedback)
            ready=(feedback.get('previous_draft_view',{}).get('rows') and
                   any(i.get('allowed')==['not_applicable'] for i in (feedback.get('feedback') or {}).get('issues',[])))
            if self.review_count==1 or self.drop_feedback or not ready:
                row=next(d for d in value['decisions'] if d['target_id'].startswith('q_'))
                row.update(comparability='pass')
            reply['message']['content']=canonical(value).decode()
        return reply


class RevisionModel(MockModel):
    def __init__(self,mode='add'):
        super().__init__('controlled',broad=False);self.mode=mode;self.reviews=0

    async def complete(self,request):
        reply=await super().complete(request);value=json.loads(reply['message']['content'])
        data=json.loads(request['messages'][1]['content'].split('INPUT_DATA\n')[1].split('\nOUTPUT_SCHEMA')[0])
        if value.get('schema_version')=='research-plan-selection.2.7':
            refs=sorted(r for r in data['metric_catalog'] if r.endswith(':current_ratio'))[-4:]
            value['questions']=[{'question_id':'q','topic':'data_coverage','goal_code':'cross_period_order','required_metric_refs':refs}]
            value['tool_choices']=[]
        elif value.get('schema_version')=='research-analysis-selection.2.7':
            value['themes'][0]['statements'].pop()
            if 'revision' in data:
                value=copy.deepcopy(data['revision']['selection'])
                if self.mode=='add':
                    oid=next(o['option_id'] for d in data['revision']['review']['decisions'] for o in d['objections'])
                    value['themes'][0]['statements'].append({'statement_id':'required_added','option_id':oid})
                elif self.mode=='rename':
                    for row in value['themes'][0]['statements']:row['statement_id']='renamed_'+row['statement_id']
        elif set(value)=={'decisions'}:
            self.reviews+=1
            if self.reviews==1:
                contract=data['review_contract'];oid=contract['targets']['q']['allowed_addition_option_ids'][0]
                row=next(d for d in value['decisions'] if d['target_id']=='q')
                row.update(decision='repair',coverage='fail',reason_code='selection_bias',objections=[{
                    'kind':'selection_bias','check':'coverage','fact_ids':contract['addition_options'][oid]['fact_ids'],
                    'statement_ids':[],'action':'add_option','option_id':oid}])
        reply['message']['content']=canonical(value).decode();return reply


class EnvelopeWorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        asyncio.get_running_loop().set_debug(False)

    async def run_case(self,port=None,model=None,saver=None):
        port=port or Port27();model=model or MockModel('controlled',broad=False)
        state=await run_workflow(build_graph(saver or InMemorySaver()),AttemptContext(port,model),'h-controlled')
        return port,model,state

    async def test_normal_three_sends_program_envelope_and_actual_report(self):
        port,_,state=await self.run_case()
        self.assertEqual(port.sends,3);self.assertEqual(state['phase'],'done')
        self.assertEqual(port.report['schema_version'],'history-report.2.7')
        review=port.report['research']['reviewer'];self.assertEqual(review['status'],'pass')
        self.assertEqual(review['source']['node_refs']['analyst'],port.report['metadata']['node_refs']['analyst'])
        self.assertTrue(port.markdown.startswith('#'))

    async def test_content_feedback_recovers_four_sends_and_no_feedback_fails(self):
        port,model,_=await self.run_case(model=FeedbackModel())
        self.assertEqual(port.sends,4);self.assertTrue(model.repair_inputs[-1]['previous_draft_view']['rows'])
        port=Port27()
        with self.assertRaises(AgentError):await self.run_case(port,FeedbackModel(drop_feedback=True))
        self.assertEqual(port.sends,5);self.assertIsNone(port.report)

    async def test_integrity_error_stops_without_paid_repair(self):
        port=Port27();port.corrupt_context=True
        with self.assertRaises(AgentError) as error:await self.run_case(port)
        self.assertEqual(error.exception.code,'RESEARCH_MODEL_CONTEXT_MISMATCH')
        self.assertEqual(port.sends,3);self.assertIsNone(port.report)

    async def test_grounded_revision_new_request_binds_new_parent_and_completes(self):
        port,_,_=await self.run_case(model=RevisionModel())
        self.assertEqual(port.sends,5)
        first,last=port.bindings['r_reviewer_1'],port.bindings['r_reviewer_2']
        self.assertNotEqual(first['node_refs']['analyst'],last['node_refs']['analyst'])
        self.assertEqual(port.report['research']['reviewer']['source']['model_step'],'r_reviewer_2')

    async def test_noop_or_id_only_revision_stops_before_reviewer_send(self):
        for mode in ('unchanged','rename'):
            port=Port27();model=RevisionModel(mode)
            with self.subTest(mode=mode),self.assertRaises(AgentError) as error:await self.run_case(port,model)
            self.assertEqual(error.exception.code,'RESEARCH_REVISION_UNCHANGED')
            self.assertEqual(port.sends,4);self.assertEqual(model.reviews,1);self.assertIsNone(port.report)

    async def test_pause_before_review_restores_exact_request_context(self):
        saver=InMemorySaver();port=Port27();model=MockModel('controlled',broad=False)
        port.pause_step='r_reviewer_1'
        with self.assertRaises(WorkflowPaused):await self.run_case(port,model,saver)
        self.assertEqual(port.sends,2);port.pause_step=None
        port.latest['company']['name']='Changed live data must not replace frozen data'
        _,_,state=await self.run_case(port,model,saver)
        self.assertEqual(state['phase'],'done');self.assertEqual(port.sends,3)

    async def test_lost_model_finish_unknown_never_resent(self):
        saver=InMemorySaver();port=Port27();port.pause_step='r_reviewer_1'
        with self.assertRaises(WorkflowPaused):await self.run_case(port,None,saver)
        port.pause_step=None;port.drop_finish=True
        with self.assertRaises(AgentError):await self.run_case(port,None,saver)
        port.drop_finish=False
        with self.assertRaises(AgentError):await self.run_case(port,None,saver)
        self.assertEqual(port.sends,3);self.assertIsNone(port.report)

    async def test_completed_reply_callback_loss_reuses_bound_operation(self):
        saver=InMemorySaver();port=Port27();port.pause_step='r_reviewer_1'
        with self.assertRaises(WorkflowPaused):await self.run_case(port,None,saver)
        port.pause_step=None;port.drop_after_finish=True
        with self.assertRaises(AgentError):await self.run_case(port,None,saver)
        await self.run_case(port,None,saver)
        self.assertEqual(port.sends,3);self.assertEqual(port.report['research']['reviewer']['status'],'pass')


if __name__=='__main__':unittest.main()
