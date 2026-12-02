"use strict";

function readingDetails(label, children){
  const box=node("details",null,"reading-details");box.append(node("summary",label));
  for(const child of children)box.append(child);return box;
}

function readingEvidence(reading, ids){
  const entries=[];
  for(const id of [...new Set(ids)]){
    const item=reading.evidence_index[id];if(!item)continue;
    const value=item.display,block=node("div",null,"reading-evidence");
    block.append(node("h5",value.period_end+" · "+value.label),
      node("p","精确原值："+(value.raw_decimal===null?"unknown":value.raw_decimal)+" · "+value.unit+" · "+(value.currency||"币种未确认")),
      node("p",item.formula_text),node("p",item.source_note,"muted"));
    block.append(readingDetails("依赖字段与已保存的来源引用",[
      node("p",(item.evidence_refs||[]).join(" · "),"artifact-ref"),
      node("pre",JSON.stringify(item.source_contexts||{},null,2))]));entries.push(block);
  }
  return readingDetails("核对数值、期间与证据",entries);
}

function readingBlock(reading, block, full=false){
  const item=node("article",null,"reading-block");if(full)item.id=block.block_id;
  item.append(node("p",block.text),readingEvidence(reading,block.fact_ids));return item;
}

function safeReadingSVG(text){
  if(typeof text!=="string"||text.length>262144||/<!|<\?/.test(text))return null;
  const doc=new DOMParser().parseFromString(text,"image/svg+xml"),root=doc.documentElement;
  const tags=new Set(["svg","g","rect","circle","line","polyline","path","text","title","desc"]);
  const attrs=new Set(["xmlns","viewBox","role","width","height","fill","stroke","stroke-width","x","y","x1","x2","y1","y2","cx","cy","r","points","d","font-size","text-anchor","transform","data-row","tabindex"]);
  for(const el of [root,...root.querySelectorAll("*")]){
    if(el.namespaceURI!=="http://www.w3.org/2000/svg"||!tags.has(el.localName))return null;
    for(const attr of el.attributes){
      if(!attrs.has(attr.name))return null;
      if(["fill","stroke"].includes(attr.name)&&! /^(none|#[a-fA-F0-9]{3,8})$/.test(attr.value))return null;
    }
  }
  if(root.localName!=="svg")return null;
  return document.importNode(root,true);
}

function readingChart(reading, chart){
  const figure=node("figure",null,"reading-chart");figure.append(node("h4",chart.label));
  const plot=safeReadingSVG(chart.svg),caption=node("p","选择数据点可查看精确值与证据。","reading-chart-value");
  caption.setAttribute("aria-live","polite");
  function choose(index){
    const row=chart.rows[index];if(!row)return;
    caption.replaceChildren(node("strong",row.period_end+" · "+row.text),
      node("span","；精确原值 "+row.raw_decimal+" · "+row.unit+" · "+(row.currency||"币种未确认")),
      readingEvidence(reading,[row.fact_id]));
  }
  if(plot){
    for(const mark of plot.querySelectorAll("[data-row]")){
      const index=Number(mark.getAttribute("data-row")),row=chart.rows[index];if(!row)continue;
      mark.setAttribute("aria-label",row.period_end+" "+row.text);
      mark.addEventListener("focus",()=>choose(index));mark.addEventListener("click",()=>choose(index));
      mark.addEventListener("keydown",event=>{if(event.key==="Enter"||event.key===" "){event.preventDefault();choose(index);}});
    }
    figure.append(plot);
  }else figure.append(node("p","图形无法显示，请查看同源数据表。","status-note"));
  const select=node("select");select.setAttribute("aria-label",chart.label+"的实际报告期");
  for(const [index,row] of chart.rows.entries()){const option=node("option",row.period_end);option.value=String(index);select.append(option);}
  select.addEventListener("change",()=>choose(Number(select.value)));figure.append(select,caption,node("figcaption",chart.note));
  const table=node("table",null,"reading-table"),head=node("tr");
  for(const title of ["实际报告期","显示数值","精确原值","单位 / 原币"])head.append(node("th",title));table.append(head);
  for(const row of chart.rows){const tr=node("tr");for(const value of [row.period_end,row.text,row.raw_decimal,row.unit+" / "+(row.currency||"未确认")])tr.append(node("td",value));table.append(tr);}
  const scroll=node("div",null,"history-scroll");scroll.append(table);
  const omissions=[];
  if(chart.omitted_periods?.length)omissions.push(node("p","未绘制时点："+chart.omitted_periods.join("、")+"；不补点、不补零。","muted"));
  if(chart.unknown_periods?.length)omissions.push(node("p","已选指标缺失时点："+chart.unknown_periods.join("、"),"status-note"));
  figure.append(readingDetails("查看同源精确数据表",[scroll,...omissions]));return figure;
}

function renderReadingResearchReport(report){
  if(report.reading?.schema_version==="research-reading.3.0"||report.reading?.schema_version==="research-reading.4.0"||report.reading?.schema_version==="research-reading.5.0")return renderReaderV3(report);
  if(report.reading?.schema_version==="research-reading.2.0")return renderReaderV2(report);
  const root=node("div",null,"reading-report"),reading=report.reading,review=report.research?.reviewer;
  const statements=report.research?.analyst?.statements||[],accepted=new Set((review?.decisions||[]).filter(d=>d.decision==="accept").map(d=>d.target_id));
  if(!reading||reading.schema_version!=="research-reading.1.0"||reading.snapshot_hash!==report.input_hash||review?.status!=="pass"||statements.some(s=>!accepted.has(s.statement_id)||!reading.coverage_map[s.statement_id])){
    root.append(node("p","阅读内容与获准报告不一致，未展示。","form-message error"));return root;
  }
  const blocks=new Map(reading.blocks.map(b=>[b.block_id,b]));
  if(reading.blocks.some(b=>b.source_statement_ids.some(id=>!accepted.has(id)))||reading.highlights.some(id=>!blocks.has(id))){
    root.append(node("p","阅读内容引用了未获准结论，未展示。","form-message error"));return root;
  }
  root.append(node("p","实际报告期："+reading.latest_period_end+" · 冻结观察："+stamp(report.observed_at),"reading-scope"),node("p",reading.scope_note,"muted"),node("h3","关键发现"));
  const highlights=node("div",null,"reading-highlights");
  for(const id of reading.highlights)highlights.append(readingBlock(reading,blocks.get(id)));root.append(highlights);
  root.append(node("h3","关键财务变化"));
  const table=node("table",null,"reading-table"),head=node("tr");
  for(const label of ["指标","实际口径","本期","已有TTM同比"])head.append(node("th",label));table.append(head);
  for(const row of reading.key_metrics){
    const tr=node("tr"),basis=row.metric.endsWith("_ttm")?"TTM":"时点";
    for(const text of [row.label,row.period_end+" · "+basis,row.value?.text||"未纳入本次分析",row.yoy?.text||(basis==="TTM"?"未纳入本次分析":"不适用")])tr.append(node("td",text));
    table.append(tr);
  }
  const scroll=node("div",null,"history-scroll");scroll.append(table);root.append(scroll);
  for(const chart of reading.charts)root.append(readingChart(reading,chart));
  root.append(node("h3","本次不能判断什么"));
  for(const group of reading.limitations){
    const card=node("article",null,"reading-limitation");
    const refs=group.fact_ids.map(id=>reading.evidence_index[id].display.period_end);
    card.append(node("p",group.metric_labels.join("、")+"："+group.label),node("small","涉及实际报告期："+[...new Set(refs)].sort().join("、")),readingEvidence(reading,group.fact_ids));root.append(card);
  }
  if(!reading.limitations.length)root.append(node("p","本次所选问题没有已记录的数据阻断；不表示已研究全部财务问题。","muted"));
  for(const rule of reading.rule_flags||[])root.append(node("p","既有演示规则 "+rule.rule_id+" · "+(ruleNames[rule.rule_id]||"")+"："+(rule.state_label||rule.state)+"；"+(rule.reason_label||"按原规则计算"),"status-note"));
  root.append(node("h3","待核实项"));
  for(const group of reading.verification_groups){
    const ids=[...new Set(group.members.flatMap(m=>m.fact_ids))];
    root.append(node("p",group.metric_labels.join("、")+"："+group.text),readingEvidence(reading,ids));
  }
  if(!reading.verification_groups.length)root.append(node("p","本次未额外选取待核实请求；数据局限仍保留。","muted"));
  const full=node("div");
  const names={profitability_growth:"盈利与增长",cashflow_quality:"现金流质量",debt_liquidity:"负债与流动性"};
  for(const [topic,label] of Object.entries(names)){
    const section=node("section");section.append(node("h4",label));for(const block of reading.blocks)if(block.topic===topic)section.append(readingBlock(reading,block,true));full.append(section);
  }
  root.append(readingDetails("完整主题分析 · "+statements.length+"条原子结论，展示合并保留全部引用",[full]));
  const coverage=node("div"),statuses={answered:"已回答",partially_answered:"部分回答，存在局限",data_limited:"受数据局限"};
  for(const q of reading.question_results)coverage.append(node("p",q.text+"："+statuses[q.status]),node("small",q.question_id,"artifact-ref"));
  root.append(readingDetails("研究范围与逐题覆盖",[coverage]));
  const appendix=node("div");appendix.append(node("p","未进入研究的指标仅列示，不计入分析覆盖。","muted"));
  for(const period of report.periods){
    const details=node("details");details.append(node("summary",period.period_end));
    const rows=node("table",null,"reading-table");
    for(const [name,value] of Object.entries(period.metrics)){const tr=node("tr");tr.append(node("th",historyMetricName(name)),node("td",value.value_decimal===null?"unknown":value.value_decimal),node("td",value.reason||value.unit+" · "+(value.currency||"")));rows.append(tr);}details.append(rows);appendix.append(details);
  }
  root.append(readingDetails("完整逐期 M2 / TTM 附表",[appendix]));
  const rules=node("div");for(const rule of report.rules)rules.append(node("h4",ruleNames[rule.rule_id]||rule.rule_id),node("p",ruleConditions[rule.rule_id]||""),badge(rule.state),node("p",rule.reason||"按既有规则计算"));
  root.append(readingDetails("四条既有演示规则",[rules]),readingDetails("审计绑定与完整引用",[node("p","冻结快照："+reading.snapshot_hash,"artifact-ref"),node("p","阅读内容："+reading.content_hash,"artifact-ref"),node("pre",JSON.stringify(reading.coverage_map,null,2))]));
  return root;
}

if(typeof errorNames!=="undefined")Object.assign(errorNames,{
  RESEARCH_PROFILE_INCOMPLETE:"研究计划缺少必需的财务问题。",RESEARCH_SLOT_MISMATCH:"研究问题与本次冻结目录不一致。",
  RESEARCH_RELATION_INVALID:"组合关系未通过财务依据校验。",RESEARCH_READING_MISMATCH:"阅读内容与获准报告不一致。"
});

function readerCanonical(value){if(Array.isArray(value))return "["+value.map(readerCanonical).join(",")+"]";if(value&&typeof value==="object")return "{"+Object.keys(value).sort().map(k=>JSON.stringify(k)+":"+readerCanonical(value[k])).join(",")+"}";return JSON.stringify(value);}
// taste-skill-ignore: hexadecimal byte padding, not section numbering.
async function readerDigest(value){const bytes=new TextEncoder().encode(readerCanonical(value));const hash=await crypto.subtle.digest("SHA-256",bytes);return Array.from(new Uint8Array(hash),b=>b.toString(16).padStart(2,"0")).join("");}
function renderReaderV2(report){
 const root=node("article",null,"reading-report reader-v2");root.append(node("p","正在核对阅读内容…"));
 (async()=>{try{
  const reading=report.reading,reader=reading.reader,review=report.research?.reviewer;
  const accepted=new Set((review?.decisions||[]).filter(d=>d.decision==="accept").map(d=>d.target_id));
  const content={...reading};delete content.content_hash;
  const parent={...report};delete parent.reading;delete parent.published_at;delete parent.markdown_sha256;parent.formal_report=false;parent.status="validated_candidate";
  const hashes=await Promise.all([readerDigest(content),readerDigest(parent),readerDigest(report.research.analyst)]);
  if(hashes[0]!==reading.content_hash||hashes[1]!==reading.source_report_hash||hashes[2]!==reading.findings_hash||reading.snapshot_hash!==report.input_hash||review?.status!=="pass"||report.research.analyst.statements.some(s=>!accepted.has(s.statement_id)||!reading.coverage_map[s.statement_id])||reader.opening_source_statement_ids.some(id=>!accepted.has(id))||reader.sections.some(s=>s.source_statement_ids.some(id=>!accepted.has(id))))throw Error("mismatch");
  const charts=new Map(reading.charts.map(c=>[c.chart_id,c]));
  root.replaceChildren(node("h2",reader.title),node("p","实际报告期："+reader.period,"reading-scope"),node("p",reader.provenance,"status-note"),node("p",reader.opening,"reader-opening"));
  for(const section of reader.sections){
   const box=node("section",null,"reader-section");box.append(node("h3",section.title),node("p",section.summary,"reader-summary"));
   for(const text of section.paragraphs)box.append(node("p",text));
   for(const id of section.chart_ids){const chart=charts.get(id);if(!chart)throw Error("chart");
    const figure=node("figure",null,"reader-figure");const desktop=safeReadingSVG(chart.svg),mobile=safeReadingSVG(chart.mobile_svg);if(!desktop||!mobile)throw Error("svg");
    desktop.classList.add("reader-desktop-chart");mobile.classList.add("reader-mobile-chart");figure.append(desktop,mobile);
    const select=node("select");select.setAttribute("aria-label",chart.label+"实际报告期");
    for(const [index,row]of chart.rows.entries()){const option=node("option",row.period_end+" · "+row.text);option.value=String(index);select.append(option);}
    figure.append(select,node("figcaption",chart.note));box.append(figure);
   }root.append(box);
  }
  root.append(node("h3","阅读说明"),node("p",reader.notes,"muted"));
 }catch(error){root.replaceChildren(node("p","阅读内容与获准报告不一致，未展示。","form-message error"));}})();return root;
}
function reader5Table(headers, rows){
 const table=node("table",null,"reading-table"),head=node("tr");for(const text of headers)head.append(node("th",text));table.append(head);
 for(const values of rows){const tr=node("tr");for(const value of values){if(value instanceof Node)tr.append(value);else tr.append(node("td",String(value)));}table.append(tr);}return table;
}
function reader5MetricTable(rows){
 const body=rows.map(row=>{const refs=node("span");for(const anchor of row.evidence_anchors||[]){const a=node("a","依据");a.href="#"+anchor;refs.append(a);}return [row.label,row.period_end+" / "+row.basis,row.value?.text||"无法确认",row.yoy?.text||"不适用或暂未纳入",refs];});
 const scroll=node("div",null,"history-scroll");scroll.append(reader5Table(["指标","实际期间 / 口径","本期","同比","依据"],body));const section=node("section",null,"reader5-metrics");section.append(node("h3","核心指标"),scroll);return section;
}
function reader5ChartTable(chart){
 const statuses={complete:"完整",incomplete:"不完整",not_applicable:"无需回源（缺失项）"};
 const rows=chart.rows.map(row=>[row.period_end,row.label,row.text,row.raw_decimal??"无法确认",row.unit+" / "+(row.currency||"未确认"),statuses[row.source_status]||"未知"]);
 const scroll=node("div",null,"history-scroll");scroll.append(reader5Table(["实际报告期","指标","数值","精确原值","单位 / 原币","来源状态"],rows));const details=readingDetails("同源数据表",[scroll]);details.classList.add("reader5-chart-data");return details;
}

const evidenceDrawerState={returnFocus:null};
function closeEvidenceDrawer(){const drawer=$("evidence-drawer");if(!drawer||drawer.hidden)return;drawer.hidden=true;drawer.replaceChildren();document.body.classList.remove("evidence-open");if(evidenceDrawerState.returnFocus?.isConnected)evidenceDrawerState.returnFocus.focus();evidenceDrawerState.returnFocus=null;}
function openEvidenceDrawer(anchors,evidence,trigger){
 const drawer=$("evidence-drawer");if(!drawer)return;evidenceDrawerState.returnFocus=trigger;drawer.replaceChildren();
 const header=node("header",null,"evidence-drawer-header"),close=node("button","关闭","text-button");close.setAttribute("aria-label","关闭证据抽屉");close.addEventListener("click",closeEvidenceDrawer);
 header.append(node("h3","本段证据 · "+anchors.length+" 项"),close);drawer.append(header);
 const statuses={complete:"完整",incomplete:"不完整",not_applicable:"无需回源（缺失项）"};
 for(const id of anchors){
  const e=evidence.get(id);if(!e)continue;const card=node("section",null,"evidence-card");card.append(node("h4",e.label+" · "+e.period));
  card.append(node("p",e.value+"；精确原值："+(e.raw_value===null?"无法确认":e.raw_value+" "+e.raw_unit)),node("p","币种："+e.currency+" · 范围："+e.scope,"muted"));
  if(e.source_status)card.append(node("p","来源状态："+statuses[e.source_status],"status-note"));
  card.append(node("p","出处："+e.source,"reading-evidence"));
  if(e.source_fields?.length){const fields=node("div");for(const field of e.source_fields)fields.append(node("p",(field.field||"原始字段")+" · "+(field.source_label||field.source_field||"未标注")+" · "+(field.source_field||"未标注"),"fine-print"));card.append(readingDetails("原始字段与引用",[fields]));}
  for(const record of e.source_records||[]){const request=record.request||{};card.append(node("p",(record.provider||"来源未标注")+" · "+(record.kind||"财务字段"),"fine-print"));if(typeof request.url==="string"&&request.url.startsWith("https://")){const link=node("a","打开公共来源请求");link.href=request.url;link.target="_blank";link.rel="noreferrer";card.append(link);}}
  drawer.append(card);
 }
 drawer.hidden=false;document.body.classList.add("evidence-open");close.focus();
}
document.addEventListener("keydown",event=>{if(event.key==="Escape")closeEvidenceDrawer();});

function renderReaderV3(report){
 const root=node("article",null,"reading-report reader-v3");root.append(node("p","正在核对阅读内容…"));
 (async()=>{try{
  const reading=report.reading,p=reading.reader,review=report.research?.reviewer;
  const accepted=new Set((review?.decisions||[]).filter(d=>d.decision==="accept").map(d=>d.target_id));
  const content={...reading};delete content.content_hash;
  const parent={...report};delete parent.reading;delete parent.published_at;delete parent.markdown_sha256;parent.formal_report=false;parent.status="validated_candidate";
  const hashes=await Promise.all([readerDigest(content),readerDigest(parent),readerDigest(report.research.analyst)]);
  const claims=new Map(p.claims.map(c=>[c.claim_id,c])),evidence=new Map(p.evidence.map(e=>[e.anchor,e]));
  if(hashes[0]!==reading.content_hash||hashes[1]!==reading.source_report_hash||hashes[2]!==reading.findings_hash||reading.snapshot_hash!==report.input_hash||review?.status!=="pass"||report.research.analyst.statements.some(s=>!accepted.has(s.statement_id)||!reading.coverage_map[s.statement_id])||report.research.analyst.question_results.some(q=>!accepted.has(q.question_id))||claims.size!==p.claims.length||p.claims.some(c=>c.source_statement_ids.some(id=>!accepted.has(id))||c.evidence_anchors.some(id=>!evidence.has(id)))||reading.blocks.some(b=>!claims.get(p.block_locations[b.block_id])?.block_ids.includes(b.block_id)))throw Error("mismatch");
  root.replaceChildren(node("h2",p.title),node("p","实际报告期："+p.period+"；来源保存于："+p.observed_at.slice(0,10),"reading-scope"),node("h3","关键发现"));
  if(p.headline)root.insertBefore(node("p",p.headline,"reader-opening"),root.querySelector("h3"));
  if(report.research?.interpreter?.schema_version==="research-interpret.1")root.insertBefore(node("p","历史 3.1 解读由模型自由书写，仅通过旧版结构/引用校验，未经过 3.2 程序数值关系校验；派生数值请对照原始证据复核。","status-note failure"),root.querySelector("h3"));
  const evidenceElements=new Map();
  function claim(c,target){let text=c.text;if(c.implication)text+=" 研究含义："+c.implication;if(c.limitations?.length)text+=" 判断边界："+c.limitations.join("；")+"。";if(c.hypothesis)text+=" 假设（待核实）："+c.hypothesis;const para=node("p",text);para.id=c.claim_id;
   if(c.evidence_anchors.length){const link=node("a","依据");link.href="#"+c.evidence_anchors[0];link.setAttribute("aria-label","查看本段 "+c.evidence_anchors.length+" 项证据");link.addEventListener("click",event=>{
    event.preventDefault();openEvidenceDrawer(c.evidence_anchors,evidence,link);
   });para.append(document.createTextNode(" "),link);}target.append(para);
  }
  for(const c of p.summary)claim(c,root);
  if(!p.summary.length)root.append(node("p","本次未形成可列为关键发现的获准结论；请查看研究范围与数据局限。"));
  if(p.metric_table)root.append(reader5MetricTable(p.metric_table));
  const charts=new Map(reading.charts.map(c=>[c.chart_id,c]));
  for(const s of p.sections){const section=node("section",null,"reader-section");section.append(node("h3",s.title));for(const c of s.claims)claim(c,section);
   for(const id of s.chart_ids){const c=charts.get(id);if(!c)throw Error("chart");const desktop=safeReadingSVG(c.svg),mobile=safeReadingSVG(c.mobile_svg);if(!desktop||!mobile)throw Error("svg");desktop.classList.add("reader-desktop-chart");mobile.classList.add("reader-mobile-chart");const figure=node("figure",null,"reader-figure");figure.append(desktop,mobile,node("figcaption",c.note));section.append(figure);if(reading.schema_version==="research-reading.5.0")section.append(reader5ChartTable(c));}root.append(section);
  }
  root.append(node("p",p.notes,"muted"),node("h3","完整分析与证据附录"));
  const history=node("div");history.append(node("p",p.metric_table?"主章节以当前观察和趋势图为主；此处保留逐期比较，不将其冒称同比或单季金额。":"相邻报告日比较已在各主题列明。以下保留另外的获准比较，不将其冒称同比。"));for(const c of p.historical)claim(c,history);root.append(readingDetails(p.metric_table?"历史期间比较":"非相邻报告日比较",[history]));
  const scope=node("div");for(const q of p.questions)scope.append(node("p",q.text+" "+q.status+"。"));for(const v of p.verification)scope.append(node("p",v.text));root.append(readingDetails("研究范围与待核实项",[scope]));
  const appendix=node("div");appendix.append(node("p","仅列本次已选取的"+p.evidence.length+"项事实；未纳入的财务数据不等于已完成分析。精确原值用于核对，显示值有四舍五入。"),node("p","来源只沿用本报告已保存的字段与引用；未记录的供应商、公告链接或页码不补造。"));
  for(const e of p.evidence){appendix.append(node("h4",e.label+" · "+e.period));const sourceStatus=e.source_status?"；来源状态："+({complete:"完整",incomplete:"不完整",not_applicable:"无需回源（缺失项）"}[e.source_status]||"未知")+"。":"";const row=node("p",e.value+"；精确原值："+(e.raw_value===null?"无法确认":e.raw_value+" "+e.raw_unit)+"；底层财务数据币种："+e.currency+"；范围："+e.scope+"。出处："+e.source+"。"+sourceStatus,"reading-evidence");row.id=e.anchor;row.dataset.label=e.label+" · "+e.period;evidenceElements.set(e.anchor,row);appendix.append(row);}root.append(readingDetails("证据附录 · "+p.evidence.length+"项事实",[appendix]));
 }catch(error){root.replaceChildren(node("p","阅读内容与获准报告不一致，未展示。","form-message error"));}})();return root;
}
