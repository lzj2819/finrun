"""Render retained real reading3 reports through actual app JS; never dispatch."""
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
    reports={};runs={}
    for market in ('CN','HK','US'):
        live=Path(sys.argv[2]).resolve()
        report=json.loads((live/(market+'-report.json')).read_text(encoding='utf8'))
        assert report['reading']['schema_version']=='research-reading.3.0' and report['metadata']['model_mode']=='live' and report['formal_report']
        result={'markdown':(live/(market+'-report.markdown')).read_text(encoding='utf8')}
        reports[market]=report
        runs[market]=json.loads((live/(market+'-detail.json')).read_text(encoding='utf8'))['run']
        for suffix,text in [('json',json.dumps(report,ensure_ascii=False,indent=2)),('md',result['markdown'])]:
            (target/(market+'-report.'+suffix)).write_text(text,encoding='utf8',newline='\n')
        (target/(market+'-reading.zip')).write_bytes((live/(market+'-report.zip')).read_bytes())
        for c in report['reading']['charts']:
            for name,key in [('asset_name','svg'),('mobile_asset_name','mobile_svg')]:
                p=target/c[name];p.parent.mkdir(exist_ok=True);p.write_text(c[key],encoding='utf8',newline='\n')
    app=(ROOT/'internal/runtimeapp/web/app.js').read_text(encoding='utf8')
    constants='\n'.join(line for line in app.splitlines() if line.startswith(('const statusNames =','const metricNames =','const fieldNames =','const ruleNames =','const ruleConditions =','const states =')))
    helpers='function node('+app.split('function node(',1)[1].split('function clearInspection()',1)[0]
    script='const $=id=>document.getElementById(id);const errorNames={};const state={authVersion:0};const FINRUN_HISTORY_PRIMARY=false;let apiCalls=0;async function primaryAPI(){apiCalls++;throw Error("Offline fixture forbids API");}\n'+constants+'\n'+helpers
    for name in ('history-research.js','research-reading.js'):script+='\n'+(ROOT/'internal/runtimeapp/web'/name).read_text(encoding='utf8')
    legacy=json.loads((ROOT/'artifacts/validation/report-b28-offline-20261025T104531Z/reports-final-format/CN-report.json').read_text(encoding='utf8'))
    payload=json.dumps({'reports':reports,'legacy':legacy,'runs':runs},ensure_ascii=False).replace('<','\\u003c')
    script+='\nconst fixture='+payload+''';function showReport(market='CN',legacy=false){
      const r=legacy?fixture.legacy:fixture.reports[market];historyResearch.selected=fixture.runs[market].id;
      renderHistoryResearch({market,run:fixture.runs[market],data:{company:r.company,report:r}});
      if(!legacy){const links=document.querySelectorAll('#history-study-detail .download-link');links[0].href=market+'-report.md';links[1].href=market+'-reading.zip';}
    }showReport();'''
    css=(ROOT/'internal/runtimeapp/web/style.css').read_text(encoding='utf8')
    html='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="icon" href="data:,"><title>三市场真实报告 · 本次独立验收</title><style>'+css+'</style><body><main><nav><button onclick="showReport(\'CN\')">茅台</button><button onclick="showReport(\'HK\')">腾讯</button><button onclick="showReport(\'US\')">Apple</button></nav><button id="history-tab" hidden></button><button id="history-study-latest" hidden></button><div id="history-study-list" hidden></div><section id="history-study-detail"></section><details><summary>演示说明</summary><p>本次独立真实模型验收报告使用已冻结财务输入，未导入生产身份A；此预览只读，不创建新任务。</p></details></main><script>'+script+'</script></body></html>'
    (target/'index.html').write_text(html,encoding='utf8',newline='\n')
    manifest={'model_mode':'live','source_mode':'online frozen inputs','preview_model_calls':0,'new_source_requests':0,'deployed':False,'files':{p.relative_to(target).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in target.rglob('*') if p.is_file()}}
    (target/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8',newline='\n')
    print(target)


if __name__=='__main__':asyncio.run(main())
