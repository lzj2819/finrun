"""Reviewer-only isolated runner. Live use requires a separately approved frozen receipt."""
import argparse
import copy
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import time
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'python'),str(ROOT/'scripts')]
from finrun_agent.evidence_research_experimental import canonical,digest,ResearchError
from finrun_agent.evidence_run_store import RunStore
from finrun_agent.evidence_continuation_scope import Scope
from finrun_agent.evidence_workflow_v4 import EvidenceWorkflow
from finrun_agent.evidence_bc_candidate_adapter_v2 import decode
from finrun_agent.recompiled_review_v1 import VERSION,SCOPE_ID


def load(p): return json.loads(Path(p).read_bytes())
def sha(b): return hashlib.sha256(b).hexdigest()
def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('xb') as f: f.write(canonical(value));f.flush();os.fsync(f.fileno())

def verify_pack(directory):
    pack=load(directory/'pack.json')
    if load(directory/'seal.json')['pack_sha256']!=digest(pack): raise ResearchError('PACK_SEAL_MISMATCH')
    if pack['operation_version']!=VERSION or pack['scope_id']!=SCOPE_ID or pack['allowance_usd']!='0.12' or pack['limits']['sends']!=4 or not pack['ready_for_approval']:
        raise ResearchError('PACK_CONTRACT_MISMATCH')
    for item in pack['files']:
        path=(ROOT/item['path']).resolve()
        if not path.is_relative_to(ROOT.resolve()) or sha(path.read_bytes())!=item['sha256']: raise ResearchError('FROZEN_PACK_INPUT_CHANGED')
    for name,version in pack['dependencies'].items():
        if importlib.metadata.version(name)!=version: raise ResearchError('FROZEN_DEPENDENCY_CHANGED')
    from prepare_recompiled_review_v1 import expected_manifest
    if pack!=expected_manifest(): raise ResearchError('PACK_ENVELOPE_MISMATCH')
    if len(pack['cases'])!=4 or len({c['run_id'] for c in pack['cases']})!=4: raise ResearchError('INVALID_CASES')
    for case in pack['cases']:
        raw=(ROOT/case['packet_path']).read_bytes()
        if sha(raw)!=case['packet_sha256']: raise ResearchError('PACKET_MISMATCH')
        packet=json.loads(raw)
        if packet['run_id']!=case['run_id'] or not packet['measurement']['capacity_passed_locally'] or sha(bytes.fromhex(packet['wire_hex']))!=packet['wire_sha256']:
            raise ResearchError('PACKET_INVALID')
        if packet['inherited_ledger']['sends']!=2 or packet['inherited_ledger']['active_seconds']>=600: raise ResearchError('PARENT_LEDGER_INVALID')
    return pack

def authorize(directory,receipt,mock):
    pack=verify_pack(directory); r=load(receipt)
    expected={'pack_sha256':digest(pack),'scope_id':pack['scope_id'],'allowance_usd':'0.12','mode':'mock' if mock else 'live','approved':True}
    if any(r.get(k)!=v for k,v in expected.items()) or not r.get('confirmation_record'):raise ResearchError('EXPLICIT_APPROVAL_REQUIRED')
    return pack

def home_for(pack,mock):return ROOT/'artifacts/acceptance'/(pack['scope_id']+('-mock' if mock else ''))

def scope_for(pack,mock):
    home=home_for(pack,mock);expected={'scope_id':pack['scope_id'],'pack_sha256':digest(pack),'run_ids':[x['run_id'] for x in pack['cases']], 'allowance_usd':'0.12','limits':pack['limits'],'mode':'mock' if mock else 'live'}
    if not home.exists():
        RunStore(home).create(expected,{'ledger':{'sends':0,'tools':0,'searches':0,'reads':0,'active_seconds':0},'pending':None,'reservations':{},'actual_cost_usd':'0','halted':False})
    if RunStore(home).manifest()!=expected:raise ResearchError('SCOPE_ALREADY_BOUND')
    return home

def init_run(home,case):
    packet=load(ROOT/case['packet_path']);run=home/case['run_id'];manifest={'run_id':case['run_id'],'packet_sha256':case['packet_sha256'],'wire_sha256':packet['wire_sha256'],'compilation_sha256':packet['compilation_sha256']}
    if not run.exists(): RunStore(run).create(manifest,{'phase':'ready','ledger':copy.deepcopy(packet['inherited_ledger']),'pending':None,'stop_reason':None})
    if RunStore(run).manifest()!=manifest:raise ResearchError('RUN_ALREADY_BOUND')
    return run,packet

def worker(pack_dir,receipt,run_id,mock):
    pack=authorize(pack_dir,receipt,mock);home=scope_for(pack,mock);case=next(c for c in pack['cases'] if c['run_id']==run_id);run,packet=init_run(home,case);store=RunStore(run)
    with store.locked():
        proof=load(run/'supervisor-start.json')
        if proof['parent_pid']!=os.getppid() or (run/'supervisor-end.json').exists():raise ResearchError('ACTIVE_SUPERVISOR_REQUIRED')
        state=store.load()
        if state['phase']!='ready' or state['ledger']['sends']!=2 or state['ledger']['active_seconds']>=600 or (run/'CANCEL').exists(): raise ResearchError('RUN_NOT_READY')
        wire=bytes.fromhex(packet['wire_hex']); nonce=Scope(home).reserve(run_id,3,len(wire))
        state['ledger']['sends']+=1;state.update(phase='pending',pending=nonce);store.append(state,'review_send_reserved')
        provider=run/'provider';provider.mkdir(exist_ok=True)
        write(provider/'request.json',json.loads(wire))
        with (provider/'request-wire.bin').open('xb') as f:f.write(wire);f.flush();os.fsync(f.fileno())
        start=time.monotonic()
        if mock:
            reply={'decision':'pass','omissions':[],'reviews':[{'claim_id':c['claim_id'],'support':'unknown' if c['type']=='unverified' else 'supported','contradiction':False,'causal_strength':'unknown' if c['type']=='unverified' else 'appropriate','notes':'mock protocol only'} for c in packet['claims']]}
            raw=canonical({'model':'deepseek-flash','usage':{'prompt_tokens':packet['measurement']['offline_tokens'],'completion_tokens':1},'choices':[{'message':{'content':canonical(reply).decode()},'finish_reason':'stop'}]})
            write(provider/'http-metadata.json',{'status':200,'mock':True})
        else:
            import httpx
            key=os.environ.get('DEEPSEEK_API_KEY')
            if not key:raise ResearchError('KEY_MISSING_AFTER_ADMISSION')
            result=bytearray()
            with httpx.Client(trust_env=False,follow_redirects=False,timeout=180) as client:
                with client.stream('POST','https://api.deepseek.com/chat/completions',content=wire,headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'}) as response:
                    write(provider/'http-metadata.json',{'status':response.status_code,'headers':{k:response.headers[k] for k in ('content-type','retry-after','request-id','x-request-id') if k in response.headers}})
                    for chunk in response.iter_bytes():
                        result.extend(chunk)
                        if len(result)>2*1024*1024:raise ResearchError('PROVIDER_REPLY_SIZE_EXCEEDED')
                    raw=bytes(result)
                    with (provider/'raw-response.json').open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
                    if response.status_code!=200:raise ResearchError('PROVIDER_HTTP_FAILED_NO_RETRY')
        if mock:
            with (provider/'raw-response.json').open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
        from finrun_agent.model import strict_object
        response=strict_object(raw.decode('utf8'),max_bytes=2*1024*1024)
        if response.get('model') not in {'deepseek-flash','DeepSeek-V4.1-Flash-1017'}:raise ResearchError('PROVIDER_MODEL_MISMATCH')
        Scope(home).settle(nonce,response.get('usage',{}))
        if len(response.get('choices',[]))!=1:raise ResearchError('INVALID_PROVIDER_REPLY')
        choice=response['choices'][0];reply=decode('reviewer',choice['message']['content'],choice.get('finish_reason'),choice['message'].get('tool_calls'))
        workflow=EvidenceWorkflow.__new__(EvidenceWorkflow);workflow.state={'claims':packet['claims']};workflow.frozen=packet['manifest']['frozen']
        validated=workflow.validate_review(reply)
        if packet['request']['payload']['terminology_flags'] and reply['decision']=='pass':raise ResearchError('TERMINOLOGY_REVIEW_REQUIRED')
        state['ledger']['active_seconds']+=time.monotonic()-start
        state.update(phase='reviewed' if reply['decision']=='pass' else 'stopped_review',stop_reason=None if reply['decision']=='pass' else 'REVIEW_REQUIRES_REVISION',pending=None,review=validated,raw_response_sha256=sha(raw),wire_sha256=packet['wire_sha256'],compilation_sha256=packet['compilation_sha256'],review_only=True)
        store.append(state,'review_complete')

def supervise(directory,receipt,run_id,mock,timeout=600):
    if not 0<timeout<=600:raise ResearchError('INVALID_DEADLINE')
    pack=authorize(directory,receipt,mock);home=scope_for(pack,mock);case=next(c for c in pack['cases'] if c['run_id']==run_id);run,_=init_run(home,case);store=RunStore(run)
    with store.locked('dispatch.lock'):
        end=run/'supervisor-end.json'
        if end.exists() and load(end).get('journal_status')=='unreadable':return load(end)['terminal_state']
        state=store.load()
        if state['phase']=='reviewed' or state['phase'].startswith('stopped'):return state
        if (run/'CANCEL').exists():
            state.update(phase='stopped_cancelled',stop_reason='CANCELLED_BEFORE_START')
            with store.locked():store.append(state,'cancelled_before_start')
            return state
        if (run/'supervisor-start.json').exists():raise ResearchError('UNFINISHED_SUPERVISION')
        remaining=min(timeout,600-state['ledger']['active_seconds'])
        if remaining<=0:raise ResearchError('ACTIVE_TIME_EXHAUSTED')
        write(run/'supervisor-start.json',{'pack_sha256':digest(pack),'before':state['ledger'],'parent_pid':os.getpid(),'timeout':remaining})
        cmd=[sys.executable,str(Path(__file__).resolve()),'worker',str(directory),str(receipt),run_id]
        if mock:cmd.append('--mock')
        started=time.monotonic()
        try:proc=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        except OSError:
            with store.locked():
                failed=store.load();failed.update(phase='stopped_failed',stop_reason='SPAWN_FAILED');store.append(failed,'spawn_failed_no_retry')
            write(end,{'spawn_failed':True,'reaped':True,'automatic_retry':False});return failed
        reason=None
        while True:
            if (run/'CANCEL').exists() or time.monotonic()-started>=remaining:
                reason='CANCELLED' if (run/'CANCEL').exists() else 'TIMEOUT';proc.kill();stdout,stderr=proc.communicate();break
            try:stdout,stderr=proc.communicate(timeout=.1);break
            except subprocess.TimeoutExpired:pass
        with store.locked():
            try:current=store.load()
            except Exception as exc:
                ledger=copy.deepcopy(state['ledger']);scope_status='readable'
                try:
                    reservations=RunStore(home).load()['reservations']
                    if any(k.startswith(run_id+':') for k in reservations):ledger['sends']=max(ledger['sends'],3)
                except Exception:scope_status='unreadable_no_further_admission'
                ledger['active_seconds']+=time.monotonic()-started
                terminal={'phase':'stopped_unknown','ledger':ledger,'stop_reason':'RUN_JOURNAL_UNREADABLE','resource_counts_status':'pre-dispatch lower bounds; sends reconciled from scope reservations when readable'}
                write(end,{'worker_pid':proc.pid,'exit_code':proc.returncode,'reaped':True,'reason':reason or 'WORKER_FAILED','journal_status':'unreadable','scope_status':scope_status,'error_type':type(exc).__name__,'terminal_state':terminal,'automatic_retry':False});return terminal
            current['ledger']['active_seconds']=max(current['ledger']['active_seconds'],state['ledger']['active_seconds']+time.monotonic()-started)
            try:reservations=RunStore(home).load()['reservations']
            except Exception as exc:
                current.update(phase='stopped_unknown',stop_reason='SCOPE_JOURNAL_UNREADABLE',resource_counts_status='conservative upper bound; actual send unknown because scope journal unreadable')
                current['ledger']['sends']=max(current['ledger']['sends'],3)
                write(end,{'worker_pid':proc.pid,'exit_code':proc.returncode,'reaped':True,'reason':reason or 'WORKER_FAILED','journal_status':'unreadable','scope_status':'unreadable_no_further_admission','error_type':type(exc).__name__,'terminal_state':current,'automatic_retry':False})
                return current
            reserved=any(k.startswith(run_id+':') for k in reservations)
            if reserved:current['ledger']['sends']=max(current['ledger']['sends'],3)
            if reason or proc.returncode!=0:
                if not current['phase'].startswith('stopped'):current.update(phase='stopped_unknown' if reserved else 'stopped_failed',stop_reason=reason or 'WORKER_FAILED')
            if current['ledger']['active_seconds']>=600:current.update(phase='stopped_budget',stop_reason='ACTIVE_TIME_EXHAUSTED')
            store.append(current,'review_supervisor_exit')
            write(end,{'worker_pid':proc.pid,'exit_code':proc.returncode,'reaped':True,'reason':reason,'stderr':stderr.decode('utf8',errors='replace')[-4000:],'automatic_retry':False})
            return current

def main():
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['verify','authorize','status','cancel','run-all','worker']);parser.add_argument('pack',type=Path);parser.add_argument('receipt',type=Path,nargs='?');parser.add_argument('run_id',nargs='?');parser.add_argument('--mock',action='store_true');parser.add_argument('--timeout',type=float,default=600);args=parser.parse_args()
    if args.command=='verify':print(json.dumps({'pack_sha256':digest(verify_pack(args.pack))}));return
    if not args.receipt:parser.error('receipt required')
    if args.command=='authorize':print(json.dumps({'authorized_scope':authorize(args.pack,args.receipt,args.mock)['scope_id']}));return
    if args.command=='worker':worker(args.pack,args.receipt,args.run_id,args.mock);return
    pack=authorize(args.pack,args.receipt,args.mock);home=scope_for(pack,args.mock)
    if args.command=='run-all':
        batch=home/'batch-result.json'
        if batch.exists():
            results=load(batch)['results'];print(json.dumps(results));return 0 if all(r['phase']=='reviewed' for r in results) else 1
        results=[]
        for case in pack['cases']:
            try:
                state=supervise(args.pack,args.receipt,case['run_id'],args.mock,args.timeout);results.append({'run_id':case['run_id'],'phase':state['phase'],'stop_reason':state.get('stop_reason')})
            except Exception as exc:results.append({'run_id':case['run_id'],'phase':'not_attempted','stop_reason':str(exc)})
        write(batch,{'results':results,'denominator':len(pack['cases']),'mode':'mock' if args.mock else 'live','automatic_retry':False})
        print(json.dumps(results));return 0 if all(r['phase']=='reviewed' for r in results) else 1
    if not args.run_id:parser.error('run_id required')
    case=next(c for c in pack['cases'] if c['run_id']==args.run_id);run,_=init_run(home,case)
    if args.command=='cancel':
        try:write(run/'CANCEL',{'explicit_cancel':True})
        except FileExistsError:pass
    else:
        end=run/'supervisor-end.json'
        if end.exists() and load(end).get('journal_status')=='unreadable':print(json.dumps(load(end)['terminal_state']))
        else:print(json.dumps(RunStore(run).load()))

if __name__=='__main__':raise SystemExit(main())
