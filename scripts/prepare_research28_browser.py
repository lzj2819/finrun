"""Build a zero-network local browser fixture from actual report UI sources."""
from pathlib import Path
import json
import sys
ROOT=Path(__file__).resolve().parents[1]
TARGET=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else ROOT/'artifacts/validation/report-b28-offline-20261025T104531Z/browser'
TARGET.mkdir(exist_ok=False)
app=(ROOT/'internal/runtimeapp/web/app.js').read_text(encoding='utf-8')
constants='\n'.join(line for line in app.splitlines() if line.startswith(('const statusNames =','const metricNames =','const fieldNames =','const ruleNames =','const ruleConditions =','const states =')))
helpers=app.split('function node(',1)[1].split('function clearInspection()',1)[0]
helpers='function node('+helpers
script="const $=id=>document.getElementById(id);const errorNames={};const state={authVersion:0};const FINRUN_HISTORY_PRIMARY=false;let apiCalls=0;async function primaryAPI(){apiCalls++;throw Error('Offline fixture forbids API');}\n"+constants+'\n'+helpers
script+='\n'+(ROOT/'internal/runtimeapp/web/history-research.js').read_text(encoding='utf-8')+'\n'+(ROOT/'internal/runtimeapp/web/research-reading.js').read_text(encoding='utf-8')
reports={m:json.loads((TARGET.parent/'reports-final'/(m+'-report.json')).read_text(encoding='utf-8')) for m in ('CN','HK','US')}
legacy=json.loads((ROOT/'artifacts/validation/agent-a27-live-20261025T071316Z-b61cf3/CN-report.json').read_text(encoding='utf-8-sig'))
payload=json.dumps({'reports':reports,'legacy':legacy},ensure_ascii=False).replace('<','\u003c')
script+='\nconst fixture='+payload+";function showReport(market='CN',legacy=false){const r=legacy?fixture.legacy:fixture.reports[market];renderHistoryResearch({market,run:{id:'h-offline-browser',code:r.company.code,status:'succeeded',created_at:'2026-10-25T00:00:00Z',model_budget_used:3,active_elapsed_us:0},data:{company:r.company,report:r}});}showReport();"
css=(ROOT/'internal/runtimeapp/web/style.css').read_text(encoding='utf-8')
html='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>报告生成2.8离线验证</title><style>'+css+'</style><body><main><p>离线受控网页检查；不连接生产服务</p><button id="history-tab" hidden></button><button id="history-study-latest" hidden></button><div id="history-study-list" hidden></div><section id="history-study-detail"></section></main><script>'+script+'</script></body></html>'
(TARGET/'fixture.html').write_text(html,encoding='utf-8')
print(json.dumps({'fixture':str(TARGET/'fixture.html'),'script_bytes':len(script.encode('utf-8'))},ensure_ascii=False))
