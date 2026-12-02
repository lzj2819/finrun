"""Read-only source inventory; no private configuration, services or network."""
from pathlib import Path
import json,hashlib,re,datetime as dt
ROOT=Path(__file__).resolve().parents[1]
def main():
    rows=[];imports={}
    for root in ['cmd','internal','python','contracts','deploy']:
        for p in sorted((ROOT/root).rglob('*')):
            if not p.is_file() or '__pycache__'in p.parts or p.suffix not in {'.go','.py','.js','.css','.html','.sql','.json','.yaml','.txt','.lock'}:continue
            if p.name.endswith('_test.go'):continue
            text=p.read_text('utf8');name=p.relative_to(ROOT).as_posix();rows.append({'path':name,'lines':len(text.splitlines()),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
            if p.suffix=='.go':
                refs=sorted(set(re.findall(r'"(finrun/internal/[^"\n]+)"',text)))
                if refs:imports[name]=refs
    r={'scope':'Static source inventory only; import edges are not a complete call graph or bug proof.','generated_at':dt.datetime.now(dt.timezone.utc).isoformat(),'network_calls':0,'private_configuration_read':False,'files':rows,'go_internal_imports':imports}
    p=ROOT/'artifacts/refactor/architecture-baseline-20261016.json';p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(r,ensure_ascii=False,indent=2)+'\n','utf8');print(json.dumps({'files':len(rows),'output':p.relative_to(ROOT).as_posix()}))
if __name__=='__main__':main()
