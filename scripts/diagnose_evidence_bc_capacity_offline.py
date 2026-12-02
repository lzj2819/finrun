import sys,json,uuid
from pathlib import Path
sys.path.insert(0,'python')
from finrun_agent.evidence_run_store import RunStore
from finrun_agent.evidence_acceptance import AcceptanceWorkflow,MdaRetrieval,PROMPTS,BOUNDARY,VERSION
from finrun_agent.evidence_acceptance_projection import project_request
from finrun_agent.evidence_role_adapter import OfficialOfflineCounter,capture,encode
from finrun_data.sec_retrieval_v4 import RetrievalSession
p=Path('artifacts/acceptance/evidence-current-mda-bc-continuation-20261103-r1/MSFT-B_current_MDA')
load=lambda x:json.loads(x.read_text(encoding='utf8'))
m=load(p/'manifest.json'); state=load(p/'events/000018.json')['state']; case=next(c for c in load(Path('artifacts/validation/financial-evidence-bc-continuation-20261103-r1/pack.json'))['cases'] if c['run_id']==m['run_id'])
temp=Path('artifacts/validation/continuation-diagnostic')/uuid.uuid4().hex; s=RunStore(temp);s.create(m,state)
indices=[load(Path(r['path'])) for r in m['indices']]
def factory(**kw): return MdaRetrieval(RetrievalSession(indices,m['frozen']['index_hashes'],m['frozen']['document_periods'],fiscal_years={d['raw_sha256']:d['fiscal_year'] for d in m['documents']},**kw),case['allowed'])
w=AcceptanceWorkflow(s,factory,None,None,None,None)
payload={'facts':w.facts,'calculations':w.calculations,'evidence':w.retrieval.catalog(),'questions':state['questions'],'previous_claims':state['claims'],'review':state['review'],'coverage':w.coverage_for_model(),'tool_results':state['tool_results'],'documents':m['documents'],'comparability':m['comparability'],'operation_constraints':{'document_sha256':max(m['documents'],key=lambda d:d['report_period'])['raw_sha256'],'search_section':'Item 7','allowed_operations':['search','read_context','get_table'],'scope':'Only current MDA explanations; two-period program numbers remain frozen. Other chapters and read_section are outside this acceptance tool scope.'}}
r={'version':VERSION,'role':'analyst','system':PROMPTS['analyst'],'instruction_boundary':BOUNDARY,'frozen':w.frozen,'payload':payload}; pr,aliases=project_request(r); counter=OfficialOfflineCounter(); wire,measure=capture('analyst',pr,counter)
out=Path('artifacts/validation/continuation-capacity-diagnostic-20261103-r1');out.mkdir(exist_ok=False);(out/'blocked-wire.json').write_bytes(wire);(out/'blocked-projected.json').write_text(json.dumps(pr,ensure_ascii=False),encoding='utf8')
def size(v): return len(json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode())
fields={k:{'bytes':size(v),'standalone_tokens':counter.count([{'role':'user','content':json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':'))}])} for k,v in pr['payload'].items()}
(out/'measure.json').write_text(json.dumps({'total':measure,'payload_fields':fields},ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps({'total':measure,'fields':fields},ensure_ascii=False))
