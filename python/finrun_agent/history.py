"""Version-4 history Agent bootstrap with explicit mock/live model selection."""
from __future__ import annotations
import asyncio
import http.client
import json
import os
import sys
from urllib.parse import urlsplit
from .__main__ import read_frame,validate_agent_bootstrap,checkpoint_dsn,checkpoint_command as legacy_checkpoint_command
from .model_gateway import build_model
from .model import AgentError,DeepSeekModel,ModelConfig,PauseRequested,canonical
from finrun_worker.driver import WorkerError
from finrun_tools.history import strict_json

class ControlClient:
    def __init__(self,boot,*,reply_bytes=4<<20):
        if type(reply_bytes) is not int or not 1<=reply_bytes<=32<<20:raise AgentError('CONTROL_REPLY_LIMIT')
        self.boot=boot;self.reply_bytes=reply_bytes
    async def call(self,action,payload):return await asyncio.to_thread(self._call,action,payload)
    def _call(self,action,payload):
        if action not in {'permit','fetch','metrics','tool','model_begin','model_finish','model_error','propose'}:raise AgentError('CONTROL_ACTION_INVALID')
        b=self.boot;url=urlsplit(b.go_url);connection=(http.client.HTTPSConnection if url.scheme=='https' else http.client.HTTPConnection)(url.hostname,url.port,timeout={'fetch':300,'metrics':45,'tool':45,'propose':60}.get(action,15))
        try:
            connection.request('POST',f'/internal/v2/attempts/{b.attempt_id}/actions/{action}',body=canonical(payload),headers={'Content-Type':'application/json','Authorization':'Bearer '+b.attempt_token,'X-FinRun-Epoch':str(b.epoch),'Connection':'close'})
            response=connection.getresponse()
            if not 200<=response.status<300:
                raw=response.read(129)
                if action=='permit' and response.status==409 and raw.strip()==b'STEP_PAUSE_REQUESTED':raise PauseRequested()
                raise AgentError('CONTROL_REJECTED')
            raw=response.read(self.reply_bytes+1)
            if len(raw)>self.reply_bytes:raise AgentError('CONTROL_REPLY_LIMIT')
            if response.getheader('Content-Type','').split(';')[0]!='application/json':raise AgentError('CONTROL_CONTENT_TYPE')
            return strict_json(raw)
        except AgentError:raise
        except (OSError,ValueError,http.client.HTTPException):raise AgentError('CONTROL_TRANSPORT_UNKNOWN') from None
        finally:connection.close()

class MockModel:
    """Deterministic controlled output; never constructs an HTTP/SDK client."""
    def __init__(self,model):self.model=model
    async def close(self):pass
    async def complete(self,request):
        text=next(m['content'] for m in request['messages'] if 'HISTORY_CATALOG\n' in m['content']);catalog=strict_json(text.split('HISTORY_CATALOG\n',1)[1]);subjects=catalog['subjects'];calls=[]
        if 'tools' in request:
            available={t['function']['name']:t['function'] for t in request['tools']}
            rule_states={r['rule_id']:r['state'] for r in catalog['rules']}
            for name,rule in [('history_cashflow_analysis','R-03'),('history_debt_analysis','R-04')]:
                if rule_states[rule]=='triggered' and name in available:
                    fn=available[name];props=fn['parameters']['properties'];calls.append({'id':'mock_'+name,'type':'function','function':{'name':name,'arguments':json.dumps({'reason_code':props['reason_code']['enum'][0],'evidence_ids':props['evidence_ids']['items']['enum'][:1]},separators=(',',':'))}})
            if calls:message={'role':'assistant','content':None,'tool_calls':calls};finish='tool_calls'
            else:message={'role':'assistant','content':json.dumps({'decision':'stop','reason_code':'sufficient_evidence','evidence_ids':list(subjects)[:1]})};finish='stop'
        else:
            latest=max(s['period_end'] for s in subjects.values());selected=[(k,s) for k,s in subjects.items() if s['period_end']==latest][:4]
            claims={'snapshot_id':catalog['snapshot_id'],'input_hash':catalog['input_hash'],'observations':[{'subject_id':k,**{f:s[f] for f in ('value_decimal','direction','evidence_ids')}} for k,s in selected],'hypotheses':[]}
            message={'role':'assistant','content':json.dumps(claims,separators=(',',':'))};finish='stop'
        return {'model':self.model,'message':message,'finish_reason':finish,'usage':None}

async def run(value):
    if value.get('protocol_version')!=4 or value.get('model_mode') not in ('mock','live'):raise AgentError('HISTORY_BOOTSTRAP_INVALID')
    mode=value['model_mode'];boot=validate_agent_bootstrap({k:v for k,v in value.items() if k!='model_mode'}|{'protocol_version':2})
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    from .history_workflow import AttemptContext,WorkflowPaused,build_graph,run_workflow
    if boot.model_proxy and mode=='live':os.environ.update(HTTP_PROXY=boot.model_proxy,HTTPS_PROXY=boot.model_proxy)
    os.environ['LANGSMITH_TRACING']='false'
    model=MockModel(boot.model_name) if mode=='mock' else build_model(ModelConfig(boot.model_key,boot.model_name))
    try:
        async with AsyncPostgresSaver.from_conn_string(boot.checkpoint_dsn) as saver:
            context=AttemptContext(ControlClient(boot.control),model)
            try:
                state=await run_workflow(build_graph(saver),context,boot.control.run_id);status='candidate_submitted'
            except WorkflowPaused as pause:state=pause.checkpoint;status='paused'
        return {'protocol_version':1,'run_id':boot.control.run_id,'attempt_id':boot.control.attempt_id,'status':status,'snapshot_id':state.get('snapshot_id') or '', 'snapshot_hash':state.get('snapshot_hash') or '', 'metrics_ref':state.get('metrics_ref') or ''}
    finally:await model.close()

async def checkpoint_command(command,value):
    if command=='checkpoint.setup':return await legacy_checkpoint_command(command,value)
    if command!='checkpoint.inspect' or set(value)!={'checkpoint_dsn','run_id'}:raise AgentError('CHECKPOINT_COMMAND_INPUT')
    from .history_workflow import build_graph,summarize_checkpoint
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    import psycopg
    from psycopg.rows import dict_row
    async with await psycopg.AsyncConnection.connect(checkpoint_dsn(value['checkpoint_dsn']),autocommit=True,prepare_threshold=0,row_factory=dict_row) as conn:
        await conn.execute('SET default_transaction_read_only=on');saved=await build_graph(AsyncPostgresSaver(conn)).aget_state({'configurable':{'thread_id':value['run_id']}})
    return summarize_checkpoint(saved,value['run_id'])

def main():
    try:
        value=read_frame(sys.stdin.buffer)
        result=asyncio.run(checkpoint_command(sys.argv[1],value) if len(sys.argv)==2 else run(value))
        sys.stdout.write(json.dumps(result,separators=(',',':'))+'\n');return 0
    except (AgentError,WorkerError) as exc:sys.stderr.write(json.dumps({'component':'history-agent','error_code':exc.code})+'\n');return 1
    except Exception:sys.stderr.write('{"component":"history-agent","error_code":"HISTORY_AGENT_INTERNAL"}\n');return 1
if __name__=='__main__':raise SystemExit(main())
