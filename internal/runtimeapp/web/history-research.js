"use strict";
if(typeof errorNames!=="undefined")Object.assign(errorNames,{RESEARCH_METRIC_REF_FORMAT:"指标引用必须包含实际期间，请查看字段修正记录。",RESEARCH_METRIC_REF_UNKNOWN:"指标引用不属于本次冻结目录。"});
const historyResearch={selected:"",timer:null,generation:0,signature:"",busy:false,request:null,commands:{}};
Object.assign(metricNames,{current_ratio:"流动比率",gross_margin:"毛利率",receivables_revenue:"期末应收 / 累计营收（非周转天数）",inventory_assets:"存货 / 总资产"});
Object.assign(fieldNames,{operating_cost:"营业成本",current_assets:"流动资产",current_liabilities:"流动负债",accounts_receivable:"应收账款",inventory:"存货",total_equity:"所有者权益",noncurrent_liabilities_due_one_year:"一年内到期的非流动负债",capital_expenditure:"资本性支出"});
function historyMetricName(key){if(key.endsWith("_ttm_yoy"))return (fieldNames[key.slice(0,-8)]||key.slice(0,-8))+" TTM 同比";if(key.endsWith("_ttm"))return (fieldNames[key.slice(0,-4)]||key.slice(0,-4))+" TTM";return metricNames[key]||key;}
function resetHistoryResearch(){closeEvidenceDrawer();clearTimeout(historyResearch.timer);historyResearch.generation++;historyResearch.selected="";historyResearch.signature="";historyResearch.commands={};$("history-study-list").replaceChildren();$("history-study-detail").replaceChildren(node("p","选择研究记录，或从历史表格研究一个冻结版本。"));message("history-study-message","");}
function selectHistoryResearch(id){closeEvidenceDrawer();historyResearch.selected=id;historyResearch.signature="";const root=$("history-study-detail");root.dataset.runId="";root.replaceChildren(node("p","正在读取此研究的进度与报告…"));}
// One explicit decision before any new model work. Existing reports remain readable offline.
async function chooseResearch(body,panel,match,limited=false){
 if(historyResearch.busy||document.querySelector(".study-dialog"))return;
 if(!FINRUN_RESEARCH_MODE)return submitHistoryResearch(body,panel);
 if(match&&!body.new_study){openHistoryResearch(match.id);return;}
 const auth=state.authVersion,dialog=node("dialog",null,"study-dialog");
 dialog.setAttribute("aria-labelledby","study-dialog-title");
 const title=node("h2",body.new_study?"重新研究同一份数据":"开始深度研究");
 title.id="study-dialog-title";
 const mode=FINRUN_RESEARCH_MODE==="mock"?"模拟模型 · 不调用外部服务":"真实模型 · 服务商按实际用量计费";
 const scope=body.query_id?"使用当前冻结数据":body.refresh?"重新获取财务数据":"查找最新可用财务数据";
 dialog.append(title,node("p",scope+" · "+mode,"reading-scope"),
  node("p","核对滚动现金流、利润归属与近期负债，逐项审查证据。资料不足时会标明无法回答的问题。"));
 if(limited)dialog.append(node("p","当前快照缺少完整的同期可比证据，深度研究也可能无法补齐。建议先核对速读中的缺失项。","status-note"));
 if(body.new_study)dialog.append(node("p","已有研究会保留。重新分析将使用一份独立预算。","status-note"));
 const label=node("label","本次模型发送上限");
 const select=node("select");
 for(const [limit,description] of [[7,"7 次 · 标准，最多 3 次补充发送"],[5,"5 次 · 最多 1 次补充发送"],[4,"4 次 · 无额外修正"]]){
  const option=node("option",description);option.value=String(limit);select.append(option);
 }
 label.append(select);
 const note=node("p",null,"reading-scope"),buttons=node("div",null,"report-actions");
 const cancel=node("button","暂不研究","text-button"),go=node("button","确认开始","primary-button");
 function explain(){
  note.textContent="规划、分析、审查、解读通常各需 1 次。"+(select.value==="4"?"任一环节需要修正时将停止。":select.value==="5"?"若需重做分析并再次审查，额度不足将停止。":"仅在需要时使用修正额度。")+"未通过审查不会发布，已发送请求可能产生费用。";
 }
 select.addEventListener("change",explain);explain();
 buttons.append(cancel,go);dialog.append(label,note,buttons);
 cancel.addEventListener("click",()=>dialog.close());
 go.addEventListener("click",()=>{go.disabled=true;dialog.close("start")});
 document.body.append(dialog);
 try{
  const decision=new Promise(resolve=>dialog.addEventListener("close",()=>resolve(dialog.returnValue),{once:true}));
  dialog.showModal();cancel.focus();
  if(await decision==="start"&&auth===state.authVersion&&(!panel||panel.isConnected))
   await submitHistoryResearch({...body,model_limit:Number(select.value)},panel);
 }finally{dialog.remove();}
}

function researchUsage(trace){
 const box=node("section",null,"research-usage");
 const attempts=(trace.steps||[]).filter(s=>s.kind==="model");
 const roles={planner:"规划",analyst:"分析",reviewer:"审查",interpreter:"解读",writer:"报告组织"};
 const totals=new Map();let tokens=0,known=0;
 for(const step of attempts){
  const role=roles[/^(?:r_|i_)([a-z]+)_/.exec(step.step)?.[1]]||"其他";
  const group=totals.get(role)||{sends:0,tokens:0,known:0};
  group.sends++;
  const n=step.usage?.total_tokens;
  if(Number.isSafeInteger(n)&&n>=0){
   known++;group.known++;tokens+=n;group.tokens+=n;
  }
  totals.set(role,group);
 }
 const sends=trace.model_sends_reserved,ops=trace.model_operations;
 const detail=node("div",null,"usage-roles");
 for(const [role,t] of totals){
  detail.append(node("span",role+" "+t.sends+" 次"+(t.known?" · "+t.tokens.toLocaleString()+" Token":"")));
 }
 box.append(node("strong","已预留 "+sends+" / "+trace.max_model_sends+" 次发送，含 "+(trace.repair_sends_reserved||0)+" 次修正"),detail);
 if(ops)box.append(node("p","完成 "+ops.completed+" 次，失败 "+ops.failed+" 次，结果未知 "+ops.unknown+" 次，待完成 "+ops.pending+" 次。","reading-scope"));
 if(known)box.append(node("p","已记录 "+tokens.toLocaleString()+" Token，覆盖 "+known+" / "+sends+" 次发送。"+(known!==sends||!ops?.complete?"用量记录不完整。":"")+"实际费用以服务商账单为准。","reading-scope"));
 else if(sends)box.append(node("p","尚无可核实的 Token 总量。预留次数不代表实际扣费。","reading-scope"));
 if(ops?.unknown)box.append(node("p","存在结果未知的模型调用，可能已经计费。请先核对记录，避免重复发送。","status-note failure"));
 return box;
}

async function submitHistoryResearch(body,panel){if(historyResearch.busy)return;const fingerprint=JSON.stringify(body);if(!historyResearch.request||historyResearch.request.fingerprint!==fingerprint)historyResearch.request={fingerprint,key:crypto.randomUUID()};historyResearch.busy=true;const auth=state.authVersion;try{const out=await primaryAPI("/v1/history/runs",{method:"POST",body:{...body,request_key:historyResearch.request.key}});if(auth!==state.authVersion)return;historyResearch.request=null;if(!panel||panel.isConnected&&!panel.closest("[hidden]"))openHistoryResearch(out.run.run.id);}catch(err){if(auth===state.authVersion){if(panel)panel.append(node("p",err.message,"form-message error"));else message("history-study-message",err.message,true)}}finally{historyResearch.busy=false}}
function researchModelLabel(mode){
 return mode==="mock"?"模拟模型":mode==="live"?"真实模型":"";
}
function activeResearch(run){
 return ["queued","starting","running","pausing","cancelling","stopping","checkpoint_saved"].includes(run.status);
}
function renderResearchList(runs){
 const list=$("history-study-list");
 const items=runs.map(({run,market,summary})=>{
  const b=node("button",null,"task-card research-record");
  b.type="button";
  const info=node("span",null,"record-company");
  const title=[summary?.company_name,market+" · "+run.code].filter(Boolean).join("　");
  info.append(node("strong",title));
  const meta=[
   summary?.investigation?"原文调查":"",
   summary?.period_end?"报告期 "+summary.period_end:"",
   run.source_mode==="sample"?"样例数据":"",
   researchModelLabel(summary?.model_mode),
   "创建于 "+stamp(run.created_at)
  ];
  info.append(node("small",meta.filter(Boolean).join(" · ")));
  b.append(info,runBadge(run),node("span",run.status==="succeeded"?"查看报告":"查看任务","row-action"));
  b.addEventListener("click",()=>openHistoryResearch(run.id));
  return b;
 });
 list.replaceChildren(...items);
 if(!items.length)list.append(node("p","还没有研究记录。可在上方搜索公司名称或证券代码。","empty-row"));
}
async function historyResearchPoll(){
 clearTimeout(historyResearch.timer);
 if(!state.user||!historyPageActive("research"))return;
 const gen=++historyResearch.generation,auth=state.authVersion;
 const reportRoute=FINRUN_HISTORY_PRIMARY && primaryRunID(primaryPages.current);
 const current=()=>gen===historyResearch.generation && auth===state.authVersion && historyPageActive("research");
 let needsPolling=false;
 try{
  if(!reportRoute){
   const out=await primaryAPI("/v1/history/runs");
   if(!current())return;
   renderResearchList(out.runs);
   needsPolling=out.runs.some(q=>activeResearch(q.run));
  }
  const detailID=FINRUN_HISTORY_PRIMARY?reportRoute:historyResearch.selected;
  if(detailID){
   if(historyResearch.selected!==detailID)selectHistoryResearch(detailID);
   const q=await primaryAPI("/v1/history/runs/"+detailID);
   if(!current())return;
   const sig=JSON.stringify(q);
   if(sig!==historyResearch.signature){
    renderHistoryResearch(q);
    historyResearch.signature=sig;
   }
   needsPolling=needsPolling || activeResearch(q.run);
  }
  message("history-study-message","");
 }catch(err){
  if(!current())return;
  if(reportRoute){
   historyResearch.signature="";
   const root=$("history-study-detail");
   const retry=node("button","重新读取","text-button");
   retry.addEventListener("click",historyResearchPoll);
   const back=node("button","返回研究记录","text-button");
   back.addEventListener("click",()=>navigatePrimaryPage("research"));
   root.replaceChildren(node("p","报告读取失败："+err.message,"form-message error"),retry,back);
  }else message("history-study-message",err.message,true);
 }finally{
  if(needsPolling && current() && state.user)historyResearch.timer=setTimeout(historyResearchPoll,2000);
 }
}
async function controlHistoryResearch(q,action){const auth=state.authVersion;try{if(action==="retry"&&!window.confirm("重试会创建独立研究，发送上限 "+(q.run.model_budget_limit||q.data?.trace?.max_model_sends||7)+" 次。\n· 使用原任务的冻结数据重新分析，不复用未确认的模型结果；\n· 原任务中未确认的模型调用可能已经产生费用，系统不退款；\n· 原任务保留原状，仅用于审计。"))return;const key=q.run.id+":"+action;const body=action==="retry"?{request_key:historyResearch.commands[key]||(historyResearch.commands[key]=crypto.randomUUID())}:{};const out=await primaryAPI("/v1/history/runs/"+q.run.id+"/"+action,{method:"POST",body});if(auth!==state.authVersion)return;openHistoryResearch(out.run.run.id);}catch(err){if(auth===state.authVersion)message("history-study-message",err.message,true)}}
function renderHistoryResearch(q){if(["investigation-reading.1.0","investigation-reading.2.0"].includes(q.data?.report?.reading?.schema_version)){renderInvestigationHistory(q);return;}if(["research-reading.2.0","research-reading.3.0","research-reading.4.0","research-reading.5.0"].includes(q.data?.report?.reading?.schema_version)){renderReaderHistory(q);return;}const root=$("history-study-detail"),traceOpen=!!root.querySelector("[data-research-trace]")?.open,data=q.data||{};root.dataset.runId=q.run.id;root.replaceChildren(node("h2",q.market+" · "+q.run.code+" · "+(data.company?.name||"")),runBadge(q.run),node("p","模型发送预留："+q.run.model_budget_used+" / "+(q.data?.trace?.max_model_sends||q.run.model_budget_limit||7)+" · 累计活动秒数："+(q.run.active_elapsed_us/1000000).toFixed(1)));const controls=node("div",null,"report-actions");const allowed=Array.isArray(q.run.allowed_actions)?q.run.allowed_actions:[];const actions=allowed.filter(a=>["pause","resume","cancel","retry","force_stop"].includes(a));for(const action of actions){const b=node("button",{pause:"暂停",resume:"恢复",cancel:"取消",retry:"用原冻结数据重新研究",force_stop:"强制停止"}[action],"text-button");b.addEventListener("click",()=>{if(action==="force_stop"&&!window.confirm("强制停止会立即终止所属执行：\n· 进行中的模型调用结果将永远未知（可能已产生费用，不退款）；\n· 任务将以 USER_FORCED_STOP 失败，未确认的模型结果不复用；\n· 只能通过“重试该数据版本”从冻结输入新建研究。"))return;controlHistoryResearch(q,action)});controls.append(b)}const cp=node("button","查看检查点","text-button");cp.addEventListener("click",async()=>{const auth=state.authVersion;try{const v=await primaryAPI("/v1/history/runs/"+q.run.id+"/checkpoint");if(auth!==state.authVersion||historyResearch.selected!==q.run.id)return;const text=node("pre",JSON.stringify(v,null,2));cp.replaceWith(text)}catch(err){message("history-study-message",err.message,true)}});controls.append(cp);if(data.investigation_parent_run_id)controls.prepend(investigationParentButton(data.investigation_parent_run_id));if(FINRUN_HISTORY_PRIMARY)controls.append(companyButton("公司页",()=>openCompany(q.market,q.run.code,data.company?.exchange)));root.append(controls);if(q.error_code)root.append(node("p",({HISTORY_FINANCIAL_DISPLAY_ONLY:"已核实为金融企业：仅展示数据，未派发模型。",HISTORY_ELIGIBILITY_UNCONFIRMED:"行业资格未确认：仅展示数据，未派发模型。",HISTORY_DISPLAY_ONLY:"当前输入不符合非金融研究资格，未派发模型。"}[q.error_code]||errorNames[q.error_code]||q.error_code),"form-message error"));if(data.observed_at)root.append(node("p","冻结观察："+stamp(data.observed_at)),node("p","历史版本："+data.history_input_hash,"fine-print"));if(data.mapping_warning)root.append(node("p",data.mapping_warning,"status-note"));if(data.trace)root.append(researchUsage(data.trace),renderResearchTrace(data.trace,traceOpen));const report=data.report;if(!report)return;root.append(node("p",report.metadata.model_mode==="mock"?"模拟模型报告：仅用于验证，不计入真实模型验收。":"真实模型解释；数值及引用已经程序核验。","status-note"),node("p","报告质量："+report.quality+" · 来源质量："+report.source_quality+" · 分析质量："+report.analysis_quality+"（仅指本次声明的计算范围）"));for(const format of (report.schema_version==="history-report.2.8"?["json","markdown","bundle"]:["json","markdown"])){const a=node("a",format==="bundle"?"下载带图阅读包":"下载报告 "+format.toUpperCase(),"download-link");a.href="/v1/history/runs/"+q.run.id+"/report?format="+format;root.append(a)}if(report.schema_version==="history-report.2.8"){root.append(renderReadingResearchReport(report));return;}if(["history-report.2.0","history-report.2.1","history-report.2.2","history-report.2.3","history-report.2.4","history-report.2.5","history-report.2.6","history-report.2.7"].includes(report.schema_version))root.append(renderResearchReport(report));else{root.append(node("h3","经校验的观察"));for(const o of (report.observations||[]))root.append(node("p",o.period_end+" · "+historyMetricName(o.subject_id.split(":").slice(1).join(":"))+"："+(o.value_decimal===null?"unknown · "+o.reason:o.value_decimal)+" · "+o.unit));}root.append(node("h3","最新期四条演示规则"));const rules=node("div",null,"rule-grid");for(const r of report.rules){const card=node("div",null,"rule-card");card.append(node("h4",ruleNames[r.rule_id]),badge(r.state),node("p",ruleConditions[r.rule_id]),node("p",r.reason||"证据可计算"));rules.append(card)}root.append(rules,node("h3","逐期 M2 / TTM"));const scroll=node("div",null,"history-scroll"),table=node("table",null,"history-table"),head=node("tr");head.append(node("th","指标"));for(const row of report.periods)head.append(node("th",row.period_end));table.append(head);for(const key of Object.keys(report.periods[0]?.metrics||{})){const tr=node("tr");tr.append(node("th",historyMetricName(key)));for(const row of report.periods){const m=row.metrics[key],td=node("td");td.append(node("div",m.value_decimal===null?"unknown":m.value_decimal),node("small",m.reason||[m.unit,m.currency].filter(Boolean).join(" · ")));td.title=JSON.stringify({formula:m.formula_id,dependencies:m.dependencies,intervals:m.intervals});tr.append(td)}table.append(tr)}scroll.append(table);root.append(scroll,node("p","比率为比例值；TTM 遵循严格累计法。缺失或不可比保留 unknown；原币不自动换汇。","muted"));}
function investigationEvidenceCard(evidence) {
 const card=node("section",null,"evidence-card");
 const location=Number.isInteger(evidence.page_number)?"PDF 第 "+evidence.page_number+" 页":(evidence.section_path||[]).join(" / ");
 card.append(node("h4",evidence.label||"披露原文"),node("p",[evidence.report_period,location].filter(Boolean).join(" · "),"muted"));
 if(evidence.document_title)card.append(node("p",evidence.document_title,"fine-print"));
 if(evidence.source_text)card.append(node("blockquote",evidence.source_text,"investigation-quote"));
 if(evidence.locator&&!Number.isInteger(evidence.page_number))card.append(node("p",evidence.locator,"artifact-ref"));
 const extraction={native:"原生文本",ocr:"OCR 文本"}[evidence.extraction_method]||evidence.extraction_method;
 const quality={native:"",ocr_accepted:"通过置信度检查"}[evidence.quality_status]??evidence.quality_status;
 if(extraction||quality)card.append(node("p",[extraction,quality].filter(Boolean).join(" · "),"fine-print"));
 if(typeof evidence.official_url==="string"&&evidence.official_url.startsWith("https://")){
  const link=node("a","打开官方公告");link.href=evidence.official_url;
  if(Number.isInteger(evidence.page_number)&&link.pathname.toLowerCase().endsWith(".pdf")&&!link.hash)link.hash="page="+evidence.page_number;
  link.target="_blank";link.rel="noopener noreferrer";card.append(link);
 }
 return card;
}
function investigationParentButton(parentID) {
 const button=node("button","返回主报告","text-button");
 button.type="button";
 button.addEventListener("click",()=>openHistoryResearch(parentID));
 return button;
}
function investigationReason(reason) {
 return ({
  no_read_evidence:"本次没有实读到可用的原文。",
  insufficient_evidence:"已读原文中的证据不足。",
  insufficient_read_evidence:"已读原文中的证据不足。",
  claim_rejected:"现有解释未通过审查或发布校验。",
  rejected_by_review:"现有解释未通过审查。",
  rejected_by_validation:"现有解释未通过结论与原文校验。",
  no_accepted_evidence:"已读原文中的证据不足。"
 })[reason]||"";
}
function investigationPageList(pages) {
 const ranges=[];
 for(const page of pages){
  const last=ranges[ranges.length-1];
  if(last&&page===last[1]+1)last[1]=page;
  else ranges.push([page,page]);
 }
 return ranges.map(([start,end])=>start===end?String(start):start+"–"+end).join("、");
}

function renderInvestigationHistory(q){
 const root=$("history-study-detail"),report=q.data.report,identity=report.identity||{},anchor=report.report_anchor;
 root.dataset.runId=q.run.id;
 const header=node("header",null,"reader-header"),back=node("button","← 研究记录","text-button");
 back.addEventListener("click",()=>navigatePrimaryPage("research"));
 const heading=node("div",null,"reader-heading");
 heading.append(node("h2",(identity.company||q.run.code)+" · "+(anchor?"财报原文核查":"冻结证据调查")),
  node("p",[identity.market||q.market,identity.code||q.run.code,anchor?.report_period,q.run.source_mode==="sample"?"样例证据":"公开来源"].filter(Boolean).join(" · "),"reading-scope"));
 header.append(back,heading,runBadge(q.run));
 const actions=node("div",null,"report-actions reader-tools");
 if(anchor?.parent_run_id){
  actions.append(investigationParentButton(anchor.parent_run_id));
 }
 actions.append(researchExport(q.run.id,[["json","下载 JSON"],["markdown","下载 Markdown"],["bundle","下载阅读包"]]));
 if((q.run.allowed_actions||[]).includes("retry")){
  const retry=node("button","用相同冻结证据新建研究","text-button");retry.addEventListener("click",()=>controlHistoryResearch(q,"retry"));actions.append(retry);
 }
 const content=node("article",null,"reading-report investigation-report");
 if(report.model_mode==="mock")content.append(node("p","模拟模型结果，仅用于验证流程。","status-note"));
 content.append(node("h3","调查问题"));
 for(const question of report.questions||[]){
  const card=node("section",null,"research-report-section");
  card.append(node("h4",question.text),badge({answered:"已回答",partially_answered:"部分回答",unresolved:"证据不足"}[question.status]||"待核查"));
  if(question.coverage){
   const aspects={cashflow_change:"经营现金流变化",profit_divergence:"与同期净利润的背离"};
   for(const [key,label] of Object.entries(aspects)){
    const reason=investigationReason(question.coverage_reasons?.[key]);
    card.append(node("p",label+" · "+(question.coverage[key]?"有获准的披露解释":reason||"证据不足"),"muted"));
   }
  }
  content.append(card);
 }
 if(report.cashflow_facts){
  const facts=node("section",null,"research-report-section");facts.append(node("h3","主报告财务事实"));
  for(const [key,label] of [["net_profit","合并净利润"],["operating_cash_flow","经营活动净现金流"]]){
   const fact=report.cashflow_facts[key];if(!fact)continue;
   const [integer,fraction]=typeof fact.value_decimal==="string"?fact.value_decimal.split("."):[];
   const exact=integer===undefined?"无法确认":integer.replace(/\B(?=(\d{3})+(?!\d))/g,",")+(fraction===undefined?"":"."+fraction);
   const unit=fact.unit==="native_currency_unit"?"原币金额":fact.unit;
   const period=[fact.period_start,fact.period_end].filter(Boolean).join(" 至 ");
   const basis={year_to_date:"年初至报告期末累计",ytd:"年初至报告期末累计",single_quarter:"单季"}[fact.basis];
   facts.append(node("p",[label,exact,fact.currency,unit].filter(Boolean).join(" · ")));
   if(period||basis||fact.scope==="consolidated"){
    facts.append(node("p",[period,basis,fact.scope==="consolidated"?"合并口径":""].filter(Boolean).join(" · "),"muted"));
   }
  }
  content.append(facts);
 }
 content.append(node("h3","核查发现"));
 if(!(report.claims||[]).length)content.append(node("p","已查原文未能支持可发布的结论。","status-note"));
 for(const claim of report.claims||[]){
  const card=node("section",null,"research-report-section");
  card.append(node("h4",claim.claim_type==="company_explanation"?"公司披露解释":"原文观察"),node("p",claim.statement));
  for(const limitation of claim.limitations||[])card.append(node("p","适用范围 · "+limitation,"muted"));
  const refs=claim.evidence_refs||[];
  const evidence=refs.map(ref=>report.evidence_index?.[ref]).filter(Boolean);
  if(evidence.length){
   const button=node("button","查看原文证据","text-button");
   button.addEventListener("click",()=>showEvidenceDrawer("公告原文 · "+evidence.length+" 项",evidence.map(investigationEvidenceCard),button));card.append(button);
  }else if(refs.length){
   card.append(readingDetails("查看历史证据引用",refs.map(ref=>node("p",ref,"artifact-ref"))));
  }
  content.append(card);
 }
 if(!anchor&&(report.unresolved||[]).length){
  content.append(node("h3","未解决项"));
  for(const item of report.unresolved)content.append(node("p",item.text+" · 没有可接受的证据支持答案。","status-note"));
 }
 if(report.source_scope?.length){
  const coverage=node("section",null,"research-report-section");coverage.append(node("h3","公告取证范围"));
  for(const source of report.source_scope){
   coverage.append(node("p",[source.document_title,source.report_period].filter(Boolean).join(" · ")));
   if(Array.isArray(source.prepared_pages)&&source.prepared_pages.length){
    coverage.append(node("p","可检索原文 · PDF 第 "+investigationPageList(source.prepared_pages)+" 页","muted"));
   }else if(source.page_start&&source.page_end){
    coverage.append(node("p","可检索原文 · PDF 第 "+source.page_start+"–"+source.page_end+" 页","muted"));
   }
   if(Array.isArray(source.read_pages)&&source.read_pages.length){
    coverage.append(node("p","实际读取 · PDF 第 "+source.read_pages.join("、")+" 页","muted"));
   }else if(Number.isInteger(source.read_block_count)){
    coverage.append(node("p","实际读取 · "+source.read_block_count+" 个原文段","muted"));
   }
   if(Array.isArray(source.cited_pages)&&source.cited_pages.length){
    coverage.append(node("p","正式引用 · PDF 第 "+source.cited_pages.join("、")+" 页","muted"));
   }
   const sections=(source.sections||[]).map(section=>section.label).filter(Boolean);
   if(sections.length)coverage.append(node("p",sections.join(" · "),"muted"));
   if(source.excluded_low_confidence_blocks)coverage.append(node("p","排除了 "+source.excluded_low_confidence_blocks+" 个低置信度 OCR 段落。","status-note"));
  }
  content.append(coverage);
 }
 const audit=node("details");
 audit.append(node("summary","证据覆盖与运行记录"),node("p","模型发送："+report.model_calls+" / 5"),node("p","证据清单 "+report.evidence_manifest_hash,"artifact-ref"),node("pre",JSON.stringify(report.evidence_coverage||{},null,2)));
 header.append(actions);content.append(audit);root.replaceChildren(header,content);
 if(q.data.trace)root.append(renderResearchTrace(q.data.trace,false));
}
function renderResearchTrace(trace, open=false) {
  const box=node("details",null,"research-trace");box.dataset.researchTrace="true";box.open=open;
  const steps=Array.isArray(trace.steps)?trace.steps:[];
  box.append(node("summary","执行记录 · "+steps.length+" 步 · 修正发送 "+(trace.repair_sends_reserved||0)+" 次"));
  const list=node("ol",null,"trace-list");
  const labels={planner:"规划",analyst:"分析",reviewer:"审查",interpreter:"解读",writer:"报告组织",fetch_history:"冻结数据",history_metrics:"基础指标",research_validate_candidate:"候选报告校验"};
  const states={running:"执行中",completed:"已完成",failed:"失败",unknown:"结果未知"};
  for(const step of steps){
    const role=/^r_(accept_)?(planner|analyst|reviewer|interpreter|writer)_([1-3])$/.exec(step.step);
    const label=role?(labels[role[2]]+(role[1]?"校验":"")+" · 第 "+role[3]+" 次"):(labels[step.step]||step.tool_name||step.step);
    const item=node("li");item.append(node("strong",label+" · "+(states[step.status]||step.status)));
    if(step.accepted===false)item.append(node("p","节点输出校验未通过；修正仍受原总预算约束。","status-note"));
    if(step.accepted===false&&step.validation_code)item.append(node("p",step.validation_code+" · 诊断 "+(step.validation_issue_count??"未知")+" 项","fine-print"));
    if(step.review_status)item.append(node("p","审查："+({pass:"通过",revise:"要求修正",stop:"停止"}[step.review_status]||"未知")+"；问题 "+(step.review_issue_count||0)+" 项"));
    for(const issue of step.review_issues||[])item.append(node("p",issue.target_id+" · "+issue.code+" · "+issue.action,"fine-print"));
    if(step.details_state==="unreadable")item.append(node("p","摘要暂不可读；工件引用仍保留。","status-note"));
    item.append(node("small",stamp(step.started_at)+(step.duration_ms===null?" · 尚无结束耗时":" · "+step.duration_ms+" ms")+" · "+(step.execution_exited?"执行已退出":"尚未确认退出")));
    if(step.kind==="model")item.append(node("p",step.usage?"Token 用量："+Object.entries(step.usage).map(([k,v])=>k+"="+v).join(" · "):"未返回可用的 Token 用量","fine-print"));
    const refs=node("details");refs.append(node("summary","工件引用"),node("p","输入："+(step.input_hash||"无"),"artifact-ref"),node("p","输出："+(step.result_ref||"尚无"),"artifact-ref"));item.append(refs);list.append(item);
  }
  box.append(list);if(!steps.length)box.append(node("p","尚未登记执行操作。"));
  if(trace.truncated)box.append(node("p","记录较多，此处仅显示前 128 项。","status-note"));
  const versions=node("details");versions.append(node("summary","冻结版本"));
  for(const [key,value] of Object.entries(trace.versions||{}))versions.append(node("p",key+"："+value,"artifact-ref"));
  box.append(versions);return box;
}
function renderResearchReport(report){
  if(["history-report.2.3","history-report.2.4","history-report.2.5","history-report.2.6","history-report.2.7"].includes(report.schema_version))return renderStructuredResearchReport(report);
  const box=node("div",null,"research-report"),research=report.research||{},review=research.reviewer||{},findings=(["history-report.2.1","history-report.2.2"].includes(report.schema_version)?report.presentation?.analyst:research.analyst)||{},layout=research.writer||{};
  if(review.status!=="pass"){box.append(node("p","报告缺少通过的审查记录，无法展示研究内容。","status-note"));return box;}
  box.append(node("h3","研究结论与证据"),node("p","仅展示审查获准的事实、解释及待核实问题。引用校验不能替代财务审计或全部语义核验。","muted"));
  const names={summary:"概要",coverage:"数据覆盖",profitability_growth:"盈利与增长",cashflow_quality:"现金流质量",debt_liquidity:"负债与流动性",limitations:"限制"};
  const allowed=(key,id)=>Array.isArray(review[key])&&review[key].includes(id);
  for(const section of layout.sections||[]){
    const block=node("section",null,"research-report-section");block.append(node("h4",names[section.section_id]||section.section_id));
    for(const id of section.claim_ids||[]){if(!allowed("accepted_claim_ids",id))continue;const fact=(findings.facts||[]).find(f=>f.claim_id===id);if(!fact)continue;
      for(const ref of fact.metric_refs||[]){const subject=report.evidence?.subjects?.[ref];if(!subject){block.append(node("p",ref+"：unknown · 缺少证据引用"));continue;}
        block.append(node("p",subject.period_end+" · "+historyMetricName(ref.split(":").slice(1).join(":"))+"："+(subject.value_decimal===null?"unknown · "+subject.reason:subject.value_decimal)+" · "+[subject.unit,subject.currency].filter(Boolean).join(" · ")));
        const evidence=node("details");evidence.append(node("summary","查看事实证据"),node("p",ref,"artifact-ref"),node("p",(fact.evidence_refs||[]).join(" · "),"artifact-ref"));block.append(evidence);
      }
    }
    for(const id of section.interpretation_ids||[]){if(!allowed("accepted_interpretation_ids",id))continue;const value=(findings.interpretations||[]).find(v=>v.interpretation_id===id);if(!value)continue;block.append(node("p","解释："+value.text));for(const text of value.limitations||[])block.append(node("p","限制："+text,"muted"));}
    for(const id of section.verification_question_ids||[]){if(!allowed("accepted_question_ids",id))continue;const value=(findings.verification_questions||[]).find(v=>v.question_id===id);if(value)block.append(node("p","待核实："+value.text+"；缺少证据："+(value.missing_evidence||[]).join("、"),"status-note"));}
    box.append(block);
  }
  const scope=node("details");scope.append(node("summary","研究范围与工具选择"));
  for(const q of research.planner?.questions||[])scope.append(node("p",q.text),node("small",(q.required_metric_refs||[]).join(" · "),"artifact-ref"));
  for(const intent of research.planner?.tool_intents||[])scope.append(node("p",intent.tool+" · "+(intent.period_ids||[]).join("、")+"："+intent.reason));
  box.append(scope);return box;
}
$("history-tab").addEventListener("click",historyResearchPoll);$("history-study-latest").addEventListener("click",()=>chooseResearch({market:$("history-market").value,code:$("history-code").value.trim()}));$("history-study-refresh").addEventListener("click",historyResearchPoll);

function renderStructuredResearchReport(report){
  const box=node("div",null,"research-report"),review=report.research?.reviewer;
  if(review?.status!=="pass"){box.append(node("p","报告缺少通过的审查记录。","status-note"));return box;}
  const accepted=new Set((review.decisions||[]).filter(d=>d.decision==="accept").map(d=>d.target_id));
  const names={summary:"概要",profitability_growth:"盈利与增长",cashflow_quality:"现金流质量",debt_liquidity:"负债与流动性",period_comparability:"期间可比性",data_coverage:"数据覆盖",definitions:"指标定义",limitations:"局限"};
  box.append(node("h3","研究结论与证据"),node("p","结构化选择经程序校验和渲染；仅使用冻结数据，不推断经营原因。","status-note"));
  for(const theme of report.presentation?.themes||[]){
    const section=node("section",null,"research-report-section");section.append(node("h4",names[theme.theme_id]||"研究主题"));
    for(const statement of theme.statements||[]){if(!accepted.has(statement.statement_id))continue;
      section.append(node("p",statement.text));const detail=node("details");detail.append(node("summary","查看结论证据"));
      for(const binding of statement.metric_bindings||[])detail.append(node("p",binding.metric_ref+" · "+binding.formula_id,"artifact-ref"));section.append(detail);
    }
    for(const request of theme.verification_requests||[])section.append(node("p","待核实："+request.text,"status-note"));
    box.append(section);
  }
  const scope=node("details");scope.append(node("summary","研究问题与覆盖范围"));
  const statuses={answered:"已回答",partially_answered:"部分回答，存在数据局限",data_limited:"受数据局限"};
  for(const q of report.presentation?.question_results||[]){if(!accepted.has(q.question_id))continue;scope.append(node("p",q.text+"："+(statuses[q.status]||q.status)),node("small",(q.unresolved_fact_ids||[]).join(" · "),"artifact-ref"));}
  box.append(scope);return box;
}

if(typeof errorNames!=="undefined")Object.assign(errorNames,{RESEARCH_CORRECTION_EXHAUSTED:"重新分析和再次审查需要额外额度，本次已停止。可以继续查看原有速读。",RESEARCH_MODEL_TRUNCATED:"模型回答达到输出上限，已停止重复请求。",RESEARCH_MODEL_CONTEXT_MISMATCH:"模型回复与冻结的请求或证据不一致，已阻止发布。",RESEARCH_INTERPRET_REJECTED:"解读未能与已核实的财务关系匹配。",RESEARCH_NODE_ATTEMPT_LIMIT:"当前节点已达到本轮修正次数上限。",RESEARCH_TOTAL_SEND_LIMIT:"本轮模型发送额度不足，未继续发送。",RESEARCH_REPAIR_EXHAUSTED:"本轮修正机会已用完。",RESEARCH_REVIEW_STOPPED:"审查要求停止，未发布报告。"});

function cashflowInvestigationPanel(q){
 const panel=node("div",null,"cashflow-investigation");panel.hidden=true;
 const path="/v1/runs/"+encodeURIComponent(q.run.id)+"/investigations";
 const auth=state.authVersion;
 const isCurrent=()=>state.authVersion===auth&&historyResearch.selected===q.run.id&&panel.isConnected;
 const status=node("p",null,"status-note");status.setAttribute("role","status");panel.append(status);
 const unavailable={
  evidence_unavailable:"此报告期的公告原文尚未准备。",
  evidence_incompatible:"现有公告与这份报告的公司、报告期或来源不匹配。",
  evidence_version_unconfirmed:"官方公告版本待确认。",
  evidence_identity_mismatch:"公告发行人与主报告不一致。",
  evidence_period_mismatch:"公告报告期与主报告不一致。",
  evidence_source_unavailable:"当前无法取得官方公告原文。",
  evidence_unverified:"现有来源资料不足以确认这份公告。",
  evidence_preparation_failed:"公告原文准备失败。",
  runtime_not_ready:"原文核查服务暂时不可用。"
 };
 const showError=err=>{
  if(isCurrent()){status.textContent="核查状态读取失败："+err.message;panel.hidden=false;}
 };
 const refresh=()=>primaryAPI(path).then(render).catch(showError);
 function render(choice){
  if(!isCurrent())return;
  panel.replaceChildren(status);
  if(choice.existing?.run_id){
   const view=node("button",choice.existing.status==="succeeded"?"查看已有核查":"查看核查任务","text-button");
   view.type="button";
   view.addEventListener("click",()=>openHistoryResearch(choice.existing.run_id));
   status.textContent="这份报告已有原文核查任务。";
   panel.append(view);panel.hidden=false;return;
  }
  if(choice.status==="preparing"){
   status.textContent="正在准备官方公告原文。";panel.hidden=false;
   setTimeout(()=>{if(isCurrent())refresh();},2000);
   return;
  }
  if(choice.status!=="ready"){
   if(unavailable[choice.reason]){status.textContent=unavailable[choice.reason];panel.hidden=false;}
   if(choice.can_prepare){
    const prepare=node("button","准备官方公告","text-button");prepare.type="button";
    prepare.addEventListener("click",async()=>{
     prepare.disabled=true;
     try{
      await primaryAPI(path+"/prepare",{method:"POST",body:{}});
      if(isCurrent())refresh();
     }catch(err){
      if(isCurrent()){showError(err);prepare.disabled=false;}
     }
    });
    panel.append(prepare);panel.hidden=false;
   }
   return;
  }
  const start=node("button","核查公司披露","text-button");start.type="button";
  status.textContent="同期合并净利润为正、经营活动净现金流为负。核查公司对该期现金流表现的披露。";
  panel.append(start);panel.hidden=false;
  start.addEventListener("click",async()=>{
   start.disabled=true;
   const key=q.run.id+":cashflow_r03";
   const requestKey=historyResearch.commands[key]||(historyResearch.commands[key]=crypto.randomUUID());
   status.textContent="正在提交原文核查…";
   try{
    const result=await primaryAPI(path,{method:"POST",body:{question_id:choice.question_id,request_key:requestKey}});
    if(!isCurrent())return;
    openHistoryResearch(result.run_id);
   }catch(error){
    if(isCurrent()){
     status.textContent=unavailable[error.code]||error.message;
     start.disabled=false;
    }
   }
  });
 }
 refresh();
 return panel;
}

function researchQuality(value){return {complete:"完整",partial:"部分数据",not_applicable:"不适用"}[value]||value||"未标注";}
function researchExport(id,formats){
 const menu=node("details",null,"research-export");
 const links=node("div",null,"export-options");
 menu.append(node("summary","导出报告"),links);
 for(const [format,label] of formats){
  const link=node("a",label,"download-link");
  link.href="/v1/history/runs/"+id+"/report?format="+format;
  links.append(link);
 }
 menu.addEventListener("keydown",event=>{
  if(event.key==="Escape"){menu.open=false;menu.querySelector("summary").focus();}
 });
 menu.addEventListener("focusout",event=>{
  if(!menu.contains(event.relatedTarget))menu.open=false;
 });
 return menu;
}
function renderReaderHistory(q){
 const root=$("history-study-detail"),report=q.data.report;
 root.dataset.runId=q.run.id;
 const header=node("header",null,"reader-header");
 const back=node("button","← 研究记录","text-button");
 back.addEventListener("click",()=>navigatePrimaryPage("research"));
 const heading=node("div",null,"reader-heading");
 const scope=["报告期 "+report.reading.latest_period_end,"数据保存于 "+stamp(report.observed_at),
  q.run.source_mode==="sample"?"样例数据":"",researchModelLabel(report.metadata?.model_mode)];
 const trace=q.data.trace;
 if(trace?.model_operations?.complete){
  scope.push("已预留 "+trace.model_sends_reserved+" / "+trace.max_model_sends+" 次");
  const uses=trace.steps.filter(step=>step.kind==="model").map(step=>step.usage?.total_tokens);
  if(uses.length===trace.model_sends_reserved&&uses.length&&uses.every(n=>Number.isSafeInteger(n)&&n>=0))
   scope.push(uses.reduce((a,b)=>a+b,0).toLocaleString()+" Token");
 }
 heading.append(node("h2",(report.company?.name||q.run.code)+" · "+q.market+" · "+q.run.code),
  node("p",scope.filter(Boolean).join(" · "),"reading-scope"));
 const actions=node("div",null,"report-actions reader-tools");
 const downloads=[["markdown","下载 Markdown"],["bundle","下载带图阅读包"]];
 if(report.reading.schema_version==="research-reading.5.0")downloads.unshift(["json","下载 JSON"]);
 if(q.data.brief){
  downloads.splice(0,downloads.length,["html","速读版 HTML"],["brief","速读版 Markdown"],["brief_bundle","速读版压缩包"],
    ["json","原报告 JSON"],["markdown","原报告 Markdown"],["bundle","原报告带图阅读包"]);
 }
 actions.append(back);
 if(FINRUN_HISTORY_PRIMARY){
  const code=companyCode(q.market,q.run.code,report.company?.exchange);
  actions.append(companyButton("公司页",()=>openCompany(q.market,code)));
  if(q.data.monitor_enabled!==false&&report.source_mode==="online"&&q.run.status==="succeeded"){
   if(q.data.followable!==false&&q.data.eligibility?.state==="nonfinancial")actions.append(followButton(q.run.id,report.company?.name||code,report.reading.latest_period_end,header));
   else actions.append(node("small","报告版本或资格不适用，暂不能直接关注。"));
  }
 }
 actions.append(researchExport(q.run.id,downloads));
 const records=node("button","报告详情","text-button");
 records.addEventListener("click",()=>{
  const panel=node("section",null,"research-runtime-record");
  const back=node("button","返回阅读报告","text-button");
  back.addEventListener("click",()=>{renderReaderHistory(q);root.querySelector(".reader-tools button").focus();});
  panel.append(back,node("h2","报告详情"));
  if(report.reading.reader?.report_info)panel.append(node("p",report.reading.reader.report_info));
  panel.append(node("h3","运行记录"),runBadge(q.run),
   node("p","模型发送预留："+q.run.model_budget_used+" / "+(q.data?.trace?.max_model_sends||q.run.model_budget_limit||7)+" · 累计活动秒数："+(q.run.active_elapsed_us/1000000).toFixed(1)),
   node("p","报告质量："+researchQuality(report.quality)+" · 来源质量："+researchQuality(report.source_quality)+" · 分析质量："+researchQuality(report.analysis_quality)));
  if(q.data.trace)panel.append(researchUsage(q.data.trace),renderResearchTrace(q.data.trace));
  const cp=node("button","查看检查点","text-button");
  cp.addEventListener("click",async()=>{
   const auth=state.authVersion;
   try{
    const result=await primaryAPI("/v1/history/runs/"+q.run.id+"/checkpoint");
    if(auth===state.authVersion&&historyResearch.selected===q.run.id)cp.replaceWith(node("pre",JSON.stringify(result,null,2)));
   }catch(err){if(auth===state.authVersion&&cp.isConnected)cp.after(node("p",err.message,"form-message error"));}
  });
  panel.append(cp);
  closeEvidenceDrawer();
  root.replaceChildren(panel);
  back.focus();
 });
 actions.append(records);
 header.append(actions,heading);
 const canInvestigate=FINRUN_HISTORY_PRIMARY&&report.reading.schema_version==="research-reading.5.0"&&
  report.rules?.some(rule=>rule.rule_id==="R-03"&&rule.state==="triggered");
 root.replaceChildren(header,renderReadingResearchReport(report,canInvestigate?()=>cashflowInvestigationPanel(q):undefined,q.data.brief));
}
