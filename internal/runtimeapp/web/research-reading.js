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

function renderReadingResearchReport(report, cashflowInvestigation, brief){
  if(report.reading?.schema_version==="research-reading.3.0"||report.reading?.schema_version==="research-reading.4.0"||report.reading?.schema_version==="research-reading.5.0")return renderReaderV3(report,cashflowInvestigation,brief);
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
 const table=node("table",null,"reading-table"),head=table.createTHead().insertRow();
 for(const text of headers){
  const th=node("th",text);th.scope="col";head.append(th);
 }
 const body=table.createTBody();
 for(const values of rows){
  const tr=node("tr");
  for(const value of values){
   const cell=node("td");
   cell.append(value instanceof Node?value:String(value));
   tr.append(cell);
  }
  body.append(tr);
 }
 return table;
}
function reader5MetricTable(rows,evidence){
 const body=rows.map(row=>{
  const ids=[...new Set(row.evidence_anchors||[])];
  let refs="暂无依据";
  if(ids.length && ids.every(id=>evidence.has(id))){
   refs=node("button","查看 "+ids.length+" 项","text-button metric-evidence");
   refs.type="button";
   refs.setAttribute("aria-label",row.label+"，查看 "+ids.length+" 项依据");
   refs.setAttribute("aria-controls","evidence-drawer");
   refs.addEventListener("click",()=>openEvidenceDrawer(ids,evidence,refs));
  }
  return [row.label,row.period_end+" / "+row.basis,row.value?.text||"无法确认",row.yoy?.text||"不适用或暂未纳入",refs];
 });
 const scroll=node("div",null,"history-scroll");scroll.append(reader5Table(["指标","实际期间 / 口径","本期","同比","依据"],body));const section=node("section",null,"reader5-metrics");section.append(node("h3","核心指标"),scroll);return section;
}
function reader5ChartTable(chart){
 const statuses={complete:"完整",incomplete:"不完整",not_applicable:"无需回源（缺失项）"};
 const rows=chart.rows.map(row=>[row.period_end,row.label,row.text,row.raw_decimal??"无法确认",row.unit+" / "+(row.currency||"未确认"),statuses[row.source_status]||"未知"]);
 const scroll=node("div",null,"history-scroll");scroll.append(reader5Table(["实际报告期","指标","数值","精确原值","单位 / 原币","来源状态"],rows));const details=readingDetails("同源数据表",[scroll]);details.classList.add("reader5-chart-data");return details;
}

const evidenceDrawerState={returnFocus:null};
function closeEvidenceDrawer(){const drawer=$("evidence-drawer");if(!drawer||drawer.hidden)return;drawer.hidden=true;drawer.replaceChildren();document.body.classList.remove("evidence-open");if(evidenceDrawerState.returnFocus?.isConnected)evidenceDrawerState.returnFocus.focus();evidenceDrawerState.returnFocus=null;}
function showEvidenceDrawer(title,cards,trigger){
 const drawer=$("evidence-drawer");if(!drawer)return;evidenceDrawerState.returnFocus=trigger;drawer.replaceChildren();
 const header=node("header",null,"evidence-drawer-header"),close=node("button","关闭","text-button");close.setAttribute("aria-label","关闭证据抽屉");close.addEventListener("click",closeEvidenceDrawer);
 header.append(node("h3",title),close);drawer.append(header,...cards);
 drawer.hidden=false;document.body.classList.add("evidence-open");drawer.scrollTop=0;close.focus({preventScroll:true});
}
function openEvidenceDrawer(anchors,evidence,trigger,sources=[]){
 const cards=[];
 const statuses={complete:"完整",incomplete:"不完整",not_applicable:"无需回源（缺失项）"};
 for(const id of anchors){
  const e=evidence.get(id);if(!e)continue;const card=node("section",null,"evidence-card");card.append(node("h4",e.label+" · "+e.period));
  card.append(node("p",e.value+"；精确原值："+(e.raw_value===null?"无法确认":e.raw_value+" "+e.raw_unit)),node("p","币种："+e.currency+" · 范围："+e.scope,"muted"));
  for(const s of sources.filter(s=>s.Anchor===id&&s.Source.startsWith("chart_"))){
   card.append(node("p",s.Label+"原值（"+s.Currency+"）"+s.Raw+" "+s.Unit));
  }
  if(e.source_status)card.append(node("p","来源状态："+statuses[e.source_status],"status-note"));
  card.append(node("p","出处："+e.source,"reading-evidence"));
  if(e.source_fields?.length){const fields=node("div");for(const field of e.source_fields)fields.append(node("p",(field.field||"原始字段")+" · "+(field.source_label||field.source_field||"未标注")+" · "+(field.source_field||"未标注"),"fine-print"));card.append(readingDetails("原始字段与引用",[fields]));}
  for(const record of e.source_records||[]){const request=record.request||{};card.append(node("p",(record.provider||"来源未标注")+" · "+(record.kind||"财务字段"),"fine-print"));if(typeof request.url==="string"&&request.url.startsWith("https://")){const link=node("a","打开公共来源请求");link.href=request.url;link.target="_blank";link.rel="noreferrer";card.append(link);}}
  cards.push(card);
 }
 showEvidenceDrawer("本段证据 · "+cards.length+" 项",cards,trigger);
}
document.addEventListener("keydown",event=>{if(event.key==="Escape")closeEvidenceDrawer();});

function researchLimitations(report){
 const missing=new Set((report.reading.reader?.evidence||[]).filter(e=>e.raw_value===null).map(e=>e.label).filter(Boolean));
 if(!missing.size)return report.quality==="partial"?"部分数据或结论无法确认，请查看报告详情。":"";
 const labels=[...missing];
 const impacts=[];
 if(missing.has("毛利率"))impacts.push("无法比较毛利率变化");
 if(missing.has("货币资金"))impacts.push("无法核对现金对短期债务的覆盖");
 if(missing.has("一年内到期的非流动负债"))impacts.push("无法完整核对一年内到期债务");
 if(missing.has("长期借款")||missing.has("短期借款"))impacts.push("无法完整比较长短期借款");
 return "未确认："+labels.join("、")+"。"+(impacts.length?impacts.join("，")+"。":"相关指标不能作为判断依据。");
}
function disclosurePanel(d){
 const panel=node("section",null,"filing-notes");
 const pdf=(n,label)=>{
  const link=node("a",label+"第 "+n+" 页");
  link.href=d.url+"#page="+n;link.target="_blank";link.rel="noopener noreferrer";
  return link;
 };
 const current=d.schema==="finrun-disclosure.2";
 panel.append(node("h3","同期公司披露 · "+d.period),
  node("small","公告日期 "+d.disclosed.slice(0,10)+" · PDF 共 "+d.total+" 页 · 选取 "+d.pages.length+" 页"+
    (current?" · 可检索 "+(d.read_pages?.length||0)+" 页":"")),
  node("p",d.coverage,"reading-scope"));
 for(const item of d.items){
  const card=node("article",null,"filing-answer");
  const source=node("small",item.section+" · ");
  source.append(pdf(item.page,item.topic==="bridge"?"调节表 ":"原文 "));
  const quote=node("blockquote",item.quote);
  card.append(node("h4",item.label),source,
   item.topic==="bridge"?readingDetails("核对调节表原文",[quote]):quote,node("p","程序核对 · "+item.note,"reading-scope"));
  if(item.amount_page){
   const row=node("blockquote",item.amount_quote);
   card.append(readingDetails("核对金额与同比 · 第 "+item.amount_page+" 页",[
    node("small","保留原表各列的文字顺序，核对时请以 PDF 的表头和单位为准。"),row,pdf(item.amount_page,"打开金额表 ")]));
  }
  panel.append(card);
 }
 if(d.gaps?.length){
  const missing=node("div",null,"filing-gaps");
  missing.append(node("h4","仍待核实"));
  for(const gap of d.gaps){
   const line=node("p");
   line.append(node("strong",gap.label+"　"),gap.explanation);
   if(gap.page)line.append(" ",pdf(gap.page,"见 "));
   missing.append(line);
  }
  panel.append(missing);
 }
 const refs=[pdf(1,"打开公告 "),node("p","PDF SHA-256 "+d.pdf),node("p","选页 "+d.pages.join("、"))];
 if(current)refs.push(node("p","可检索页 "+(d.read_pages?.join("、")||"无")));
 panel.append(readingDetails("公告文件与选页",refs));
 return panel;
}

function financialBriefView(brief,evidence,investigate){
 const section=node("section",null,"financial-brief");
 function proof(ids,label){
  if(!ids.length||ids.some(id=>!evidence.has(id)))throw Error("missing evidence");
  const button=node("button",label,"text-button brief-proof");
  button.addEventListener("click",()=>openEvidenceDrawer(ids,evidence,button,brief.Sources||[]));
  return button;
 }
 const cmp=brief.Comparison;
 if(cmp){
  // New comparisons cite the bound statement plan, outside the reviewed claims.
  evidence=new Map(evidence);
  for(const s of brief.Sources||[]){
   if(!s.Anchor.startsWith("same_stage_"))continue;
   evidence.set(s.Anchor,{label:s.Label,period:s.Period,value:s.Value,raw_value:s.Raw,
    raw_unit:"原币元",currency:s.Currency,source:s.Source,scope:"合并报表 · 程序复算"});
  }
  section.append(node("div",cmp.Stage+" · "+cmp.Current+" · "+cmp.Currency,"period-caption"));
 }
 section.append(node("h2",brief.Title));
 const more=node("div");
 for(const [i,f] of (brief.Findings||[]).entries()){
  const target=cmp&&i>=3?more:section;
  if(i)target.append(node("h3",f.Title));
  const para=node("p",f.Text);
  para.append(" ",proof(f.Anchors,"查看依据"));
  target.append(para);
 }
 if(more.childElementCount){
  const hidden=brief.Findings.slice(3);
  section.append(readingDetails("展开其余 "+hidden.length+" 项变化与风险提示",[more]));
 }
 if(brief.Research){
  const value=node("section",null,"deep-checks");
  value.append(node("h3","深度研究补充核查"),node("p",brief.Research.Coverage,"reading-scope"));
  for(const check of brief.Research.Checks){
   const text=node("p",check.Text);
   text.append(" ",proof(check.Anchors,"查看核查依据"));
   value.append(node("h4",check.Title),text);
   if(check.Hypothesis)value.append(node("p","模型假设（待核实）　"+check.Hypothesis,"research-hypothesis"));
  }
  section.append(value);
 }
 if(cmp){
  const box=node("section",null,"period-compare");
  box.append(node("h3","本期与上年同期"),node("p","本期 "+cmp.Current,"reading-scope"),node("p","上年同期 "+cmp.Prior,"reading-scope"));
  const table=node("table",null,"brief-table compare-table"),head=node("thead"),labels=node("tr"),body=node("tbody");
  for(const label of ["指标","上年同期","本期","变化"])labels.append(node("th",label));
  head.append(labels);
  for(const row of cmp.Rows){
   const tr=node("tr"),cell=node("th");
   cell.scope="row";cell.append(proof(row.Anchors,row.Label));
   tr.append(cell,node("td",row.Prior),node("td",row.Current),node("td",row.Change));
   body.append(tr);
  }
  table.append(head,body);box.append(table);
  for(const limit of cmp.Limits||[])box.append(node("p",limit,"reading-scope"));
  box.append(readingDetails("程序复算口径与限制",[
   node("p","余额取报告日，其他金额从财年初累计。单季金额用同一财年相邻累计值相减。基期非正时不计算同比增速。"),
   node("p","毛利为营业收入减营业成本。毛利率、合并净利率分别以毛利、合并净利润除以收入。收入影响按上期利润率计算，利润率影响按本期收入计算。两项按原值相加等于利润变动，展示值可能有舍入差异。"),
   node("p","财务数字只能说明变动幅度。具体经营原因需另查公司原文。程序复算独立于模型评审结论。")
  ]));
  section.append(box);
 }
 if(investigate)section.append(investigate());
 for(const text of brief.Notices||[]){
  const para=node("p",text,"brief-notice");
  const source=brief.Sources?.find(s=>text.startsWith(s.Anchor+" · "));
  if(source){
   const button=node("button","核对期间","text-button brief-proof");
   button.addEventListener("click",()=>showEvidenceDrawer("累计同比",[
    node("p",source.Period+" · "+source.Label+" · "+source.Value),
    node("p",source.Source),node("p",source.Raw?"原始比例 "+source.Raw:"基期与本期利润符号不同")
   ],button));
   para.append(" ",button);
  }
  section.append(para);
 }
 if(brief.Disclosures)section.append(disclosurePanel(brief.Disclosures));
 if(brief.Trends?.length){
  const trends=node("section");
  for(const t of brief.Trends){
   trends.append(proof(t.Points.map(v=>v.Anchor),t.Label));
   const row=node("div",null,"brief-trend");
   for(const v of t.Points){
    const cell=node("div");
    cell.append(node("small",v.Date),node("div",v.Value));
    row.append(cell);
   }
   trends.append(row);
  }
  section.append(readingDetails("近三年同期对照 · 点击指标查看依据",[trends]));
 }
 if(brief.Questions?.length){
  const box=node("aside"),list=node("ul");
  for(const q of brief.Questions)list.append(node("li",q));
  box.append(node("h3","下一步核查（原因待证实）"),list);
  section.append(box);
 }
 let group,table;
 for(const row of brief.Rows||[]){
  if(row.Group!==group){
   group=row.Group;
   table=node("table",null,"brief-table");
   const head=node("tr");
   head.append(node("th",group),node("th","数值"));
   if(group!=="报告日")head.append(node("th","同比"));
   table.append(head);
   section.append(table);
  }
  const tr=node("tr"),label=node("td");
  label.append(proof(row.Anchors,row.Label));
  tr.append(label,node("td",row.Value));
  if(group!=="报告日")tr.append(node("td",row.Change));
  table.append(tr);
 }
 section.append(node("p","速读由程序根据冻结数据整理，公司原文单独标注。点击指标名查看原值与来源。增速差按未舍入的同比值计算。","reading-scope"));
 return section;
}

function renderReaderV3(report,cashflowInvestigation,brief){
 const host=node("article",null,"reading-report reader-v3");let root=host;root.append(node("p","正在核对阅读内容…"));
 (async()=>{try{
  const reading=report.reading,p=reading.reader,review=report.research?.reviewer;
  const accepted=new Set((review?.decisions||[]).filter(d=>d.decision==="accept").map(d=>d.target_id));
  const content={...reading};delete content.content_hash;
  const parent={...report};delete parent.reading;delete parent.published_at;delete parent.markdown_sha256;parent.formal_report=false;parent.status="validated_candidate";
  const hashes=await Promise.all([readerDigest(content),readerDigest(parent),readerDigest(report.research.analyst)]);
  const claims=new Map(p.claims.map(c=>[c.claim_id,c])),evidence=new Map(p.evidence.map(e=>[e.anchor,e]));
  if(hashes[0]!==reading.content_hash||hashes[1]!==reading.source_report_hash||hashes[2]!==reading.findings_hash||reading.snapshot_hash!==report.input_hash||review?.status!=="pass"||report.research.analyst.statements.some(s=>!accepted.has(s.statement_id)||!reading.coverage_map[s.statement_id])||report.research.analyst.question_results.some(q=>!accepted.has(q.question_id))||claims.size!==p.claims.length||p.claims.some(c=>c.source_statement_ids.some(id=>!accepted.has(id))||c.evidence_anchors.some(id=>!evidence.has(id)))||reading.blocks.some(b=>!claims.get(p.block_locations[b.block_id])?.block_ids.includes(b.block_id)))throw Error("mismatch");
  if(brief){
   if(brief.Version!=="finrun-brief.1"||brief.SourceHash!==reading.content_hash||brief.Period!==p.period||
      await readerDigest({...brief,Digest:""})!==brief.Digest)throw Error("brief mismatch");
   const archive=node("div");
   host.replaceChildren(financialBriefView(brief,evidence,cashflowInvestigation),readingDetails("原报告、趋势图与完整证据",[archive]));
   root=archive;
   cashflowInvestigation=undefined;
  }
  root.replaceChildren(node("h2",p.title),node("p","实际报告期："+p.period+"；来源保存于："+p.observed_at.slice(0,10),"reading-scope"),node("h3","关键发现"));
  if(p.headline)root.insertBefore(node("p",p.headline,"reader-opening"),root.querySelector("h3"));
  if(report.research?.interpreter?.schema_version==="research-interpret.1")root.insertBefore(node("p","历史 3.1 解读由模型自由书写，仅通过旧版结构/引用校验，未经过 3.2 程序数值关系校验；派生数值请对照原始证据复核。","status-note failure"),root.querySelector("h3"));
  const limitation=researchLimitations(report);
  if(limitation)root.insertBefore(node("p",limitation,"reader-quality"),root.querySelector("h3"));
  function claim(c,target){let text=c.text;if(c.implication)text+=" 研究含义："+c.implication;if(c.limitations?.length)text+=" 判断边界："+c.limitations.join("；")+"。";if(c.hypothesis)text+=" 假设（待核实）："+c.hypothesis;const para=node("p",text);para.id=c.claim_id;
   if(c.evidence_anchors.length){const link=node("a","依据");link.href="#"+c.evidence_anchors[0];link.setAttribute("aria-label","查看本段 "+c.evidence_anchors.length+" 项证据");link.addEventListener("click",event=>{
    event.preventDefault();openEvidenceDrawer(c.evidence_anchors,evidence,link);
   });para.append(document.createTextNode(" "),link);}target.append(para);
  }
  for(const c of p.summary)claim(c,root);
  if(!p.summary.length)root.append(node("p","本次未形成可列为关键发现的获准结论；请查看研究范围与数据局限。"));
  if(p.metric_table)root.append(reader5MetricTable(p.metric_table,evidence));
  const charts=new Map(reading.charts.map(c=>[c.chart_id,c]));
  for(const s of p.sections){const section=node("section",null,"reader-section");section.append(node("h3",s.title));for(const c of s.claims)claim(c,section);
   if(s.topic==="cashflow_quality"&&cashflowInvestigation)section.append(cashflowInvestigation());
   for(const id of s.chart_ids){const c=charts.get(id);if(!c)throw Error("chart");const desktop=safeReadingSVG(c.svg),mobile=safeReadingSVG(c.mobile_svg);if(!desktop||!mobile)throw Error("svg");desktop.classList.add("reader-desktop-chart");mobile.classList.add("reader-mobile-chart");const figure=node("figure",null,"reader-figure");figure.append(desktop,mobile,node("figcaption",c.note));section.append(figure);if(reading.schema_version==="research-reading.5.0")section.append(reader5ChartTable(c));}root.append(section);
  }
  root.append(node("p",p.notes,"muted"),node("h3","完整分析与证据附录"));
  const history=node("div");history.append(node("p",p.metric_table?"主章节以当前观察和趋势图为主；此处保留逐期比较，不将其冒称同比或单季金额。":"相邻报告日比较已在各主题列明。以下保留另外的获准比较，不将其冒称同比。"));for(const c of p.historical)claim(c,history);root.append(readingDetails(p.metric_table?"历史期间比较":"非相邻报告日比较",[history]));
  const scope=node("div");for(const q of p.questions)scope.append(node("p",q.text+" "+q.status+"。"));for(const v of p.verification)scope.append(node("p",v.text));root.append(readingDetails("研究范围与待核实项",[scope]));
  const appendix=node("div");appendix.append(node("p","仅列本次已选取的"+p.evidence.length+"项事实；未纳入的财务数据不等于已完成分析。精确原值用于核对，显示值有四舍五入。"),node("p","来源只沿用本报告已保存的字段与引用；未记录的供应商、公告链接或页码不补造。"));
  for(const e of p.evidence){appendix.append(node("h4",e.label+" · "+e.period));const sourceStatus=e.source_status?"；来源状态："+({complete:"完整",incomplete:"不完整",not_applicable:"无需回源（缺失项）"}[e.source_status]||"未知")+"。":"";const row=node("p",e.value+"；精确原值："+(e.raw_value===null?"无法确认":e.raw_value+" "+e.raw_unit)+"；底层财务数据币种："+e.currency+"；范围："+e.scope+"。出处："+e.source+"。"+sourceStatus,"reading-evidence");row.id=e.anchor;row.dataset.label=e.label+" · "+e.period;appendix.append(row);}root.append(readingDetails("证据附录 · "+p.evidence.length+"项事实",[appendix]));
 }catch(error){host.replaceChildren(node("p","阅读内容与获准报告不一致，未展示。","form-message error"));}})();return host;
}
