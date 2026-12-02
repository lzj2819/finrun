"""Real 2.3 graph with local authority and deterministic mock, never network."""
import asyncio, copy, json, sys, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'python'))
from test_research_workflow import FakeGo
from langgraph.checkpoint.memory import InMemorySaver
from finrun_tools.history_metrics import digest,calculate
from finrun_agent.model import AgentError
from finrun_agent.research_v23 import WORKFLOW_VERSION,PROMPT_VERSION
from finrun_agent.research_v23.__main__ import MockModel
from finrun_agent.research_v23.effects import execute
from finrun_agent.research_v23.workflow import AttemptContext,WorkflowPaused,build_graph,run_workflow,summarize_checkpoint

class ControlledModel(MockModel):
    def __init__(self,invalid=(),review_status=None):
        super().__init__('controlled',broad=False)
        self.invalid=set(invalid);self.review_status=review_status
        self.counts={};self.requests=[]

    async def complete(self,request):
        result=await super().complete(request)
        doc=json.loads(result['message']['content'])
        role={'research-plan-selection.2.3':'planner','research-analysis-selection.2.3':'analyst','research-review.2.3':'reviewer'}[doc['schema_version']]
        self.counts[role]=self.counts.get(role,0)+1
        self.requests.append(copy.deepcopy(request))
        if (role,self.counts[role]) in self.invalid:doc['untrusted_<script>']='must not echo'
        if role=='reviewer' and self.counts[role]==1 and self.review_status:
            d=doc['decisions'][-1]
            d.update(decision='stop' if self.review_status=='stop' else 'repair',coverage='fail',reason_code='coverage_missing')
            doc['status']=self.review_status
        result['message']['content']=json.dumps(doc,ensure_ascii=False)
        return result

class Port23(FakeGo):
    def effect(self, name, key, data):
        name = name.replace('research_', 'research23_', 1)
        data = {**data, 'binding': {'snapshot_id': 'h-controlled', 'input_hash': digest(self.frozen)}}
        request = {'schema_version': 'research-effect.2.3', 'tool_name': name, 'call_id': 'h-controlled.' + key,
            'input_hash': digest(self.frozen), 'analysis_input': self.frozen, 'report_input': data}
        result = execute(name, request)['result']
        ref = digest({'key': key, 'result': result})
        self.records[ref] = result
        return {'tool_ref': ref, 'result': result}

    async def call(self, action, payload):
        if action == 'propose':
            self.calls.append((action, copy.deepcopy(payload)))
            docs = {key: self.records[ref]['document'] for key, ref in payload['node_refs'].items()}
            results = [self.records[ref] for _, ref in sorted(payload['tool_refs'].items())]
            meta = {'run_id': 'h-controlled', 'workflow_version': WORKFLOW_VERSION, 'prompt_version': PROMPT_VERSION,
                'model_mode': 'mock', 'model_calls': self.sends, 'generated_at': '2026-10-23T00:00:00Z'}
            candidate = self.effect('research_validate_candidate', payload['step_id'],
                {'documents': docs, 'tool_results': results, 'metadata': meta})['result']
            self.report, self.markdown = candidate['report'], candidate['markdown']
            return {'accepted': True, 'report_ref': digest(self.report), 'markdown_ref': digest({'markdown': self.markdown})}
        return await super().call(action, payload)


class StructuredWorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        asyncio.get_running_loop().set_debug(False)

    async def run_case(self,model=None,port=None,saver=None):
        port=port or Port23();graph=build_graph(saver or InMemorySaver())
        state=await run_workflow(graph,AttemptContext(port,model or MockModel('controlled')),'h-controlled')
        return state,port,graph

    async def test_complete_broad_three_sends(self):
        state,port,_=await self.run_case()
        self.assertEqual(state['phase'],'done');self.assertEqual(port.sends,3)
        report=port.report
        self.assertEqual(report['schema_version'],'history-report.2.3')
        self.assertEqual(len(report['research']['analyst']['facts']),96)
        self.assertEqual(report['rules'],calculate(port.frozen)['rules'])
        self.assertEqual(report['effective_hash'],calculate(port.frozen)['effective_hash'])
        self.assertIn('## 逐期 M2 / TTM',port.markdown)
        for period in report['periods']:
            for name,metric in period['metrics'].items():
                self.assertIn('| '+period['period_end']+' | '+name+' | ',port.markdown)
        self.assertTrue(report['presentation']['themes'])
        for theme in report['presentation']['themes']:
            for statement in theme['statements']:self.assertIn(statement['text'],port.markdown)

    async def test_unknown_model_result_is_not_resent(self):
        port=Port23();saver=InMemorySaver();port.drop_finish=True
        with self.assertRaisesRegex(AgentError,'CONTROL_TRANSPORT_UNKNOWN'):await self.run_case(port=port,saver=saver)
        port.drop_finish=False
        with self.assertRaisesRegex(AgentError,'MODEL_OUTCOME_UNKNOWN'):await self.run_case(port=port,saver=saver)
        self.assertEqual(port.sends,1)

    async def test_six_sends_include_planner_repair_and_reviewer_revision(self):
        model=ControlledModel(invalid=[('planner',1)],review_status='revise')
        state,port,_=await self.run_case(model)
        self.assertEqual(state['phase'],'done');self.assertEqual(port.sends,6)
        self.assertEqual(model.counts,{'planner':2,'analyst':2,'reviewer':2})
        self.assertNotIn('untrusted_<script>',model.requests[1]['messages'][1]['content'])
        self.assertIn('research-feedback.2.3',model.requests[1]['messages'][1]['content'])

    async def test_node_attempt_limit_is_explicit_and_does_not_consume_seventh(self):
        port=Port23()
        with self.assertRaisesRegex(AgentError,'RESEARCH_NODE_ATTEMPT_LIMIT'):
            await self.run_case(ControlledModel(invalid=[('analyst',i) for i in range(1,4)]),port)
        self.assertEqual(port.sends,4);self.assertIsNone(port.report)

    async def test_review_stop_does_not_propose(self):
        port=Port23()
        with self.assertRaisesRegex(AgentError,'RESEARCH_REVIEW_STOPPED'):
            await self.run_case(ControlledModel(review_status='stop'),port)
        self.assertEqual(port.sends,3);self.assertIsNone(port.report)

    async def test_completed_receipt_and_validation_callback_loss_reuse_send(self):
        for attr in ('drop_after_finish','drop_accept'):
            with self.subTest(callback=attr):
                port=Port23();saver=InMemorySaver();setattr(port,attr,True)
                with self.assertRaisesRegex(AgentError,'CONTROL_TRANSPORT_UNKNOWN'):
                    await self.run_case(ControlledModel(),port,saver)
                state,port,_=await self.run_case(ControlledModel(),port,saver)
                self.assertEqual(port.sends,3);self.assertEqual(state['phase'],'done')

    async def test_cancel_before_model_does_not_dispatch(self):
        port=Port23();port.cancel_step='r_planner_1'
        with self.assertRaisesRegex(AgentError,'CONTROL_CANCELLED'):
            await self.run_case(ControlledModel(),port)
        self.assertEqual(port.sends,0);self.assertIsNone(port.report)

    async def test_pause_every_minimal_effect_retains_frozen_snapshot(self):
        _,baseline,_=await self.run_case(ControlledModel())
        steps={p['step_id'] for a,p in baseline.calls if a=='permit'}
        self.assertEqual(len(steps),10)
        for step in sorted(steps):
            with self.subTest(step=step):
                port=Port23();saver=InMemorySaver();port.pause_step=step
                with self.assertRaises(WorkflowPaused):await self.run_case(ControlledModel(),port,saver)
                original=digest(port.frozen or port.latest)
                if port.frozen:port.latest['company']['name']='later input must not replace frozen data'
                port.pause_step=None
                state,port,graph=await self.run_case(ControlledModel(),port,saver)
                self.assertEqual(state['snapshot_hash'],original);self.assertEqual(port.sends,3)
                saved=await graph.aget_state({'configurable':{'thread_id':'h-controlled'}})
                self.assertEqual(summarize_checkpoint(saved,'h-controlled')['resume_kind'],'done')

if __name__=='__main__':unittest.main()
