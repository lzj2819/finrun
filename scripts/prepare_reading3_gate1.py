"""Prepare immutable gate1 proposal and source bindings. Never approves or runs live."""
from pathlib import Path
import hashlib,json
ROOT=Path(__file__).resolve().parents[1]
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def main():
 agent_path=ROOT/'artifacts/validation/history-agent-image-20261026T080809Z.json'
 runtime_path=ROOT/'artifacts/validation/history-runtime-image-20261026T081908Z.json'
 payload_path=ROOT/'docs/evidence/agent-a28-reading3-live-payload-review-20261026T081512Z-1d9f06.json'
 agent=json.loads(agent_path.read_text(encoding='utf8'));runtime=json.loads(runtime_path.read_text(encoding='utf8'));payload=json.loads(payload_path.read_text(encoding='utf8'))
 assert agent['result']==runtime['result']=='pass'
 assert all(sha(ROOT/p)==h for d in (agent,runtime) for p,h in d['source_sha256'].items())
 assert sum(len(c['examples']) for c in payload['cases'])==21
 assert all(sha(ROOT/e['path'])==e['sha256'] for c in payload['cases'] for e in c['examples'])
 implementation={**agent['source_sha256'],**runtime['source_sha256']}
 extras=['scripts/run_reading3_live.py','scripts/prepare_reading3_live_review.py','scripts/check_research_acceptance.py','scripts/research28_local_provider.py','internal/runtimeapp/research28_reading3_live_test.go','internal/runtimeapp/research_e2e_test.go','contracts/schemas/research-reader3.schema.json','tests/python/test_research_reader_v3.py','tests/python/test_research28_live_gate.py','internal/worker/research_test.go','internal/taskstore/history_live_test.go']
 implementation.update({p:sha(ROOT/p) for p in extras})
 proposal={'approved':False,'gate1_pending':True,'scope':'agent-a28-reading3-live-20261026','max_runs':3,'max_sends_reserved':18,'per_run_max_sends':6,'per_run_active_seconds':600,'max_output_tokens':393216,'endpoint':payload['endpoint'],'model':payload['model'],'image_id':agent['image_id'],'runtime_image_id':runtime['image_id'],'review':payload_path.relative_to(ROOT).as_posix(),'review_sha256':sha(payload_path),'agent_build':agent_path.relative_to(ROOT).as_posix(),'agent_build_sha256':sha(agent_path),'runtime_build':runtime_path.relative_to(ROOT).as_posix(),'runtime_build_sha256':sha(runtime_path),'excluded_scopes':['agent-a27-live-20261025','agent-a28-reader-live-20261026','agent-a28-reader-recovery-live-20261026'],'implementation_sha256':implementation,'approval_target':'docs/evidence/agent-a28-reading3-live-approved-20261026.json','notes':'Proposal only. Main-agent gate1 must create a separate approved immutable file. Gate2 production cutover is separate.'}
 p=ROOT/'docs/evidence/agent-a28-reading3-live-approval-proposal-20261026.json'
 with p.open('x',encoding='utf8') as out:out.write(json.dumps(proposal,ensure_ascii=False,indent=2)+'\n')
 packet={'status':'awaiting reading-focus completion and main-agent gate1','approval_proposal':p.relative_to(ROOT).as_posix(),'approval_proposal_sha256':sha(p),'image_inputs_current':True,'payloads_verified':21,'implementation_files':len(implementation),'host':'artifacts/validation/reading3-host-20261026T080902Z-576c3e/result.json','pg':'artifacts/validation/i1-history-pg-20261026T081108Z-babb9d/manifest.json','live_gate':'artifacts/validation/agent-a1-acceptance-20261026T083054Z-c6d626/manifest.json','reading_focus':'running; final immutable index follows','test_only_delta_note':'Original host/PG preceded final test-only trace/code/schema assertions. Final live-gate compiled and passed those exact tests. Runtime/Agent image source inputs remain unchanged.','model_calls':0,'source_requests':0,'cutover_authorized_by_packet':False}
 p=ROOT/'docs/evidence/reading3-gate1-package-draft-20261026.json'
 with p.open('x',encoding='utf8') as out:out.write(json.dumps(packet,ensure_ascii=False,indent=2)+'\n')
 print(json.dumps({'packet':p.relative_to(ROOT).as_posix(),'implementation_files':len(implementation),'image_sources_match':True}))
if __name__=='__main__':main()
