"""Rebuild published controlled reports; never source/model calls or publication."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'python'))
from finrun_agent.research_v27.tools import ResearchToolSession
from finrun_agent.research_v27.reporting import candidate
from finrun_tools.history_metrics import digest


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--folder',required=True);args=parser.parse_args()
    folder=(ROOT/args.folder).resolve();assert folder.is_relative_to(ROOT/'artifacts/validation')
    manifest_path=folder/'manifest.json';manifest=json.loads(manifest_path.read_text('utf-8'))
    assert manifest['result']=='pass' and manifest['external_model_calls']==0
    cases=[]
    for name,market in [('CN-pause','CN'),('HK','HK'),('US','US')]:
        path=folder/(name+'-report.json');published=json.loads(path.read_text('utf-8'))
        assert published['schema_version']=='history-report.2.7' and published['formal_report'] and published['status']=='published'
        assert published['metadata']['model_mode']=='mock'
        frozen=json.loads((folder/'fixtures'/(market+'.json')).read_text('utf-8'))
        assert digest(frozen)==published['input_hash']
        session=ResearchToolSession.from_snapshot(frozen,snapshot_id=published['metadata']['run_id'],input_hash=published['input_hash'])
        rebuilt=candidate(session,{'documents':published['research'],'tool_results':published['tool_results'],'metadata':published['metadata']})
        normalized={k:v for k,v in published.items() if k!='published_at'}
        normalized.update(formal_report=False,status='validated_candidate')
        assert normalized==rebuilt['report']
        source=published['research']['reviewer']['source']
        assert source['node_refs']=={k:published['metadata']['node_refs'][k] for k in ('planner','analyst')}
        assert source['model_ref'] in published['metadata']['model_refs']
        markdown_path=folder/(name+'-reconstructed.markdown')
        with markdown_path.open('x',encoding='utf-8',newline='\n') as out:out.write(rebuilt['markdown'])
        cases.append({'market':market,'run_id':published['metadata']['run_id'],'report':path.name,'report_sha256':sha(path),
            'exact_published_json_rebuild':True,'source_binding_verified':True,'review_status':published['research']['reviewer']['status'],
            'period_count':len(published['periods']),'metric_cells':sum(len(p['metrics']) for p in published['periods']),
            'statements':len(published['research']['analyst']['statements']),
            'reconstructed_markdown':markdown_path.name,'reconstructed_markdown_sha256':sha(markdown_path),
            'note':'Markdown export availability was checked in Go. This artifact is a reconstruction, not a byte comparison against the exported Markdown.'})
    record={'result':'pass','synthetic':True,'external_model_calls':0,'external_source_requests':0,
        'acceptance_manifest_sha256':sha(manifest_path),'cases':cases,
        'source_sha256':{p.relative_to(ROOT).as_posix():sha(p) for p in [*(ROOT/'python/finrun_agent/research_v27').glob('*.py'),Path(__file__).resolve()]}}
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:6]
    output=folder/('report-rebuild-'+stamp+'.json')
    with output.open('x',encoding='utf-8') as out:json.dump(record,out,ensure_ascii=False,indent=2);out.write('\n')
    print(json.dumps({'result':'pass','evidence':output.relative_to(ROOT).as_posix(),'reports_rebuilt':len(cases),'external_model_calls':0}))


if __name__=='__main__':main()
