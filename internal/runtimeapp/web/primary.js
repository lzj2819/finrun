"use strict";

const primaryPages = {current:null, researchScroll:0};
const companyRoute=/^company\/(CN|HK|US)\/([a-zA-Z0-9.-]{1,18})$/;
const primaryPageInfo = {
  company:{title:"公司工作台",description:"",section:"company-section",tab:"primary-research-tab"},
  research:{title:"查公司",description:"",section:"history-research-section",tab:"primary-research-tab"},
  history:{title:"历史数据",description:"最近 12 个实际报告期 · 原币展示 · 缺失保留原因",section:"history-data-section",tab:"history-tab"},
  monitors:{title:"我的关注",description:"",section:"history-monitor-section",tab:"primary-monitors-tab"},
};

function primaryPageFromLocation() {
  const page=location.hash.slice(2);
  if(companyRoute.test(page))return page;
  if(/^research\/[A-Za-z0-9_-]+$/.test(page))return page;
  return page!=="company"&&Object.hasOwn(primaryPageInfo,page)||page==="archive/research"||page==="archive/monitors"?page:"research";
}

function primaryRunID(page) {
  return /^research\/[A-Za-z0-9_-]+$/.test(page)?page.slice("research/".length):"";
}

function stopPrimaryPolling() {
  clearTimeout(historyState.timer);historyState.generation++;
  clearTimeout(historyResearch.timer);historyResearch.generation++;
  clearTimeout(historyMonitors.timer);historyMonitors.generation++;
}

function showPrimaryPage(page) {
  if (!FINRUN_HISTORY_PRIMARY || !state.user) return;
  if (primaryPages.current===page) return;
  const previous=primaryPages.current;
  closeEvidenceDrawer();
  if(primaryRunID(page)&&previous==="research")primaryPages.researchScroll=window.scrollY;
  stopPrimaryPolling();
  if (page.startsWith("archive/")) {
    showWorkspaceView(page.endsWith("monitors")?"monitors":"research");
    primaryPages.current=page;
  } else {
    stopPolling();stopMonitorPolling(true);monitorState.active=false;
    $("research-view").hidden=true;$("monitors-view").hidden=true;
    $("history-view").hidden=false;historyState.active=true;primaryPages.current=page;
    const key=companyRoute.test(page)?"company":primaryRunID(page)?"research":page,info=primaryPageInfo[key];
    $("history-heading").textContent=info.title;
    $("history-description").textContent=info.description;
    for (const item of Object.values(primaryPageInfo)) $(item.section).hidden=item!==info;
    const runID=primaryRunID(page);
    $("history-heading").closest(".page-heading").hidden=!!runID;
    $("history-description").hidden=!info.description;
    $("history-research-section").dataset.view=runID?"report":"overview";
    if(key==="company")loadCompany(page);
    if(runID)selectHistoryResearch(runID);
    if(key==="research") historyResearchPoll();
    if(key==="history") historyPoll();
    if(key==="monitors") historyMonitorsPoll();
  }
  for(const [key,info] of Object.entries(primaryPageInfo)) {
    if(key==="company")continue;
    $(info.tab).classList.toggle("selected",key===page||key==="research"&&(!!primaryRunID(page)||companyRoute.test(page)));
    $(info.tab).setAttribute("aria-pressed",String(key===page||key==="research"&&(!!primaryRunID(page)||companyRoute.test(page))));
  }
  for(const [id,key] of [["research-tab","archive/research"],["monitors-tab","archive/monitors"]]) {
    $(id).classList.toggle("selected",page===key);$(id).setAttribute("aria-pressed",String(page===key));
  }
  $("archive-menu").open=false;
  document.title=(primaryPageInfo[companyRoute.test(page)?"company":page]?.title||(primaryRunID(page)?"研究报告":"旧记录归档"))+" · FinRun";
  if(page==="research"&&primaryRunID(previous))setTimeout(()=>window.scrollTo({top:primaryPages.researchScroll}),0);
  else window.scrollTo({top:0});
}

function navigatePrimaryPage(page) {
  const hash="#/"+page;
  if(location.hash!==hash) location.hash=hash;
  showPrimaryPage(page);
}

function openPrimaryPageFromLocation() {
  const page=primaryPageFromLocation();
  if(location.hash!=="#/"+page) history.replaceState(null,"","#/"+page);
  showPrimaryPage(page);
}

function openHistoryResearch(id) {
  if(!/^[A-Za-z0-9_-]+$/.test(id))return;
  if(FINRUN_HISTORY_PRIMARY && primaryPages.current!=="research/"+id){
    navigatePrimaryPage("research/"+id);
    return;
  }
  selectHistoryResearch(id);
  historyResearchPoll();
}

if (FINRUN_HISTORY_PRIMARY) {
  $("local-label").textContent="本机运行 · 沪深 / 港股 / 美股";
  const nav=$("history-tab").parentNode;
  const archive=node("details",null,"archive-menu");archive.id="archive-menu";
  archive.append(node("summary","旧记录归档"));
  const archiveItems=node("div",null,"archive-items");
  $("research-tab").textContent="旧研究归档";$("monitors-tab").textContent="旧监测归档";
  archiveItems.append($("research-tab"),$("monitors-tab"));archive.append(archiveItems);
  const research=node("button","查公司","text-button");research.id="primary-research-tab";research.type="button";
  const monitors=node("button","我的关注","text-button");monitors.id="primary-monitors-tab";monitors.type="button";
  $("history-tab").textContent="历史数据";
  nav.replaceChildren(research,$("history-tab"),monitors,archive);
  for(const [id,page] of [[research.id,"research"],["history-tab","history"],[monitors.id,"monitors"],["research-tab","archive/research"],["monitors-tab","archive/monitors"]]) {
    $(id).addEventListener("click",event=>{event.preventDefault();event.stopImmediatePropagation();navigatePrimaryPage(page);},true);
  }
  $("history-view").querySelector('nav[aria-label="多市场功能"]').hidden=true;
  $("research-form").closest("section").hidden=true;$("monitor-form").closest("section").hidden=true;
  $("research-view").querySelector("h1").textContent="旧研究归档";$("monitors-heading").textContent="旧监测归档";
  $("history-study-heading").closest(".page-heading").hidden=true;
  $("history-research-section").setAttribute("aria-label","财报研究");
  $("history-research-section").removeAttribute("aria-labelledby");
  $("history-monitor-heading").textContent="关注名额";
  $("history-study-latest").hidden=true;$("primary-research-form").hidden=false;
  $("history-monitor-section").querySelector("p.muted").hidden=true;
  const hint=$("history-monitor-section").querySelector(":scope > p.muted");
  hint.textContent="启动时及每天北京时间 09:00 检查。首次研究和数据变化可能调用模型。暂停仍占名额。";
  const link=companyButton("添加公司",()=>{navigatePrimaryPage("research");$("primary-code").focus();});
  hint.after(link);
  $("primary-submit").textContent="查看公司";
  $("primary-research-form").nextElementSibling.textContent="先查已有报告与财务数据，不调用模型。需要更新时可在公司页发起研究。";
  const panel=node("section");panel.id="company-section";panel.hidden=true;
  $("history-view").append(panel);
  window.addEventListener("hashchange",()=>{if(state.user)openPrimaryPageFromLocation();});
  window.addEventListener("focus",()=>{if(state.user&&primaryPages.current==="research")historyResearchPoll();});
  window.dispatchEvent(new Event("finrun-primary-ready"));
}

$("primary-research-form").addEventListener("submit",event=>{
 event.preventDefault();
 if(!FINRUN_HISTORY_PRIMARY)return;
 const market=$("primary-market").value,code=$("primary-code").value.trim().toUpperCase();
 if(!companyRoute.test("company/"+market+"/"+code)){
  message("history-study-message","请检查证券代码。",true);return;
 }
 openCompany(market,code);
});


function companyButton(label,action,style="text-button"){
 const button=node("button",label,style);
 button.type="button";
 button.addEventListener("click",action);
 return button;
}
function companyCode(market,code,exchange){
 return market==="CN"&&exchange&&!code.includes(".")?code+"."+exchange:code;
}
function openCompany(market,code,exchange){
 const page="company/"+market+"/"+companyCode(market,code,exchange);
 if(companyRoute.test(page))navigatePrimaryPage(page);
}
function openCompanyHistory(market,code,entry){
 if(historyState.busy)return;
 $("history-market").value=market;
 $("history-code").value=code;
 historyState.selected=entry?.kind==="history_view"?entry.run_id:"";
 historyState.signature="";
 $("history-detail").replaceChildren(node("p","正在读取财务数据…"));
 navigatePrimaryPage("history");
 if(!historyState.selected)submitHistory(false,entry?.input_hash||"");
}
function openFollow(id){
 selectMonitor(id);
 if(primaryPages.current==="monitors")historyMonitorsPoll();
 else navigatePrimaryPage("monitors");
}
function followButton(id,name,period,root){
 const button=companyButton("关注公司",async()=>{
  if(button.disabled||!window.confirm("关注 "+name+"？\n这份报告的财期为 "+period+"。首次将检查当前数据，按检查结果建立基准。初次研究和后续数据变化可能调用模型并产生费用。已有关注会保留其基准和暂停状态。"))return;
  const auth=state.authVersion,keys=historyMonitors.requestKeys,key="report/"+id;
  button.disabled=true;
  const note=root.querySelector(".follow-message")||node("p",null,"form-message follow-message");
  note.setAttribute("role","status");
  note.textContent="正在核对报告与关注状态…";
  root.append(note);
  try{
   const out=await primaryAPI("/v1/history/monitors",{method:"POST",body:{request_key:keys[key]||(keys[key]=crypto.randomUUID()),report_run_id:id}});
   if(auth!==state.authVersion||!button.isConnected||root.closest("[hidden]"))return;
   delete keys[key];
   if(out.monitor.removed_at){note.textContent="该关注已移除。可再次发起关注。";return;}
   openFollow(out.monitor.id);
  }catch(err){
   if(auth!==state.authVersion)return;
   note.textContent=({monitor_limit_reached:"已达到 10 家上限，暂停仍占名额。请先移除不再关注的公司。",monitor_cooldown:"刚刚检查过这家公司，请在 60 秒后再试。",idempotency_conflict:"此报告版本或行业资格不适用，请先查看最新财务数据。",not_found:"报告或监测服务不可用，请检查服务状态。"})[err.code]||err.message;
   note.append(" ",companyButton("管理关注",()=>navigatePrimaryPage("monitors")));
  }finally{button.disabled=false;}
 });
 return button;
}

async function loadCompany(page){
 const [,market,code]=page.match(companyRoute);
 const root=$("company-section"),auth=state.authVersion,gen=++historyResearch.generation;
 const current=()=>auth===state.authVersion&&gen===historyResearch.generation&&primaryPages.current===page;
 const back=companyButton("← 查其他公司",()=>navigatePrimaryPage("research"));
 root.replaceChildren(back,node("p","正在读取已有记录…"));
 try{
  const result=await primaryAPI("/v1/history/company?"+new URLSearchParams({market,code}));
  if(!current())return;
  const groups=new Map();
  for(const item of [...result.entries,...result.monitors]){
   if(!groups.has(item.security_id))groups.set(item.security_id,item.exchange);
  }
  root.replaceChildren(back);
  if(!groups.size)groups.set("",null);
  if(groups.size>1)root.append(node("p","存在多个证券标识，以下按来源分别列出。","status-note"));
  for(const [id,exchange] of groups){
   const entries=result.entries.filter(e=>e.security_id===id);
   const follows=result.monitors.filter(m=>m.security_id===id);
   root.append(companyPanel(result,companyCode(market,result.code,exchange),entries,follows,groups.size>1?id:""));
  }
 }catch(err){
  if(current())root.replaceChildren(back,node("p",err.code==="invalid_input"?"请检查市场与证券代码。沪深代码为六位数字。":"公司记录读取失败，已保存的报告仍可从研究记录打开。","form-message error"),companyButton("重新读取",()=>loadCompany(page)));
 }
}

function companyPanel(result,code,entries,follows,identity){
 const panel=node("article",null,"company-panel"),market=result.market;
 const reports=entries.filter(e=>e.kind==="history_research"&&e.summary&&!e.summary.investigation)
  .sort((a,b)=>(b.summary.period_end||"").localeCompare(a.summary.period_end||""));
 const quick=entries.find(e=>e.quick);
 const latest=reports[0],name=latest?.summary.company_name;
 const title=[name,market,code].filter(Boolean).join(" · ");
 const actions=node("div",null,"report-actions company-actions");
 panel.append(node("h2",title));
 if(identity)panel.append(node("small",identity));
 if(latest){
  panel.append(node("p","已保存报告 · "+(latest.summary.period_end||"财期未确认")+" · 数据保存于 "+stamp(latest.observed_at)+" · "+(latest.source_mode==="sample"?"样例数据":"在线快照")+" · "+researchModelLabel(latest.summary.model_mode),"reading-scope"));
  if(latest.headline)panel.append(node("p",latest.headline,"company-headline"));
  if(latest.cashflow_check)panel.append(node("p","本期存在现金流背离，可打开报告查看原文核查进度。","fine-print"));
  actions.append(companyButton("阅读财报",()=>openHistoryResearch(latest.run_id),"primary-button"));
 }else panel.append(node("p",quick?"已保存基础速读任务，可查看计算结果和原始数据。":"生成基础速读可直接查看财务指标，无需调用模型。","reading-scope"));

 const stored=e=>entries.find(other=>other.kind==="history_view"&&other.input_hash===e?.input_hash)||e;
 const data=stored(latest||entries[0]);
 if(quick)actions.append(companyButton("打开基础速读",()=>openCompanyHistory(market,code,quick),latest?"text-button":"primary-button"));
 actions.append(companyButton(quick?"更新基础速读":"生成基础速读",()=>{
  if(historyState.busy)return;
  $("history-market").value=market;
  $("history-code").value=code;
  historyState.selected="";historyState.signature="";
  $("history-detail").replaceChildren(node("p","正在获取财务数据并计算指标，不调用模型…"));
  navigatePrimaryPage("history");
  submitHistory(!!quick,"",true);
 },latest||quick?"text-button":"primary-button"));
 actions.append(companyButton(data?"查看历史数据":"获取财务数据",()=>openCompanyHistory(market,code,data),"text-button"));
 for(const m of follows)actions.append(companyButton(m.compatible===false?"旧版关注":m.enabled?"已关注 · 查看变化":"已暂停 · 管理关注",()=>openFollow(m.id)));
 if(!follows.some(m=>m.compatible!==false)&&result.monitor_enabled){
  if(result.used>=result.limit)actions.append(companyButton("名额已满 · 管理关注",()=>navigatePrimaryPage("monitors")));
  else if(latest?.source_mode==="online"&&latest.followable!==false)actions.append(followButton(latest.run_id,name||code,latest.summary.period_end,panel));
  else if(data?.kind==="history_view")actions.append(companyButton("关注公司",()=>{if(confirm("首次检查和后续变化可能自动调用模型，确认关注？"))subscribeHistory(data.run_id,panel);}));
 }
 if(latest?.followable===false&&data?.kind!=="history_view"&&!follows.length&&result.monitor_enabled)panel.append(node("p","此报告暂不能直接关注，可先更新财务数据并核对资格。","fine-print"));
 const research=companyButton(latest?"更新深度研究":"深度研究（调用模型）",async()=>{
  if(historyResearch.busy)return;
  research.disabled=true;
  try{await submitHistoryResearch({market,code,refresh:!!latest},panel);}
  finally{research.disabled=false;}
 });
 actions.append(research);
 panel.append(actions,node("p","基础速读只取数和计算，不调用模型。深度研究会调用模型，失败时保留原报告。","fine-print"));
 if(entries.length){
  panel.append(node("h3","报告与数据版本"));
  const seen=new Set();
  for(const e of entries){
   if(e.kind==="history_view"&&!e.quick&&(seen.has(e.input_hash)||reports.some(r=>r.input_hash===e.input_hash)))continue;
   seen.add(e.input_hash);
   const row=node("div",null,"company-entry"),info=node("div");
   const view=e.kind==="history_view",period=e.summary?.period_end;
   info.append(node("strong",view?(e.quick?"基础速读 · 零模型":"财务数据"):[period,e.summary?.investigation?"原文调查":"财报研究",researchModelLabel(e.summary?.model_mode)].filter(Boolean).join(" · ")),
    node("small",[e.source_mode==="sample"?"样例":"在线快照",stamp(e.observed_at),"版本 "+e.input_hash.slice(0,10)].join(" · ")));
   const links=node("div",null,"report-actions");
   if(!view)links.append(companyButton("打开报告",()=>openHistoryResearch(e.run_id)));
   links.append(companyButton(e.quick?"打开速读":"财务数据",()=>openCompanyHistory(market,code,e.quick?e:stored(e))));
   row.append(info,links);panel.append(row);
  }
 }
 return panel;
}