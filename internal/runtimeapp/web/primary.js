"use strict";

const primaryPages = {current:null, researchScroll:0};
const primaryPageInfo = {
  research:{title:"财报研究",description:"选择证券，生成带有数值和来源依据的报告。",section:"history-research-section",tab:"primary-research-tab"},
  history:{title:"历史数据",description:"最近 12 个实际报告期 · 原币展示 · 缺失保留原因",section:"history-data-section",tab:"history-tab"},
  monitors:{title:"财报监测",description:"管理关注证券，查看数据变化、逐规则基准和关联报告。",section:"history-monitor-section",tab:"primary-monitors-tab"},
};

function primaryPageFromLocation() {
  const page=location.hash.slice(2);
  if(/^research\/[A-Za-z0-9_-]+$/.test(page))return page;
  return Object.hasOwn(primaryPageInfo,page)||page==="archive/research"||page==="archive/monitors"?page:"research";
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
  if(primaryRunID(page)&&previous==="research")primaryPages.researchScroll=window.scrollY;
  stopPrimaryPolling();
  if (page.startsWith("archive/")) {
    showWorkspaceView(page.endsWith("monitors")?"monitors":"research");
    primaryPages.current=page;
  } else {
    stopPolling();stopMonitorPolling(true);monitorState.active=false;
    $("research-view").hidden=true;$("monitors-view").hidden=true;
    $("history-view").hidden=false;historyState.active=true;primaryPages.current=page;
    const key=primaryRunID(page)?"research":page,info=primaryPageInfo[key];
    $("history-heading").textContent=info.title;
    $("history-description").textContent=info.description;
    for (const item of Object.values(primaryPageInfo)) $(item.section).hidden=item!==info;
    const runID=primaryRunID(page);
    $("history-research-section").dataset.view=runID?"report":"overview";
    if(runID&&historyResearch.selected!==runID)selectHistoryResearch(runID);
    if(key==="research") historyResearchPoll();
    if(key==="history") historyPoll();
    if(key==="monitors") historyMonitorsPoll();
  }
  for(const [key,info] of Object.entries(primaryPageInfo)) {
    $(info.tab).classList.toggle("selected",key===page||key==="research"&&primaryRunID(page));
    $(info.tab).setAttribute("aria-pressed",String(key===page||key==="research"&&primaryRunID(page)));
  }
  for(const [id,key] of [["research-tab","archive/research"],["monitors-tab","archive/monitors"]]) {
    $(id).classList.toggle("selected",page===key);$(id).setAttribute("aria-pressed",String(page===key));
  }
  $("archive-menu").open=false;
  document.title=(primaryPageInfo[page]?.title||(primaryRunID(page)?"研究报告":"旧记录归档"))+" · FinRun";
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
  selectHistoryResearch(id);
  if(FINRUN_HISTORY_PRIMARY) navigatePrimaryPage("research/"+id);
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
  const research=node("button","财报研究","text-button");research.id="primary-research-tab";research.type="button";
  const monitors=node("button","财报监测","text-button");monitors.id="primary-monitors-tab";monitors.type="button";
  $("history-tab").textContent="历史数据";
  nav.replaceChildren(research,$("history-tab"),monitors,archive);
  for(const [id,page] of [[research.id,"research"],["history-tab","history"],[monitors.id,"monitors"],["research-tab","archive/research"],["monitors-tab","archive/monitors"]]) {
    $(id).addEventListener("click",event=>{event.preventDefault();event.stopImmediatePropagation();navigatePrimaryPage(page);},true);
  }
  $("history-view").querySelector('nav[aria-label="多市场功能"]').hidden=true;
  $("research-form").closest("section").hidden=true;$("monitor-form").closest("section").hidden=true;
  $("research-view").querySelector("h1").textContent="旧研究归档";$("monitors-heading").textContent="旧监测归档";
  $("history-study-heading").textContent="开始一次研究";
  $("history-monitor-heading").textContent="我的监测";
  $("history-study-latest").hidden=true;$("primary-research-form").hidden=false;
  $("history-monitor-section").querySelector("p.muted").textContent="启动时及每天北京时间 09:00 检查；有效数据变化才研究。逐规则保留可比基准。";
  const hint=$("history-monitor-section").querySelector(":scope > p.muted");
  hint.textContent="从历史数据页面开启证券监测。暂停仍占名额；迁移存量可超过 10 个，降至 10 个以下后才能新建。";
  const link=node("button","前往历史数据，添加监测","text-button");link.type="button";link.addEventListener("click",()=>navigatePrimaryPage("history"));hint.after(link);
  window.addEventListener("hashchange",()=>{if(state.user)openPrimaryPageFromLocation();});
  window.addEventListener("focus",()=>{if(state.user&&primaryPages.current==="research")historyResearchPoll();});
  window.dispatchEvent(new Event("finrun-primary-ready"));
}

$("primary-research-form").addEventListener("submit",async event=>{
  event.preventDefault();
  if(!FINRUN_HISTORY_PRIMARY||historyResearch.busy)return;
  $("primary-submit").disabled=true;
  try{await submitHistoryResearch({market:$("primary-market").value,code:$("primary-code").value.trim()});}
  finally{$("primary-submit").disabled=false;}
});
