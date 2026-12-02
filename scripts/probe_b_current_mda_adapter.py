"""Compact latest-MDA offline capacity candidate; never executes a model."""
import copy, hashlib, json, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'python'),str(ROOT/'scripts')]
from finrun_agent.evidence_role_adapter import OfficialOfflineCounter,capture,canonical
from compact_evidence_stage5 import pack
from finrun_agent.evidence_mda_alias_projection import project_catalog

def load(p): return json.loads(p.read_text(encoding='utf8'))
def write(p,x):
 with p.open('xb') as f:f.write(canonical(x))
def main():
 out=ROOT/'artifacts/validation/financial-evidence-b-admission-20261102-r6';out.mkdir(exist_ok=False)
 counter=OfficialOfflineCounter(); results={}
 for ticker in ('AAPL','MSFT'):
  src=load(ROOT/'artifacts/validation/financial-evidence-b-admission-20261102-r1'/ticker/'spec.json')
  raw=load(ROOT/'artifacts/validation/financial-evidence-stage5-preparation-20261102-r1/comparison-pack-r7'/ticker/'B_candidate.json')['evidence']
  allowed=set(src['allowed_block_ids']); blocks=[b for b in raw if b['document_sha256']==src['document_sha256'] and b['block_id'] in allowed]
  assert len(blocks)==len(allowed)
  catalog={b['document_sha256']+':'+b['block_id']:{'block':b} for b in blocks}
  view,aliases=project_catalog(catalog); reverse={v:k for k,v in aliases.items()}
  dest=out/ticker;dest.mkdir();write(dest/'aliases.json',{'D1':src['document_sha256'],'evidence_refs':aliases})
  write(dest/'model-evidence.json',view)
  run=ROOT/'artifacts/validation/financial-evidence-stages234-20261101-r4'/f'{ticker}-run'
  tr=load(sorted((run/'events').glob('*.json'))[-1])['state']['trace']; samples=[tr[0],tr[1],tr[-1]]; measurements=[]
  for sample in [samples[0],samples[1],samples[1],samples[2]]:
   role=sample['role']; part=1+sum(m['role']=='analyst' for m in measurements) if role=='analyst' else None; label=role+str(part) if part else role; old=sample['request']; p=old['payload']; data={k:copy.deepcopy(p[k]) for k in ('facts','calculations','comparability') if k in p}
   data['questions']=copy.deepcopy(tr[1]['request']['payload']['questions'])
   data['scope']={'document':'D1','coverage':'latest filing complete indexed Item 7 blocks','count':len(view),'warning':'D1 latest MDA only; fact data may reference two frozen filings; do not infer absent evidence.'}
   if role=='analyst':
    midpoint=(len(view)+1)//2; data['evidence']=view[:midpoint] if part==1 else view[midpoint:]; data['scope']['batch']=[part,2]; data['scope']['coverage']='this batch contains only the listed blocks; both batches together cover full latest Item 7'
   if role=='reviewer': data['evidence']=[]; data['scope']['coverage']='mock review fixture without source evidence; findings cannot establish source validity'
   if role=='reviewer':
    claims=copy.deepcopy(p['claims'])
    for claim in claims:
     claim['evidence_refs']=[reverse[r] for r in claim.get('evidence_refs',[]) if r in reverse]
    data['claims']=claims; cited={r for claim in claims for r in claim.get('evidence_refs',[])}; data['evidence']=[row for row in view if row['ref'] in cited]; data['scope']['coverage']='only supplied cited blocks, not full Item 7'; data['fixture_notice']='historical mock claims, references outside D1 removed; do not treat as validated conclusions'
   request={k:copy.deepcopy(v) for k,v in old.items() if k!='payload'}
   request['payload']={'encoding':'reversible-dictionary.1','decode_instructions':'keys are field names indexed by numeric object keys; objects containing only ~ index strings; recursively decode. D1 is latest document. Evidence references are E identifiers; preserve them exactly in evidence_refs. Unknown remains unknown. Table semantic_defaults apply except semantic_exceptions.','packed':pack(data)}
   wire,m=capture(role,request,counter);m['wire_sha256']=hashlib.sha256(wire).hexdigest();m['fixture']='offline historical mock facts and claims; no model sends'
   write(dest/(label+'-request.json'),request);write(dest/(label+'-measurement.json'),m);measurements.append(m)
  results[ticker]={'measurements':measurements,'block_count':len(view),'document_sha256':src['document_sha256']}
 write(out/'manifest.json',{'experiment':'B_current_MDA','status':'offline_candidate_not_authorized','results':results,'live_execution_allowed':False})
 print(json.dumps(results,ensure_ascii=False))
if __name__=='__main__':main()
