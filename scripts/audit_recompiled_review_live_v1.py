"""Read-only independent audit of approved Reviewer-only run; writes a new audit artifact only."""
import hashlib
import json
from decimal import Decimal
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'python'))
from finrun_agent.evidence_research_experimental import digest
from finrun_agent.evidence_run_store import RunStore

PACK=ROOT/'artifacts/validation/recompiled-review-paid-approval-20261103-r1'
HOME=ROOT/'artifacts/acceptance/evidence-recompiled-draft-review-20261103-r1'
PARENT=ROOT/'artifacts/acceptance/evidence-current-mda-bc-corrected-20261103-r3'
EXPECTED='cbcb527088c87bd7fc5ac6de081094a38a3c295ee7d277212b22130e84d8db35'
OUT=ROOT/'artifacts/validation/recompiled-review-live-independent-audit-20261103-r1.json'

def load(p): return json.loads(Path(p).read_bytes())
def sha(raw): return hashlib.sha256(raw).hexdigest()

def main():
    issues=[]
    def check(ok, msg):
        if not ok: issues.append(msg)
    pack=load(PACK/'pack.json'); check(digest(pack)==EXPECTED and load(PACK/'seal.json')['pack_sha256']==EXPECTED,'approved_pack_hash_mismatch')
    for row in pack['files']:
        try:
            path=(ROOT/row['path']).resolve()
            check(path.is_relative_to(ROOT.resolve()) and sha(path.read_bytes())==row['sha256'],'frozen_file_mismatch:'+row['path'])
        except Exception as exc:issues.append('frozen_file_unreadable:'+row['path']+':'+type(exc).__name__)
    scope=RunStore(HOME).load();manifest=RunStore(HOME).manifest()
    check(manifest['mode']=='live' and manifest['pack_sha256']==EXPECTED,'scope_binding_mismatch')
    check(scope['ledger']['sends']<=4 and len(scope['reservations'])<=4,'scope_send_limit')
    check(Decimal(scope['actual_cost_usd'])<=Decimal('0.12'),'scope_cost_limit')
    case_results=[]; calculated=Decimal(0)
    for case in pack['cases']:
        name=case['run_id']; prefix=name+':'; row={'run_id':name}
        try:
            packet=load(ROOT/case['packet_path']); run=HOME/name; state=RunStore(run).load(); end=load(run/'supervisor-end.json')
            parent=RunStore(PARENT/name).load()
            check(parent['phase']=='stopped_invalid' and parent['stop_reason']=='INVALID_UNKNOWN_SCOPE' and parent['ledger']['sends']==2,prefix+'parent_terminal_changed')
            check(parent['ledger']==packet['inherited_ledger'],prefix+'inherited_ledger_mismatch')
            check(state['ledger']['sends']>=parent['ledger']['sends'] and state['ledger']['sends']<=6,prefix+'case_send_limit')
            check(state['ledger']['active_seconds']>=parent['ledger']['active_seconds'] and state['ledger']['active_seconds']<=600,prefix+'active_time_limit')
            check(all(state['ledger'][k]==parent['ledger'][k] for k in ('tools','reads','searches')),prefix+'unexpected_tool_change')
            check(end.get('reaped') is True and end.get('automatic_retry') is False,prefix+'supervisor_proof_invalid')
            row.update(phase=state['phase'],stop_reason=state.get('stop_reason'),ledger=state['ledger'],parent_phase=parent['phase'],supervisor_reason=end.get('reason'))
            nonce=name+':3';reservation=scope['reservations'].get(nonce);row['reservation']=reservation
            if reservation:
                rawwire=(run/'provider/request-wire.bin').read_bytes()
                check(sha(rawwire)==packet['wire_sha256'] and rawwire==bytes.fromhex(packet['wire_hex']),prefix+'wire_mismatch')
                check(load(run/'provider/request.json')==json.loads(rawwire),prefix+'stored_request_mismatch')
                wire=json.loads(rawwire);text=wire['messages'][1]['content']; projected=json.loads(text)['payload']
                check(projected['context_notes']==packet['projected']['payload']['context_notes'] and projected['excluded_notes']==packet['projected']['payload']['excluded_notes'],prefix+'notes_changed')
                metadata=load(run/'provider/http-metadata.json');row['http_status']=metadata['status']
                raw=(run/'provider/raw-response.json').read_bytes();response=json.loads(raw);row.update(response_sha256=sha(raw),model=response.get('model'),usage=response.get('usage'))
                if reservation['status']=='confirmed':
                    check(reservation.get('usage')==response.get('usage'),prefix+'usage_mismatch')
                    usage=response['usage'];fee=(Decimal(usage['prompt_tokens'])*Decimal('0.30')+Decimal(usage['completion_tokens'])*Decimal('1.20'))/Decimal(1000000)
                    calculated+=fee;check(Decimal(reservation['estimated_actual_usd'])==fee,prefix+'fee_mismatch')
                    check(response.get('model') in ('deepseek-flash','DeepSeek-V4.1-Flash-1017'),prefix+'confirmed_model_mismatch')
                if state['phase'] in ('reviewed','stopped_review'):
                    choice=response['choices'][0];reply=json.loads(choice['message']['content']);review=state['review'];row['decision']=reply['decision']
                    check(state['raw_response_sha256']==sha(raw) and state['wire_sha256']==sha(rawwire),prefix+'terminal_hash_mismatch')
                    check(state['compilation_sha256']==packet['compilation_sha256'] and review['parent_sha256']==digest(packet['claims']),prefix+'claim_binding_mismatch')
                    check(reply['decision']==review['decision'] and reply['reviews']==review['reviews'] and reply['omissions']==review['omissions'],prefix+'review_response_mismatch')
                    check((reply['decision']=='pass' and state['phase']=='reviewed') or (reply['decision']=='revise' and state['phase']=='stopped_review'),prefix+'review_phase_mismatch')
                    check({v['claim_id'] for v in reply['reviews']}=={v['claim_id'] for v in packet['claims']} and len(reply['reviews'])==len(packet['claims']),prefix+'review_coverage_mismatch')
                    if reply['decision']=='pass':check(not reply['omissions'] and not packet['request']['payload']['terminology_flags'],prefix+'invalid_pass')
            else:row['status']='not_reserved'
        except Exception as exc:
            row['audit_error']=type(exc).__name__+': '+str(exc);issues.append(prefix+'audit_error')
        case_results.append(row)
    check(calculated==Decimal(scope['actual_cost_usd']),'scope_total_cost_mismatch')
    result={'audit_version':'recompiled-review-live-audit.1','pack_sha256':EXPECTED,'scope_sends':scope['ledger']['sends'],'scope_pending':scope['pending'],'scope_halted':scope['halted'],'scope_actual_cost_usd':scope['actual_cost_usd'],'recomputed_confirmed_cost_usd':str(calculated),'cases':case_results,'issues':issues,'interpretation':'Reviewer-only model responses; no claim of financial truth or end-to-end B/C success. Pending or missing outputs remain unresolved.'}
    with OUT.open('x',encoding='utf8') as f:json.dump(result,f,ensure_ascii=False,indent=2);f.write('\n')
    print(json.dumps({'output':str(OUT),'issues':issues,'phases':[c.get('phase') for c in case_results]},ensure_ascii=False))

if __name__=='__main__':main()
