"""Offline current-MDA capacity probe; never enables execution."""
import copy, hashlib, json, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'python'),str(ROOT/'scripts')]
from finrun_agent.evidence_role_adapter import OfficialOfflineCounter,capture,canonical
from finrun_data.sec_retrieval_v4 import item_number
from freeze_evidence_role_requests import project_request

def load(p): return json.loads(p.read_text(encoding='utf8'))
def write(p,x):
 with p.open('xb') as f: f.write(canonical(x))
def main():
 out=ROOT/'artifacts/validation/financial-evidence-b-admission-20261102-r1'
 out.mkdir(exist_ok=False)
 counter=OfficialOfflineCounter(); results={}
 for ticker in ('AAPL','MSFT'):
  run=ROOT/'artifacts/validation/financial-evidence-stages234-20261101-r4'/f'{ticker}-run'
  manifest=load(run/'manifest.json'); doc=manifest['documents'][-1]; sha=doc['raw_sha256']
  candidate=load(ROOT/'artifacts/validation/financial-evidence-semantic-20261102-r3'/ticker/'B_candidate.json')
  blocks=[b for b in candidate['evidence'] if b['document_sha256']==sha and item_number(b['section_path'][0])=='7']
  assert blocks and len({b['block_id'] for b in blocks})==len(blocks)
  dest=out/ticker; dest.mkdir()
  spec={'experiment':'B_current_MDA','document_sha256':sha,'accession':doc['accession'],'allowed_block_ids':[b['block_id'] for b in blocks], 'evidence':blocks,'source_candidate_sha256':hashlib.sha256(canonical(candidate)).hexdigest(),'scope':'latest filing indexed Item 7 blocks, two period numeric facts remain separately frozen','live_execution_allowed':False}
  write(dest/'spec.json',spec)
  last=load(sorted((run/'events').glob('*.json'))[-1]); measurements=[]
  for tr in (last['state']['trace'][0],last['state']['trace'][1],last['state']['trace'][-1]):
   request=copy.deepcopy(tr['request'])
   request['payload']['current_mda_full_blocks']=blocks
   request=project_request(request)
   wire,m=capture(tr['role'],request,counter)
   m['description']='historical mock trace payload plus entire latest MDA; conservative probe, not validated future request'
   m['wire_sha256']=hashlib.sha256(wire).hexdigest()
   write(dest/(tr['role']+'-request.json'),request)
   write(dest/(tr['role']+'-measurement.json'),m)
   measurements.append(m)
  results[ticker]={'blocks':len(blocks),'document_sha256':sha,'measurements':measurements}
 write(out/'manifest.json',{'experiment':'B_current_MDA','status':'offline_probe_only_not_admitted','results':results,'prior_B_full':'remains failed','prior_two_period_B_MDA':'not established','live_execution_allowed':False})
 print(json.dumps(results,ensure_ascii=False))
if __name__=='__main__': main()
