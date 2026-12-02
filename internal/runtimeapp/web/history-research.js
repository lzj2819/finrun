"use strict";
if(typeof errorNames!=="undefined")Object.assign(errorNames,{RESEARCH_METRIC_REF_FORMAT:"指标引用必须包含实际期间，请查看字段修正记录。",RESEARCH_METRIC_REF_UNKNOWN:"指标引用不属于本次冻结目录。"});
const historyResearch={selected:"",timer:null,generation:0,signature:"",busy:false,request:null,commands:{}};
Object.assign(metricNames,{current_ratio:"流动比率",gross_margin:"毛利率",receivables_revenue:"期末应收 / 累计营收（非周转天数）",inventory_assets:"存货 / 总资产"});
Object.assign(fieldNames,{operating_cost:"营业成本",current_assets:"流动资产",current_liabilities:"流动负债",accounts_receivable:"应收账款",inventory:"存货",total_equity:"所有者权益",noncurrent_liabilities_due_one_year:"一年内到期的非流动负债",capital_expenditure:"资本性支出"});
function historyMetricName(key){if(key.endsWith("_ttm_yoy"))return (fieldNames[key.slice(0,-8)]||key.slice(0,-8))+" TTM 同比";if(key.endsWith("_ttm"))return (fieldNames[key.slice(0,-4)]||key.slice(0,-4))+" TTM";return metricNames[key]||key;}
function resetHistoryResearch(){clearTimeout(historyResearch.timer);historyResearch.generation++;historyResearch.selected="";historyResearch.signature="";historyResearch.commands={};$("history-study-list").replaceChildren();$("history-study-detail").replaceChildren(node("p","选择研究记录，或从历史表格研究一个冻结版本。"));message("history-study-message","");}
function selectHistoryResearch(id){historyResearch.selected=id;historyResearch.signature="";const root=$("history-study-detail");root.dataset.runId="";root.replaceChildren(node("p","正在读取此研究的进度与报告…"));}
async function submitHistoryResearch(body){if(historyResearch.busy)return;const fingerprint=JSON.stringify(body);if(!historyResearch.request||historyResearch.request.fingerprint!==fingerprint)historyResearch.request={fingerprint,key:crypto.randomUUID()};historyResearch.busy=true;const auth=state.authVersion;try{const out=await primaryAPI("/v1/history/runs",{method:"POST",body:{...body,request_key:historyResearch.request.key}});if(auth!==state.authVersion)return;historyResearch.request=null;openHistoryResearch(out.run.run.id);}catch(err){if(auth===state.authVersion)message("history-study-message",err.message,true)}finally{historyResearch.busy=false}}
async function historyResearchPoll(){
 clearTimeout(historyResearch.timer);if(!state.user||!historyPageActive("research"))return;
 const gen=++historyResearch.generation,auth=state.authVersion,reportRoute=FINRUN_HISTORY_PRIMARY&&!!primaryRunID(primaryPages.current);
 let needsPolling=false;
 try{
  const out=await primaryAPI("/v1/history/runs");if(gen!==historyResearch.generation||auth!==state.authVersion)return;
  const list=$("history-study-list");list.replaceChildren();
  for(const q of out.runs){
   const b=node("button",null,"task-card");b.type="button";b.setAttribute("aria-label","查看 "+q.market+" "+q.run.code+" 研究报告");
   b.append(node("strong",q.market+" · "+q.run.code),runBadge(q.run),node("small",stamp(q.run.created_at)),node("span","查看报告","row-action"));
   b.addEventListener("click",()=>openHistoryResearch(q.run.id));list.append(b);
  }
  if(!out.runs.length)list.append(node("p","还没有研究记录。从上方证券代码开始。","empty-row"));
  message("history-study-message","");
  needsPolling=out.runs.some(q=>["queued","starting","running","pausing","cancelling","stopping","checkpoint_saved"].includes(q.run.status));
  if(reportRoute){
   const id=primaryRunID(primaryPages.current);if(historyResearch.selected!==id)selectHistoryResearch(id);
   const q=await primaryAPI("/v1/history/runs/"+id);if(gen!==historyResearch.generation||auth!==state.authVersion)return;
   const sig=JSON.stringify(q);if(sig!==historyResearch.signature){historyResearch.signature=sig;renderHistoryResearch(q)}
   needsPolling=["queued","starting","running","pausing","cancelling","stopping","checkpoint_saved"].includes(q.run.status);
  }
 }catch(err){
  if(gen===historyResearch.generation&&auth===state.authVersion){
   if(reportRoute){const root=$("history-study-detail");root.replaceChildren(node("p","报告读取失败："+err.message,"form-message error"));const back=node("button","返回研究记录","text-button");back.addEventListener("click",()=>navigatePrimaryPage("research"));root.append(back);}
   else message("history-study-message",err.message,true);
  }
 }finally{
  if(needsPolling&&gen===historyResearch.generation&&state.user&&historyPageActive("research"))historyResearch.timer=setTimeout(historyResearchPoll,2000);
 }
}
async function controlHistoryResearch(q,action){const auth=state.authVersion;try{if(action==="retry"&&!window.confirm("重试将创建一个新研究：\n· 使用原任务的冻结数据重新分析，不复用未确认的模型结果；\n· 原任务中未确认的模型调用可能已经产生费用，系统不退款；\n· 原任务保留原状，仅用于审计。"))return;const key=q.run.id+":"+action;const body=action==="retry"?{request_key:historyResearch.commands[key]||(historyResearch.commands[key]=crypto.randomUUID())}:{};const out=await primaryAPI("/v1/history/runs/"+q.run.id+"/"+action,{method:"POST",body});if(auth!==state.authVersion)return;openHistoryResearch(out.run.run.id);}catch(err){if(auth===state.authVersion)message("history-study-message",err.message,true)}}
function renderHistoryResearch(q){if(q.data?.report?.reading?.schema_version==="investigation-reading.1.0"){renderInvestigationHistory(q);return;}if(["research-reading.2.0","research-reading.3.0","research-reading.4.0","research-reading.5.0"].includes(q.data?.report?.reading?.schema_version)){renderReaderHistory(q);return;}const root=$("history-study-detail"),traceOpen=!!root.querySelector("[data-research-trace]")?.open,data=q.data||{};root.dataset.runId=q.run.id;root.replaceChildren(node("h2",q.market+" · "+q.run.code+" · "+(data.company?.name||"")),runBadge(q.run),node("p","模型发送预留："+q.run.model_budget_used+" / "+(q.data.trace?.max_model_sends||7)+" · 累计活动秒数："+(q.run.active_elapsed_us/1000000).toFixed(1)));const controls=node("div",null,"report-actions");const allowed=Array.isArray(q.run.allowed_actions)?q.run.allowed_actions:[];const actions=allowed.filter(a=>["pause","resume","cancel","retry","force_stop"].includes(a));for(const action of actions){const b=node("button",{pause:"暂停",resume:"恢复",cancel:"取消",retry:"用原冻结数据重新研究",force_stop:"强制停止"}[action],"text-button");b.addEventListener("click",()=>{if(action==="force_stop"&&!window.confirm("强制停止会立即终止所属执行：\n· 进行中的模型调用结果将永远未知（可能已产生费用，不退款）；\n· 任务将以 USER_FORCED_STOP 失败，未确认的模型结果不复用；\n· 只能通过“重试该数据版本”从冻结输入新建研究。"))return;controlHistoryResearch(q,action)});controls.append(b)}const cp=node("button","查看检查点","text-button");cp.addEventListener("click",async()=>{const auth=state.authVersion;try{const v=await primaryAPI("/v1/history/runs/"+q.run.id+"/checkpoint");if(auth!==state.authVersion||historyResearch.selected!==q.run.id)return;const text=node("pre",JSON.stringify(v,null,2));cp.replaceWith(text)}catch(err){message("history-study-message",err.message,true)}});controls.append(cp);root.append(controls);if(q.error_code)root.append(node("p",({HISTORY_FINANCIAL_DISPLAY_ONLY:"已核实为金融企业：仅展示数据，未派发模型。",HISTORY_ELIGIBILITY_UNCONFIRMED:"行业资格未确认：仅展示数据，未派发模型。",HISTORY_DISPLAY_ONLY:"当前输入不符合非金融研究资格，未派发模型。"}[q.error_code]||errorNames[q.error_code]||q.error_code),"form-message error"));if(data.observed_at)root.append(node("p","冻结观察："+stamp(data.observed_at)),node("p","历史版本："+data.history_input_hash,"fine-print"));if(data.mapping_warning)root.append(node("p",data.mapping_warning,"status-note"));if(data.trace)root.append(renderResearchTrace(data.trace,traceOpen));const report=data.report;if(!report)return;root.append(node("p",report.metadata.model_mode==="mock"?"模拟模型报告：仅用于验证，不计入真实模型验收。":"真实模型解释；数值及引用已经程序核验。","status-note"),node("p","报告质量："+report.quality+" · 来源质量："+report.source_quality+" · 分析质量："+report.analysis_quality+"（仅指本次声明的计算范围）"));for(const format of (report.schema_version==="history-report.2.8"?["json","markdown","bundle"]:["json","markdown"])){const a=node("a",format==="bundle"?"下载带图阅读包":"下载报告 "+format.toUpperCase(),"download-link");a.href="/v1/history/runs/"+q.run.id+"/report?format="+format;root.append(a)}if(report.schema_version==="history-report.2.8"){root.append(renderReadingResearchReport(report));return;}if(["history-report.2.0","history-report.2.1","history-report.2.2","history-report.2.3","history-report.2.4","history-report.2.5","history-report.2.6","history-report.2.7"].includes(report.schema_version))root.append(renderResearchReport(report));else{root.append(node("h3","经校验的观察"));for(const o of (report.observations||[]))root.append(node("p",o.period_end+" · "+historyMetricName(o.subject_id.split(":").slice(1).join(":"))+"："+(o.value_decimal===null?"unknown · "+o.reason:o.value_decimal)+" · "+o.unit));}root.append(node("h3","最新期四条演示规则"));const rules=node("div",null,"rule-grid");for(const r of report.rules){const card=node("div",null,"rule-card");card.append(node("h4",ruleNames[r.rule_id]),badge(r.state),node("p",ruleConditions[r.rule_id]),node("p",r.reason||"证据可计算"));rules.append(card)}root.append(rules,node("h3","逐期 M2 / TTM"));const scroll=node("div",null,"history-scroll"),table=node("table",null,"history-table"),head=node("tr");head.append(node("th","指标"));for(const row of report.periods)head.append(node("th",row.period_end));table.append(head);for(const key of Object.keys(report.periods[0]?.metrics||{})){const tr=node("tr");tr.append(node("th",historyMetricName(key)));for(const row of report.periods){const m=row.metrics[key],td=node("td");td.append(node("div",m.value_decimal===null?"unknown":m.value_decimal),node("small",m.reason||[m.unit,m.currency].filter(Boolean).join(" · ")));td.title=JSON.stringify({formula:m.formula_id,dependencies:m.dependencies,intervals:m.intervals});tr.append(td)}table.append(tr)}scroll.append(table);root.append(scroll,node("p","比率为比例值；TTM 遵循严格累计法。缺失或不可比保留 unknown；原币不自动换汇。","muted"));}
function renderInvestigationHistory(q){
 const root=$("history-study-detail"),report=q.data.report,identity=report.identity||{};root.dataset.runId=q.run.id;
 const header=node("header",null,"reader-header"),back=node("button","← 研究记录","text-button");back.addEventListener("click",()=>navigatePrimaryPage("research"));
 const heading=node("div",null,"reader-heading");heading.append(node("h2",(identity.company||q.run.code)+" · 冻结证据调查"),node("p",(identity.market||q.market)+" · "+(identity.code||q.run.code)+" · "+(q.run.source_mode==="sample"?"合成/样例证据":"在线公开来源"),"reading-scope"));header.append(back,heading,runBadge(q.run));root.replaceChildren(header);
 const actions=node("div",null,"report-actions reader-tools");for(const [format,label] of [["json","下载 JSON"],["markdown","下载 Markdown"],["bundle","下载阅读包"]]){const a=node("a",label,"download-link");a.href="/v1/history/runs/"+q.run.id+"/report?format="+format;actions.append(a);}
 if((q.run.allowed_actions||[]).includes("retry")){const retry=node("button","用相同冻结证据新建研究","text-button");retry.addEventListener("click",()=>controlHistoryResearch(q,"retry"));actions.append(retry);}root.append(actions);
 root.append(node("p",report.model_mode==="mock"?"模拟模型 canary：只证明运行、恢复与发布合同，不代表真实语义质量。":"调查 canary 报告；结论仅覆盖所引冻结原文。","status-note"));
 const content=node("article",null,"reading-report investigation-report");content.append(node("h3","调查问题"));
 for(const question of report.questions||[]){const card=node("section",null,"research-report-section");card.append(node("h4",question.text),badge(question.status==="answered"?"已回答":"未解决"));content.append(card);}
 content.append(node("h3","已接受发现"));if(!(report.claims||[]).length)content.append(node("p","没有通过审查的实质 Claim；未将未解决项改写为事实。","status-note"));
 for(const claim of report.claims||[]){const card=node("section",null,"research-report-section");card.append(node("h4",claim.claim_type==="company_explanation"?"公司披露解释":"原文观察"),node("p",claim.statement));for(const limitation of claim.limitations||[])card.append(node("p","边界："+limitation,"muted"));const evidence=node("details");evidence.append(node("summary","查看证据引用"));for(const ref of claim.evidence_refs||[])evidence.append(node("p",ref,"artifact-ref"));card.append(evidence);content.append(card);}
 content.append(node("h3","未解决项"));for(const item of report.unresolved||[])content.append(node("p",item.text+"：没有可接受的证据支持答案。","status-note"));
 const audit=node("details");audit.append(node("summary","覆盖、预算与审计绑定"),node("p","模型发送："+report.model_calls+" / 5"),node("p","证据 manifest："+report.evidence_manifest_hash,"artifact-ref"),node("p","报告内容 hash："+report.content_hash,"artifact-ref"),node("pre",JSON.stringify(report.evidence_coverage||{},null,2)));content.append(audit);root.append(content);
 if(q.data.trace)root.append(renderResearchTrace(q.data.trace,false));
}
function renderResearchTrace(trace, open=false) {
  const box=node("details",null,"research-trace");box.dataset.researchTrace="true";box.open=open;
  const steps=Array.isArray(trace.steps)?trace.steps:[];
  box.append(node("summary","执行记录 · "+steps.length+" 步 · 修正发送 "+(trace.repair_sends_reserved||0)+" 次"));
  const list=node("ol",null,"trace-list");
  const labels={planner:"规划",analyst:"分析",reviewer:"审查",writer:"报告组织",fetch_history:"冻结数据",history_metrics:"基础指标",research_validate_candidate:"候选报告校验"};
  const states={running:"执行中",completed:"已完成",failed:"失败",unknown:"结果未知"};
  for(const step of steps){
    const role=/^r_(accept_)?(planner|analyst|reviewer|writer)_([1-3])$/.exec(step.step);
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
$("history-tab").addEventListener("click",historyResearchPoll);$("history-study-latest").addEventListener("click",()=>submitHistoryResearch({market:$("history-market").value,code:$("history-code").value.trim()}));$("history-study-refresh").addEventListener("click",historyResearchPoll);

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

if(typeof errorNames!=="undefined")Object.assign(errorNames,{RESEARCH_NODE_ATTEMPT_LIMIT:"当前节点已达到本轮修正次数上限。",RESEARCH_TOTAL_SEND_LIMIT:"本轮模型发送额度不足，未继续发送。",RESEARCH_REPAIR_EXHAUSTED:"本轮修正机会已用完。",RESEARCH_REVIEW_STOPPED:"审查要求停止，未发布报告。"});

function researchQuality(value){return {complete:"完整",partial:"部分数据",not_applicable:"不适用"}[value]||value||"未标注";}
function renderReaderHistory(q){
 const root=$("history-study-detail"),report=q.data.report;root.dataset.runId=q.run.id;
 const header=node("header",null,"reader-header");
 const back=node("button","← 研究记录","text-button");back.addEventListener("click",()=>navigatePrimaryPage("research"));
 const heading=node("div",null,"reader-heading");heading.append(node("h2",(report.company?.name||q.run.code)+" · "+q.market+" · "+q.run.code),node("p","实际报告期："+report.reading.latest_period_end+" · 来源观察："+stamp(report.observed_at),"reading-scope"));
 header.append(back,heading,runBadge(q.run));
 const quality=node("p","报告："+researchQuality(report.quality)+" · 来源："+researchQuality(report.source_quality)+" · 分析："+researchQuality(report.analysis_quality),"reader-quality");header.append(quality);
 const actions=node("div",null,"report-actions reader-tools");
 for(const [format,label] of [["markdown","下载 Markdown"],["bundle","下载带图阅读包"]]){const a=node("a",label,"download-link");a.href="/v1/history/runs/"+q.run.id+"/report?format="+format;actions.append(a);}
 if(["research-reading.3.0","research-reading.4.0","research-reading.5.0"].includes(report.reading?.schema_version)){
  const info=node("button","报告信息","text-button");info.addEventListener("click",()=>{const panel=node("section");const back=node("button","返回阅读报告","text-button");back.addEventListener("click",()=>renderReaderHistory(q));panel.append(back,node("h2","报告信息"),node("p",report.reading.reader.report_info));root.replaceChildren(panel);});actions.append(info);
 }
 const records=node("button","查看独立运行记录","text-button");
 records.addEventListener("click",()=>{
  const panel=node("section",null,"research-runtime-record");
  const back=node("button","返回阅读报告","text-button");back.addEventListener("click",()=>renderReaderHistory(q));
  panel.append(back,node("h2","运行记录"),runBadge(q.run),node("p","模型发送预留："+q.run.model_budget_used+" / "+(q.data.trace?.max_model_sends||7)+" · 累计活动秒数："+(q.run.active_elapsed_us/1000000).toFixed(1)),node("p","报告质量："+researchQuality(report.quality)+" · 来源质量："+researchQuality(report.source_quality)+" · 分析质量："+researchQuality(report.analysis_quality)));
  if(q.data.trace)panel.append(renderResearchTrace(q.data.trace));
  const cp=node("button","查看检查点","text-button");cp.addEventListener("click",async()=>{try{const auth=state.authVersion;const result=await primaryAPI("/v1/history/runs/"+q.run.id+"/checkpoint");if(auth===state.authVersion&&historyResearch.selected===q.run.id)cp.replaceWith(node("pre",JSON.stringify(result,null,2)));}catch(err){message("history-study-message",err.message,true);}});panel.append(cp);root.replaceChildren(panel);
 });actions.append(records);header.append(actions);
 root.replaceChildren(header,renderReadingResearchReport(report));
}
