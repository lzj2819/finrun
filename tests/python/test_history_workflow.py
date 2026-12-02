import copy
import json
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'python'))
from test_history_reports import inputs
try:
    from langgraph.checkpoint.memory import InMemorySaver
    from finrun_agent.history_workflow import AttemptContext,WorkflowPaused,build_graph,run_workflow,initial_state,model_request
    from finrun_agent.history import MockModel
    from finrun_agent.model import AgentError,PauseRequested
    from finrun_agent.history_reports import build_report
    from finrun_tools.history_metrics import calculate,digest
    from finrun_tools.history import supplemental
    HAS_GRAPH=True
except ModuleNotFoundError:HAS_GRAPH=False

class FakeGo:
    def __init__(self):self.latest=inputs()[0];self.frozen=None;self.calls=[];self.ops={};self.pause_step=None;self.drop_finish=False;self.sends=0
    async def call(self,action,payload):
        self.calls.append((action,copy.deepcopy(payload)));step=payload['step_id']
        if action=='permit':
            if step==self.pause_step:raise PauseRequested()
            return {'step_id':step,'step_token':'ephemeral-permit-secret'}
        if action=='fetch':
            self.frozen=copy.deepcopy(self.latest);return {'snapshot_id':'h-controlled','snapshot_hash':digest(self.frozen),'snapshot':self.frozen}
        if action=='metrics':return {'metrics_ref':'a'*64,'result':calculate(self.frozen)}
        if action=='tool':return {'tool_ref':'b'*64,'result':supplemental(self.frozen,payload['tool_name'])}
        if action=='model_begin':
            if step in self.ops:
                op=self.ops[step]
                if 'response' not in op:raise AgentError('MODEL_OUTCOME_UNKNOWN')
                return {'operation_id':step,'dispatch':False,'response':op['response'],'model_ref':op['ref']}
            if self.sends>=6:raise AgentError('BUDGET_EXHAUSTED')
            self.sends+=1;self.ops[step]={};return {'operation_id':step,'dispatch':True,'response':None,'model_ref':None}
        if action=='model_finish':
            if self.drop_finish:raise AgentError('CONTROL_TRANSPORT_UNKNOWN')
            response=payload['response'];ref=digest(response);self.ops[step]={'response':response,'ref':ref};return {'model_ref':ref,'response':response}
        if action=='model_error':return {'accepted':True}
        if action=='propose':
            sup={name:supplemental(self.frozen,name) for name in payload['supplemental_refs']}
            meta={'run_id':'h-controlled','model':'controlled','model_mode':'mock','model_calls':self.sends,'generated_at':'2026-10-20T00:00:00Z','workflow_version':'finrun-history-agent.1.0','prompt_version':'history-claims.1.0','tool_decisions':payload['decision_trace']}
            report=build_report(self.frozen,calculate(self.frozen),sup,payload['claims'],meta);return {'accepted':True,'report_ref':digest(report),'markdown_ref':'c'*64}
        raise AssertionError(action)

@unittest.skipUnless(HAS_GRAPH,'LangGraph dependency is verified separately in the fixed Linux Agent image')
class HistoryWorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_graph_selects_registered_tools_and_declares_12_periods(self):
        port=FakeGo();model=MockModel('controlled');graph=build_graph(InMemorySaver());state=await run_workflow(graph,AttemptContext(port,model),'h-controlled')
        self.assertEqual(state['phase'],'done');self.assertEqual(len(state['basics']['periods']),12);self.assertEqual(set(state['supplemental']),{'history_cashflow_analysis','history_debt_analysis'});self.assertLessEqual(port.sends,6)
        self.assertNotIn('ephemeral-permit-secret',json.dumps(state));self.assertEqual(sum(action=='fetch' for action,_ in port.calls),1)
        requestState={**state,'phase':'explain'};request=model_request(requestState,'controlled');self.assertLessEqual(len(json.dumps(request,ensure_ascii=False).encode()),128*1024);self.assertNotIn('body_base64',json.dumps(request))
    async def test_pause_resume_preserves_original_frozen_values_and_does_not_refetch(self):
        port=FakeGo();port.pause_step='metrics';graph=build_graph(InMemorySaver());model=MockModel('controlled')
        with self.assertRaises(WorkflowPaused):await run_workflow(graph,AttemptContext(port,model),'h-controlled')
        original=digest(port.frozen);port.latest['periods'][0]['fields']['revenue']['value_decimal']='999';port.pause_step=None
        state=await run_workflow(graph,AttemptContext(port,model),'h-controlled');self.assertEqual(state['snapshot_hash'],original);self.assertEqual(sum(action=='fetch' for action,_ in port.calls),1)
    async def test_unrecorded_model_result_is_never_sent_again_on_recovery(self):
        port=FakeGo();port.drop_finish=True;graph=build_graph(InMemorySaver());model=MockModel('controlled')
        with self.assertRaises(AgentError):await run_workflow(graph,AttemptContext(port,model),'h-controlled')
        self.assertEqual(port.sends,1)
        with self.assertRaises(AgentError):await run_workflow(graph,AttemptContext(port,model),'h-controlled')
        self.assertEqual(port.sends,1)
