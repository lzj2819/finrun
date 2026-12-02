"""Create fresh mock-only reader 2.0 reports and the actual application UI preview."""
import asyncio
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'python'),str(ROOT/'scripts')]
from build_research28_fixtures import build
from finrun_agent.research_v28.markdown import bundle


async def main():
    target=Path(sys.argv[1]).resolve();target.mkdir(parents=True,exist_ok=False)
    reports={}
    for market in ('CN','HK','US'):
        result=(await build(market,reading_version='research-reading.2.0'))[6]
        report=result['report'];reports[market]=report
        for suffix,text in [('json',json.dumps(report,ensure_ascii=False,indent=2)),('md',result['markdown'])]:
            (target/(market+'-report.'+suffix)).write_text(text,encoding='utf8',newline='\n')
        (target/(market+'-reading.zip')).write_bytes(bundle(report))
        for c in report['reading']['charts']:
            for name,key in [('asset_name','svg'),('mobile_asset_name','mobile_svg')]:
                p=target/c[name];p.parent.mkdir(exist_ok=True);p.write_text(c[key],encoding='utf8',newline='\n')
    app=(ROOT/'internal/runtimeapp/web/app.js').read_text(encoding='utf8')
    constants='\n'.join(line for line in app.splitlines() if line.startswith(('const statusNames =','const metricNames =','const fieldNames =','const ruleNames =','const ruleConditions =','const states =')))
    helpers='function node('+app.split('function node(',1)[1].split('function clearInspection()',1)[0]
    script='const $=id=>document.getElementById(id);const errorNames={};const state={authVersion:0};const FINRUN_HISTORY_PRIMARY=false;let apiCalls=0;async function primaryAPI(){apiCalls++;throw Error("Offline fixture forbids API");}\n'+constants+'\n'+helpers
    for name in ('history-research.js','research-reading.js'):script+='\n'+(ROOT/'internal/runtimeapp/web'/name).read_text(encoding='utf8')
    legacy=json.loads((ROOT/'artifacts/validation/report-b28-offline-20261025T104531Z/reports-final-format/CN-report.json').read_text(encoding='utf8'))
    payload=json.dumps({'reports':reports,'legacy':legacy},ensure_ascii=False).replace('<','\\u003c')
    script+='\nconst fixture='+payload+''';function showReport(market='CN',legacy=false){
      const r=legacy?fixture.legacy:fixture.reports[market];historyResearch.selected='h-offline-browser';
      renderHistoryResearch({market,run:{id:'h-offline-browser',code:r.company.code,status:'succeeded',created_at:'2026-10-26T00:00:00Z',model_budget_used:3,active_elapsed_us:0},data:{company:r.company,report:r}});
      if(!legacy){const links=document.querySelectorAll('#history-study-detail .download-link');links[0].href=market+'-report.md';links[1].href=market+'-reading.zip';}
    }showReport();'''
    css=(ROOT/'internal/runtimeapp/web/style.css').read_text(encoding='utf8')
    html='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="icon" href="data:,"><title>三市场读者报告 · 离线模拟</title><style>'+css+'</style><body><main><p>离线模拟预览，未部署，未调用真实模型。</p><nav><button onclick="showReport(\'CN\')">茅台</button><button onclick="showReport(\'HK\')">腾讯</button><button onclick="showReport(\'US\')">Apple</button></nav><button id="history-tab" hidden></button><button id="history-study-latest" hidden></button><div id="history-study-list" hidden></div><section id="history-study-detail"></section></main><script>'+script+'</script></body></html>'
    (target/'index.html').write_text(html,encoding='utf8',newline='\n')
    manifest={'model_mode':'mock','source_mode':'online frozen inputs','live_model_calls':0,'new_source_requests':0,'deployed':False,'files':{p.relative_to(target).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in target.rglob('*') if p.is_file()}}
    (target/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8',newline='\n')
    print(target)


if __name__=='__main__':asyncio.run(main())
