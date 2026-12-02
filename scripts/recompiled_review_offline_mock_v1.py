"""Mock-only reviewer protocol probe. No live dispatch or approval capability."""
import copy
import json
import pathlib
import subprocess
import sys
import time
import os
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'python'))
from finrun_agent.evidence_research_experimental import canonical,digest,ResearchError
from finrun_agent.evidence_run_store import RunStore
from finrun_agent.evidence_continuation_scope import Scope
from finrun_agent.evidence_workflow_v4 import EvidenceWorkflow
from finrun_agent.evidence_bc_candidate_adapter_v2 import decode

PACKETS=ROOT/'artifacts/validation/recompiled-review-preparation-20261103-r3'
CASES=['AAPL-B_current_MDA','AAPL-C_current_MDA','MSFT-B_current_MDA','MSFT-C_current_MDA']

def read(path): return json.loads(path.read_bytes())

def worker(home,case):
    packet=read(PACKETS/(case+'.json')); run=RunStore(home/case); state=run.load(); started=time.monotonic()
    if state['phase']!='ready' or state['ledger']['sends']!=2 or state['ledger']['active_seconds']>=600:
        raise ResearchError('MOCK_CASE_NOT_READY')
    if not packet['measurement']['capacity_passed_locally'] or state['ledger']['sends']+1>6:
        raise ResearchError('MOCK_BUDGET_OR_CAPACITY')
    nonce=Scope(home).reserve(case,3,len(bytes.fromhex(packet['wire_hex'])))
    state['ledger']['sends']+=1;state['phase']='pending';state['nonce']=nonce
    run.append(state,'mock_dispatch_reserved')
    claims=packet['claims'];reply={'decision':'pass','omissions':[],'reviews':[{'claim_id':c['claim_id'],'support':'unknown' if c['type']=='unverified' else 'supported','contradiction':False,'causal_strength':'unknown' if c['type']=='unverified' else 'appropriate','notes':'mock protocol only'} for c in claims]}
    reply=decode('reviewer',canonical(reply).decode())
    flow=EvidenceWorkflow.__new__(EvidenceWorkflow);flow.state={'claims':claims};flow.frozen=packet['manifest']['frozen']
    validated=flow.validate_review(reply)
    if packet['request']['payload']['terminology_flags'] and reply['decision']=='pass':raise ResearchError('TERMINOLOGY_REVIEW_REQUIRED')
    usage={'prompt_tokens':packet['measurement']['offline_tokens'],'completion_tokens':1}
    Scope(home).settle(nonce,usage)
    state['ledger']['active_seconds']+=time.monotonic()-started
    if state['ledger']['active_seconds']>=600: raise ResearchError('ACTIVE_TIME_EXHAUSTED')
    state.update(phase='mock_reviewed',review=validated,reply=reply,wire_sha256=packet['wire_sha256'],compilation_sha256=packet['compilation_sha256'],mock_only=True)
    run.append(state,'mock_review_complete')

def main():
    if len(sys.argv)>1 and sys.argv[1]=='worker': worker(pathlib.Path(sys.argv[2]),sys.argv[3]);return
    if len(sys.argv)!=2 or sys.argv[1]!='run-all':raise SystemExit('mock-only: use run-all')
    home=ROOT/'artifacts/validation/recompiled-review-mock-20261103-r1'
    manifest={'scope_id':'mock-review-only','run_ids':CASES,'allowance_usd':'0.12','limits':{'sends':4},'mode':'mock'}
    scope=RunStore(home);scope.create(manifest,{'ledger':{'sends':0,'tools':0,'searches':0,'reads':0,'active_seconds':0},'pending':None,'reservations':{},'actual_cost_usd':'0','halted':False})
    for case in CASES:
        packet=read(PACKETS/(case+'.json'))
        RunStore(home/case).create({'run_id':case,'packet_digest':digest(packet),'model_mode':'mock'}, {'ledger':copy.deepcopy(packet['inherited_ledger']),'phase':'ready'})
    for case in CASES:
        run=RunStore(home/case);state=run.load();timeout=600-state['ledger']['active_seconds']
        process=subprocess.run([sys.executable,str(pathlib.Path(__file__).resolve()),'worker',str(home),case],capture_output=True,timeout=timeout,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if process.returncode!=0:
            raise RuntimeError('MOCK_WORKER_FAILED '+case+' '+process.stderr.decode(errors='replace')[-1000:])
        print(case,run.load()['phase'],flush=True)
    print('mock-only; no live calls; no financial verification')

if __name__=='__main__':main()
