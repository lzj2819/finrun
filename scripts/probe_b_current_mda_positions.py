"""Compact latest-MDA offline capacity candidate; never executes a model."""
import copy, hashlib, json, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'python'),str(ROOT/'scripts')]
from finrun_agent.evidence_role_adapter import OfficialOfflineCounter,capture,canonical
from compact_evidence_stage5 import pack

def load(p): return json.loads(p.read_text(encoding='utf8'))
def write(p,x):
 with p.open('xb') as f:f.write(canonical(x))
def main():
 out=ROOT/'artifacts/validation/financial-evidence-b-admission-20261102-r3';out.mkdir(exist_ok=False)
 counter=OfficialOfflineCounter(); results={}
 for ticker in ('AAPL','MSFT'):
  src=load(ROOT/'artifacts/validation/financial-evidence-b-admission-20261102-r1'/ticker/'spec.json')
  blocks=src['evidence']; aliases={f'E{i:04d}':b['evidence_ref'] for i,b in enumerate(blocks,1)}
  reverse={v:k for k,v in aliases.items()}; view=[]
  for i,b in enumerate(blocks,1):
   row={'ref':f'E{i:04d}'}
   for key in ('type','source_text','parse_status','source_links','table_structure','table_context','unit_context','footnote_context','period_context'):
    if key in b: row[key]=copy.deepcopy(b[key])
   table=row.get('table_structure')
   if table:
    for cell in table['semantic_cells']:
     text=cell[2]; pos=row['source_text'].find(text) if text else -1
     if pos>=0: cell[2]={'source_span':[pos,pos+len(text)]}
   view.append(row)
  dest=out/ticker;dest.mkdir();write(dest/'aliases.json',{'D1':src['document_sha256'],'evidence_refs':aliases})
  write(dest/'model-evidence.json',view)
  run=ROOT/'artifacts/validation/financial-evidence-stages234-20261101-r4'/f'{ticker}-run'
  tr=load(sorted((run/'events').glob('*.json'))[-1])['state']['trace']; samples=[tr[0],tr[1],tr[-1]]; measurements=[]
  for sample in samples:
   role=sample['role']; old=sample['request']; p=old['payload']; data={k:copy.deepcopy(p[k]) for k in ('facts','calculations','comparability') if k in p}
   data['questions']=copy.deepcopy(tr[1]['request']['payload']['questions'])
   data['scope']={'document':'D1','coverage':'latest filing complete indexed Item 7 blocks','count':len(view),'warning':'D1 latest MDA only; fact data may reference two frozen filings; do not infer absent evidence.'}
   if role!='planner':data['evidence']=view
   if role=='reviewer':
    claims=copy.deepcopy(p['claims'])
    for claim in claims:
     claim['evidence_refs']=[reverse[r] for r in claim.get('evidence_refs',[]) if r in reverse]
    data['claims']=claims;data['fixture_notice']='historical mock claims, references outside D1 removed; do not treat as validated conclusions'
   request={k:copy.deepcopy(v) for k,v in old.items() if k!='payload'}
   request['payload']={'encoding':'reversible-dictionary.1','decode_instructions':'keys are field names indexed by numeric object keys; objects containing only ~ index strings; recursively decode. D1 is latest document. Evidence references are E identifiers; preserve them exactly in evidence_refs. Unknown remains unknown. Table semantic_defaults apply except semantic_exceptions. Cell text objects source_span are zero-based half-open character offsets into that block source_text; exact substring is the text.','packed':pack(data)}
   wire,m=capture(role,request,counter);m['wire_sha256']=hashlib.sha256(wire).hexdigest();m['fixture']='offline historical mock facts and claims; no model sends'
   write(dest/(role+'-request.json'),request);write(dest/(role+'-measurement.json'),m);measurements.append(m)
  results[ticker]={'measurements':measurements,'block_count':len(view),'document_sha256':src['document_sha256']}
 write(out/'manifest.json',{'experiment':'B_current_MDA','status':'offline_candidate_not_authorized','results':results,'live_execution_allowed':False})
 print(json.dumps(results,ensure_ascii=False))
if __name__=='__main__':main()
