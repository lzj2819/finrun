"use strict";
const historyState = {active:false, selected:"", timer:null, generation:0, request:null, busy:false, signature:""};
function renderBalanceChecks(root, result) {
  if (!result || !Array.isArray(result.checks)) return;
  const labels = {exact_balance:"资产与负债加权益精确相等", missing_input:"缺少必要字段", incompatible_currency_or_period:"币种或期间不一致", common_consolidated_scope_unproven:"合并口径无法确认", difference_requires_precision_review:"存在差额，来源舍入精度未确认"};
  const section = node("section", null, "status-note");
  section.append(node("h3", "资产负债表核对"), node("p", "根据当前冻结数据重新计算，仅供核实；无法评估不表示错误。"));
  for (const check of result.checks) {
    const suffix = check.delta !== null ? " · 差额 " + check.delta + " " + (check.currency || "") : "";
    section.append(node("p", check.period_end + " · " + (labels[check.reason] || "无法评估") + suffix));
  }
  root.append(section);
}
Object.assign(fieldNames,{operating_cost:"营业成本",current_assets:"流动资产",current_liabilities:"流动负债",accounts_receivable:"应收账款",inventory:"存货",capital_expenditure:"资本支出",total_equity:"股东权益",noncurrent_liabilities_due_one_year:"一年内到期非流动负债"});
function resetHistory(){if(FINRUN_HISTORY_PRIMARY&&typeof primaryPages!=="undefined")primaryPages.current=null;$("company-section")?.replaceChildren();if(typeof resetHistoryMonitors==="function")resetHistoryMonitors();if(typeof resetHistoryResearch==="function")resetHistoryResearch();clearTimeout(historyState.timer);historyState.generation++;historyState.active=false;historyState.selected="";historyState.signature="";$("history-view").hidden=true;$("history-tab").classList.remove("selected");$("history-tab").setAttribute("aria-pressed","false");$("history-list").replaceChildren();$("history-detail").replaceChildren(node("p","选择市场和证券代码开始查看。"));}
function historyView(){if(FINRUN_HISTORY_PRIMARY){navigatePrimaryPage("history");return;}showWorkspaceView("research",false);stopPolling();historyState.active=true;$("research-view").hidden=true;$("history-view").hidden=false;for(const id of ["research-tab","monitors-tab"]){$(id).classList.remove("selected");$(id).setAttribute("aria-pressed","false")};$("history-tab").classList.add("selected");$("history-tab").setAttribute("aria-pressed","true");historyPoll();}
async function historyPoll(){clearTimeout(historyState.timer);let poll=true;const gen=++historyState.generation,auth=state.authVersion;if(!state.user||!historyPageActive("history"))return;try{const out=await api("/v1/history/queries");if(gen!==historyState.generation||auth!==state.authVersion)return;const list=$("history-list");list.replaceChildren();for(const q of out.queries){const b=node("button",null,"task-card");b.type="button";b.append(node("strong",q.market+" · "+q.run.code),runBadge(q.run),node("small",stamp(q.run.created_at)));b.addEventListener("click",()=>{historyState.selected=q.run.id;historyState.signature="";historyPoll()});list.append(b)}if(historyState.selected){const q=await api("/v1/history/queries/"+encodeURIComponent(historyState.selected));if(gen!==historyState.generation||auth!==state.authVersion)return;if(q.data?.quick_status&&q.data.disclosure_status!=="preparing"&&!out.queries.some(item=>["queued","starting","running"].includes(item.run.status)))poll=false;const sig=JSON.stringify(q);if(sig!==historyState.signature){historyState.signature=sig;renderHistory(q)}}message("history-message","");}catch(err){if(gen===historyState.generation&&auth===state.authVersion)message("history-message",err.message,true)}finally{if(poll&&gen===historyState.generation&&historyPageActive("history")&&state.user)historyState.timer=setTimeout(historyPoll,2000)}}
async function submitHistory(refresh=false,version="",quick=false){if(historyState.busy)return;const market=$("history-market").value,code=$("history-code").value.trim();if(!code){message("history-message","请填写证券代码。",true);return}const body={market,code,refresh};if(version)body.version=version;if(quick)body.quick=true;const fingerprint=JSON.stringify(body);if(!historyState.request||historyState.request.fingerprint!==fingerprint)historyState.request={fingerprint,key:crypto.randomUUID()};body.request_key=historyState.request.key;historyState.busy=true;$("history-submit").disabled=true;$("history-force").disabled=true;const auth=state.authVersion;try{const out=await api("/v1/history/queries",{method:"POST",body});if(auth!==state.authVersion)return;historyState.selected=out.query.run.id;historyState.signature="";historyState.request=null;await historyPoll()}catch(err){if(auth===state.authVersion)message("history-message",err.code==="invalid_input"?"请核对所选市场和证券代码。":err.message,true)}finally{historyState.busy=false;$("history-submit").disabled=false;$("history-force").disabled=false}}
function historyFieldNote(f){
 if(f.value_decimal!==null){
  const basis=f.period_basis==="instant"?"期末余额":f.period_start?"自 "+f.period_start+" 起":"期间发生额";
  return [f.currency,basis].filter(Boolean).join(" · ");
 }
 return ({
  source_null:"来源未填报",source_placeholder:"来源未提供金额",source_field_absent:"未取得对应科目",
  source_field_ambiguous:"有多条同名科目",source_fact_ambiguous:"同一期有多个金额",
  source_currency_ambiguous:"无法确认唯一币种",total_revenue_unconfirmed:"无法核实收入总额",
  duration_start_unconfirmed:"无法核实累计起始日"
 })[f.missing_reason]||"未取得可核实的金额";
}
function historyFailureMessage(code){
 const reason={
  DATA_PERIOD_MISMATCH:"来源明细与报告日期不一致，已停止合并。请核对公司公告中的财期。",
  SOURCE_RESPONSE_TOO_LARGE:"来源返回的数据超过处理上限，未使用截断数据计算。",
  DATA_SCOPE_UNCONFIRMED:"报表口径或币种无法核实，已停止计算。",
  DATA_IDENTITY_MISMATCH:"数据中的公司或证券代码不一致，已停止计算。",
  HISTORY_STORAGE_FULL:"本地报告存储空间不足，请检查存储用量。",
  SOURCE_FORMAT_CHANGED:"来源数据格式有变化，当前无法安全解析。",
  HISTORY_PERIOD_UNCONFIRMED:"来源缺少可核实的报告期间，未推算日期。",
  DATA_VERSION_AMBIGUOUS:"同一期有多个候选版本，无法确认唯一报表。",
  REVISION_DATA_UNCONFIRMED:"最新公告涉及修订，暂时无法确认相应的三表数据。",
  LATEST_DATA_PENDING:"已发现新公告，三表数据尚未同步。可稍后更新。",
  HISTORY_NOT_FOUND:"未找到可核实的历史报表。",
  SOURCE_RATE_LIMITED:"来源暂时限制访问，请稍后再试。",
  SOURCE_ACCESS_DENIED:"来源拒绝访问，已停止本次查询。",
  SOURCE_TRANSPORT_FAILED:"暂时无法连接数据来源，请稍后再试。",
  SOURCE_TIMEOUT:"本次取数超时，请稍后再试。"
 }[code]||"此次取数未完成，未用旧缓存代替结果。";
 return reason+" 可从公司页打开已有版本。";
}
function renderHistory(q){let root=$("history-detail");root.classList.remove("empty-state");root.replaceChildren(node("h2",q.market+" · "+q.run.code),runBadge(q.run),node("p","模型发送："+q.run.model_budget_used));if(["queued","starting","running"].includes(q.run.status)){const cancel=node("button","取消查看","text-button");cancel.addEventListener("click",async()=>{try{await api("/v1/history/queries/"+q.run.id+"/cancel",{method:"POST",body:{}});historyPoll()}catch(err){message("history-message",err.message,true)}});root.append(cancel)}if(q.run.status==="failed")root.append(node("p",historyFailureMessage(q.error_code),"form-message error"));if(FINRUN_HISTORY_PRIMARY&&q.run.status==="failed"&&!q.data){
 root.append(companyButton("返回公司页",()=>openCompany(q.market,q.run.code)));
}
if(!q.data)return;const d=q.data;if(FINRUN_HISTORY_PRIMARY)root.append(companyButton("返回公司页",()=>openCompany(q.market,q.run.code,d.company.exchange)));if(d.quick_status){
 renderQuick(root,q);
 if(d.quick_status==="ready"&&d.quick){
  const raw=node("div");
  root.append(readingDetails("原始财务数据与版本",[raw]));
  root=raw;
 }
}
root.append(node("h3",d.company.name),node("p","观察时间："+stamp(d.observed_at)+" · "+({hit:"24 小时内缓存",network:"联网获取",explicit_version:"显式旧版本"}[d.cache_state]||d.cache_state)),node("p","来源质量："+d.quality+" · 映射："+d.mapping_version),node("p","版本："+d.input_hash,"fine-print"));renderBalanceChecks(root,d.quality_checks);if(q.market==="HK")root.append(node("p",d.mapping_version==="sdk-native-seventeen.1"?"旧版本保留来源营业额口径，尚未证实总收入；新建研究时相关指标按 unknown 处理。":"收入仅使用直接证实的来源总额；未取得总额的期间保留缺失。","status-note"));const links=node("div",null,"report-links");for(const format of ["json","csv"]){const a=node("a","导出 "+format.toUpperCase(),"text-button");a.href="/v1/history/queries/"+q.run.id+"/export?format="+format;links.append(a)}const versions=node("button","选择已有版本","text-button");versions.addEventListener("click",async()=>{try{const out=await api("/v1/history/versions?market="+encodeURIComponent(q.market)+"&code="+encodeURIComponent(companyCode(q.market,q.run.code,d.company.exchange)));const list=node("div");for(const v of out.versions){const b=node("button",stamp(v.observed_at)+" · "+v.input_hash.slice(0,12),"text-button");b.addEventListener("click",()=>{$("history-market").value=q.market;$("history-code").value=companyCode(q.market,q.run.code,d.company.exchange);submitHistory(false,v.input_hash)});list.append(b)}versions.replaceWith(list)}catch(err){message("history-message",err.message,true)}});links.append(versions);if(!d.quick_status)links.append(companyButton("生成本版基础速读",()=>{$("history-market").value=q.market;$("history-code").value=companyCode(q.market,q.run.code,d.company.exchange);submitHistory(false,d.input_hash,true)}));const study=node("button",d.research_match?"查看已有研究":"深度研究此版本（调用模型）","text-button");study.addEventListener("click",()=>chooseResearch({query_id:q.run.id},null,d.research_match));if(!d.quick_status)links.append(study);const watch=node("button","开启此证券监测","text-button");watch.addEventListener("click",()=>{if(confirm("首次检查及后续变化可能调用模型，确认关注？"))subscribeHistory(q.run.id,root)});if(!d.quick_status||d.quick_status==="ready")links.append(watch);root.append(links);if(d.quality==="partial")root.append(node("p","部分科目缺少可核实的数据，表中已逐项说明。缺失金额不按零处理，相关指标可能无法计算。","status-note"));const scroller=node("div",null,"history-scroll");const table=node("table",null,"history-table");const head=node("tr");head.append(node("th","期间 / 字段"));for(const p of d.periods)head.append(node("th",p.period_end+" · "+p.report_type));table.append(head);for(const key of Object.keys(d.periods[0]?.fields||{})){const tr=node("tr");tr.append(node("th",fieldNames[key]||key));for(const p of d.periods){const f=p.fields[key],cell=node("td");cell.append(node("div",f.value_decimal===null?"缺失":f.value_decimal),node("small",historyFieldNote(f)));cell.title=[f.source_ref,f.source_field,f.source_label].filter(Boolean).join(" · ");tr.append(cell)}table.append(tr)}scroller.append(table);root.append(scroller,node("h3","来源摘要"));for(const s of d.sources)root.append(node("p",s.id+" · "+s.kind+" · "+s.sha256,"fine-print"));}
$("history-tab").addEventListener("click",historyView);$("history-form").addEventListener("submit",event=>{event.preventDefault();submitHistory()});$("history-force").addEventListener("click",()=>submitHistory(true));$("history-refresh").addEventListener("click",historyPoll);

function renderQuick(root,q){
 const d=q.data,b=d.quick;
 if(!b){
  root.append(node("p",d.quick_status==="display_only"?(d.quick_eligibility==="financial"?"此证券采用金融企业口径，当前仅展示原始数据。":"此版本未能确认非金融行业资格，仅展示原始数据。若为旧版本，可从公司页更新基础速读。"):"速读依据不完整，已保留原始数据。","status-note"));
  return;
 }
 const box=node("article",null,"reading-report reader-v3");
 root.append(box);
 (async()=>{
  if(b.Version!=="finrun-brief.1"||b.SourceHash!==d.input_hash||q.run.model_budget_used!==0||
    await readerDigest({...b,Digest:""})!==b.Digest)throw Error("invalid brief");
  const evidence=new Map();
  for(const s of b.Sources){
   const e=evidence.get(s.Anchor);
   if(e){e.source+=" · "+s.Label+" "+s.Raw+" "+s.Unit;continue;}
   evidence.set(s.Anchor,{label:s.Label,period:s.Period,value:s.Value,raw_value:s.Raw||null,raw_unit:s.Unit,
    currency:s.Currency,source:s.Source,scope:"冻结财务数据"});
  }
  const links=node("div",null,"report-actions");
  for(const [fmt,label] of [["html","网页版"],["brief","Markdown"],["brief_bundle","压缩包"]]){
   const a=node("a",label,"download-link");a.href="/v1/history/queries/"+q.run.id+"/export?format="+fmt;links.append(a);
  }
  if(["available","legacy"].includes(d.disclosure_status)){
   const action=companyButton(d.disclosure_status==="legacy"?"按新口径复核公告（不调用模型）":"查阅同期公告（不调用模型）",async()=>{
    action.disabled=true;
    try{
     await api("/v1/history/queries/"+q.run.id+"/disclosures",{method:"POST",body:{}});
     if(historyState.selected===q.run.id)await historyPoll();
    }catch(err){action.disabled=false;message("history-message",err.message,true)}
   });
   links.append(action);
  }
  const status={preparing:"正在核对公告原文和财期…",delayed:"等待已超过两分钟。可继续阅读速读。若进度没有变化，请双击“检查 FinRun.cmd”确认公告进程是否运行。",failed:"公告获取或校验失败，保留原速读。",no_verified_notes:"本次未获得可核验的原文摘录。"}[d.disclosure_status];
  if(status)links.append(node("p",status,"status-note"));
  if(d.disclosure_status==="delayed")links.append(companyButton("重新检查公告进度",()=>historyPoll()));
  const match=d.research_match;
  links.append(companyButton(match?(match.status==="succeeded"?"阅读已有深度报告":"查看已有研究进度"):"深度研究此版本（调用模型）",
    ()=>chooseResearch({query_id:q.run.id},null,match,!b.Comparison)));
  if(match?.status==="succeeded")links.append(companyButton("重新研究（新预算）",()=>chooseResearch({query_id:q.run.id,new_study:true},null,null,!b.Comparison)));
  box.append(node("h2",b.Company+" · "+b.Period),node("p",b.Provenance,"reading-scope"),financialBriefView(b,evidence),links);
  if(box.isConnected&&historyPageActive("history"))box.scrollIntoView({block:"start"});
 })().catch(()=>box.replaceChildren(node("p","速读校验失败，未展示。","form-message error")));
}
