"""生成自包含人工语义评审页面；不调用模型或外部资源。"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import argparse

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output', required=True, type=Path)
args = parser.parse_args()
OUT = args.output if args.output.is_absolute() else ROOT / args.output
worksheet = json.loads((OUT / 'annotation-worksheet.json').read_text(encoding='utf-8'))
data = json.dumps(worksheet, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')

TEMPLATE = r'''
<title>FinRun 语义评审</title>
<meta name="claude:viewport-fit-sides" content="cover">
<style>
/* 证据审判台：左侧判定，右侧原文，手机上顺序展开。 */
:root {
  --bg: #f3f5f4;
  --surface: #ffffff;
  --surface-alt: #e9eeeb;
  --fg: #17231e;
  --muted: #56655e;
  --line: #cbd5cf;
  --accent: #176147;
  --accent-soft: #dcebe3;
  --focus: #9a5b16;
  --font-display: "IBM Plex Sans", "Noto Sans SC", sans-serif;
  --font-body: "Noto Sans SC", "Microsoft YaHei", sans-serif;
  --font-data: "IBM Plex Mono", "Cascadia Mono", monospace;
  color-scheme: light;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --bg: #111915;
    --surface: #1a2520;
    --surface-alt: #24332b;
    --fg: #e6eee9;
    --muted: #b2c0b7;
    --line: #3c5145;
    --accent: #72c7a2;
    --accent-soft: #234a39;
    --focus: #e0a85d;
    color-scheme: dark;
  }
}
:root[data-theme="dark"] {
  --bg: #111915;
  --surface: #1a2520;
  --surface-alt: #24332b;
  --fg: #e6eee9;
  --muted: #b2c0b7;
  --line: #3c5145;
  --accent: #72c7a2;
  --accent-soft: #234a39;
  --focus: #e0a85d;
  color-scheme: dark;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--fg);
  font-family: var(--font-body);
  font-size: 15px;
  line-height: 1.65;
  padding-left: max(16px, env(safe-area-inset-left, 0px));
  padding-right: max(16px, env(safe-area-inset-right, 0px));
  padding-block: 24px;
}
button, input, select, textarea { font: inherit; color: inherit; }
button, select, input, textarea { background: var(--surface); border: 1px solid var(--line); border-radius: 5px; }
button { min-height: 40px; padding: 8px 14px; cursor: pointer; }
button:hover { border-color: var(--accent); }
button:focus-visible, input:focus-visible, select:focus-visible, textarea:focus-visible, summary:focus-visible { outline: 3px solid var(--focus); outline-offset: 2px; }
button.primary { background: var(--accent); color: var(--surface); border-color: var(--accent); font-weight: 600; }
button.secondary { background: var(--surface-alt); }
button:disabled { opacity: .5; cursor: not-allowed; }
main { max-width: 1280px; margin: 0 auto; display: grid; gap: 22px; }
.hero { border-top: 5px solid var(--accent); padding-top: 18px; display: grid; gap: 12px; }
h1, h2, h3 { font-family: var(--font-display); text-wrap: balance; margin: 0; }
h1 { font-size: clamp(26px, 4vw, 38px); line-height: 1.2; }
h2 { font-size: 21px; }
h3 { font-size: 17px; }
p { margin: 0; }
.hero p { max-width: 850px; color: var(--muted); }
.notice { border-left: 4px solid var(--accent); background: var(--accent-soft); padding: 12px 14px; }
.summary { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; }
.summary div { background: var(--surface); border: 1px solid var(--line); padding: 12px; }
.summary strong { display: block; font: 600 23px var(--font-data); }
.summary span { color: var(--muted); font-size: 13px; }
.toolbar { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
.status { color: var(--muted); font-size: 13px; }
.status.error { color: var(--focus); }
.section { display: grid; gap: 14px; }
.claim { background: var(--surface); border: 1px solid var(--line); display: grid; grid-template-columns: minmax(0, .95fr) minmax(0, 1.05fr); min-width: 0; }
.judgement, .evidence { padding: 18px; min-width: 0; }
.judgement { border-right: 1px solid var(--line); display: grid; gap: 13px; align-content: start; }
.evidence { background: var(--surface-alt); }
.kicker { color: var(--accent); font: 600 12px var(--font-data); text-transform: uppercase; letter-spacing: .04em; }
.statement { font-size: 16px; line-height: 1.7; }
.meta { color: var(--muted); font: 12px var(--font-data); overflow-wrap: anywhere; }
fieldset { border: 0; padding: 0; margin: 0; display: grid; gap: 7px; min-width: 0; }
legend { font-weight: 600; font-size: 13px; padding: 0; }
.choice { display: flex; flex-wrap: wrap; gap: 10px 14px; }
.choice label { display: flex; gap: 5px; align-items: center; font-size: 13px; }
input[type="radio"] { accent-color: var(--accent); width: 17px; height: 17px; }
select { min-height: 36px; padding: 5px 8px; max-width: 100%; }
textarea { width: 100%; min-height: 86px; padding: 9px; resize: vertical; }
details { border-top: 1px solid var(--line); padding-top: 10px; }
summary { cursor: pointer; font-weight: 600; color: var(--accent); }
.evidence-block { margin-top: 12px; padding-top: 10px; border-top: 1px solid var(--line); }
.source { white-space: pre-wrap; overflow-wrap: anywhere; font-size: 14px; }
.ref { font: 11px var(--font-data); color: var(--muted); overflow-wrap: anywhere; }
.task-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
.task { background: var(--surface); border: 1px solid var(--line); padding: 16px; display: grid; gap: 12px; }
.export { display: grid; gap: 12px; border-top: 1px solid var(--line); padding-top: 18px; }
.export textarea { min-height: 190px; font-family: var(--font-data); font-size: 12px; }
footer { color: var(--muted); font-size: 12px; }
@media (max-width: 850px) {
  .claim { grid-template-columns: 1fr; }
  .judgement { border-right: 0; border-bottom: 1px solid var(--line); }
}
@media (max-width: 600px) {
  .summary, .task-grid { grid-template-columns: 1fr; }
  .judgement, .evidence { padding: 14px; }
  body { font-size: 14px; }
}
@media (prefers-reduced-motion: reduce) { * { scroll-behavior: auto !important; } }
</style>
<main>
  <section class="hero">
    <div class="kicker">CN / HK · 真实调查结果 · 人工评价</div>
    <h1>由你判定证据，而不是由模型给自己打分</h1>
    <p>共 9 个评审目标。请展开每段原文，判断它是否支持对应陈述、是否应被标记，以及是否构成有效新发现。所有标签初始为空，页面不会自动推断。</p>
    <div class="notice">结果通过页面底部的“复制 JSON”返回。请勿只看措辞是否专业；OCR 页还应考虑识别误差和覆盖范围。</div>
  </section>
  <section class="summary" aria-label="评审进度">
    <div><strong id="label-progress">0 / 9</strong><span>Claim 标签已完成</span></div>
    <div><strong id="question-progress">0 / 4</strong><span>问题标签已完成</span></div>
    <div><strong id="other-progress">0 / 2</strong><span>补查与拒答已完成</span></div>
    <div><strong id="task-progress">0 / 2</strong><span>市场任务已完成</span></div>
  </section>
  <section class="toolbar">
    <button type="button" class="secondary" id="save-draft">保存本机草稿</button>
    <button type="button" class="secondary" id="restore-draft">恢复本机草稿</button>
    <span class="status" id="draft-status">草稿仅保存在你的浏览器，不会发送给我。</span>
  </section>
  <section class="section" id="claims" aria-label="Claim 评审"></section>
  <section class="section" id="questions" aria-label="研究问题评审"></section>
  <section class="section" id="followups" aria-label="补查贡献评审"></section>
  <section class="section" id="abstentions" aria-label="拒答合理性评审"></section>
  <section class="section">
    <h2>真实用户任务</h2>
    <p class="status">分别完成 CN 与 HK 任务。先点击“开始”，再阅读上方证据并填写。时间仅用于本次任务记录，不与他人比较。</p>
    <div class="task-grid" id="tasks"></div>
  </section>
  <section class="export">
    <h2>导出评审结果</h2>
    <p class="status">先完成所有 Claim 和问题标签，再复制 JSON。用户任务可以单独复制。复制后把内容粘贴到对话中即可。</p>
    <div class="toolbar">
      <button type="button" class="primary" id="copy-worksheet">复制标注 JSON</button>
      <button type="button" class="secondary" id="copy-tasks">复制用户任务 JSON</button>
      <span class="status" id="export-status"></span>
    </div>
    <textarea id="export-text" aria-label="导出的 JSON" readonly placeholder="点击复制后，JSON 会显示在这里，也可以手动全选。"></textarea>
  </section>
  <footer>FinRun · 证据可追溯研究 · 本页不调用模型、不生成评价、不上传内容</footer>
</main>
<script type="application/json" id="worksheet-data">__DATA__</script>
<script>
const source = JSON.parse(document.getElementById('worksheet-data').textContent);
const state = {claims: {}, questions: {}, followups: {}, abstentions: {}, tasks: {}};
const targetCount = source.cases.reduce((n, c) => n + c.claims.length, 0);
const questionCount = source.cases.reduce((n, c) => n + c.questions.length, 0);
const el = (tag, text, cls) => { const node = document.createElement(tag); if (text !== undefined) node.textContent = text; if (cls) node.className = cls; return node; };
const field = (label, key, value) => ({label, key, value});
const supportOptions = [field('请选择', '', null), field('支持', 'supported', 'supported'), field('部分支持', 'partial', 'partial'), field('不支持', 'unsupported', 'unsupported'), field('不适用', 'not_applicable', 'not_applicable')];
function boolField(name, value, onchange) {
  const wrap = el('div', undefined, 'choice');
  [[true, '是'], [false, '否']].forEach(([v, label]) => {
    const id = name + '-' + v;
    const item = el('label');
    const input = el('input');
    input.type = 'radio'; input.name = name; input.value = String(v); input.id = id; input.checked = value === v;
    input.addEventListener('change', () => onchange(v));
    item.append(input, document.createTextNode(label)); wrap.append(item);
  });
  return wrap;
}
function noteField(id, value, onchange) {
  const input = el('textarea');
  input.id = id; input.value = value || ''; input.placeholder = '可选：说明判断依据、OCR 或覆盖问题';
  input.addEventListener('input', () => onchange(input.value));
  return input;
}
function claimState(target) {
  return state.claims[target] ||= {should_flag: null, evidence_support: null, effective_new_finding: null, notes: ''};
}
function questionState(target) {
  return state.questions[target] ||= {effective_new_question: null, notes: ''};
}
function renderClaims() {
  const root = document.getElementById('claims');
  source.cases.forEach(c => c.claims.forEach(claim => {
    const saved = claimState(claim.target_id);
    const card = el('article', undefined, 'claim');
    const left = el('div', undefined, 'judgement');
    left.append(el('div', c.case_id + ' · ' + claim.claim_type, 'kicker'));
    left.append(el('h3', '判断这段陈述'));
    left.append(el('p', claim.statement, 'statement'));
    left.append(el('p', '模型决定：' + claim.model_decision + ' · ' + claim.target_id, 'meta'));
    const support = el('select'); support.id = 'support-' + claim.target_id;
    supportOptions.forEach(option => { const node = el('option', option.label); node.value = option.value || ''; support.append(node); });
    support.value = saved.evidence_support || '';
    support.addEventListener('change', () => { saved.evidence_support = support.value || null; update(); });
    const sf = el('fieldset'); sf.append(el('legend', '原文支持程度'), support); left.append(sf);
    const flag = el('fieldset'); flag.append(el('legend', '是否应被 Reviewer 标记'), boolField('flag-' + claim.target_id, saved.should_flag, v => { saved.should_flag = v; update(); })); left.append(flag);
    const finding = el('fieldset'); finding.append(el('legend', '是否属于有效新发现'), boolField('finding-' + claim.target_id, saved.effective_new_finding, v => { saved.effective_new_finding = v; update(); })); left.append(finding);
    left.append(noteField('notes-' + claim.target_id, saved.notes, v => { saved.notes = v; update(); }));
    const right = el('div', undefined, 'evidence');
    right.append(el('h3', '实际证据原文'));
    claim.evidence.forEach((item, index) => {
      const detail = el('details'); detail.open = index === 0;
      detail.append(el('summary', '证据 ' + (index + 1) + ' · 展开原文'));
      detail.append(el('p', item.ref, 'ref'), el('p', item.source_text || '没有可用原文', 'source evidence-block'));
      right.append(detail);
    });
    if (!claim.evidence.length) right.append(el('p', '该草案没有提供证据引用。'));
    card.append(left, right); root.append(card);
  }));
}
function renderQuestions() {
  const root = document.getElementById('questions');
  source.cases.forEach(c => c.questions.forEach(question => {
    const saved = questionState(question.target_id);
    const card = el('article', undefined, 'claim');
    const left = el('div', undefined, 'judgement');
    left.append(el('div', c.case_id, 'kicker'), el('h3', '这个问题是否带来有效新研究方向？'));
    left.append(el('p', question.text, 'statement'));
    left.append(el('p', '实际状态：' + question.observed_status, 'meta'));
    const finding = el('fieldset'); finding.append(el('legend', '有效新问题'), boolField('question-' + question.target_id, saved.effective_new_question, v => { saved.effective_new_question = v; update(); })); left.append(finding);
    left.append(noteField('question-notes-' + question.target_id, saved.notes, v => { saved.notes = v; update(); }));
    const right = el('div', undefined, 'evidence'); right.append(el('p', '请结合上方对应 Claim 和证据判断，不因问题看起来复杂就自动算“有效”。', 'source'));
    card.append(left, right); root.append(card);
  }));
}
function followupState(target) {
  return state.followups[target] ||= {contribution: null, notes: ''};
}
function abstentionState(target) {
  return state.abstentions[target] ||= {should_be_unresolved: null, notes: ''};
}
function renderFollowups() {
  const root = document.getElementById('followups');
  const choices = [['', '请选择'], ['decisive', '决定性'], ['new_evidence', '带来新证据'], ['redundant', '重复补查'], ['none', '无贡献']];
  source.cases.forEach(c => c.followups.forEach(item => {
    const saved = followupState(item.target_id);
    const card = el('article', undefined, 'claim');
    const left = el('div', undefined, 'judgement');
    left.append(el('div', c.case_id, 'kicker'), el('h3', '这次补查是否有实际贡献？'));
    left.append(el('p', '补查 query：' + item.query, 'statement'));
    left.append(el('p', '新增实读块：' + item.new_read_refs.length + '；进入 accepted Claim：' + item.used_in_accepted_claims.length, 'meta'));
    const select = el('select'); select.id = 'followup-' + item.target_id;
    choices.forEach(([value, label]) => { const option = el('option', label); option.value = value; select.append(option); });
    select.value = saved.contribution || '';
    select.addEventListener('change', () => { saved.contribution = select.value || null; update(); });
    const fieldset = el('fieldset'); fieldset.append(el('legend', '补查贡献'), select); left.append(fieldset);
    left.append(noteField('followup-notes-' + item.target_id, saved.notes, v => { saved.notes = v; update(); }));
    const right = el('div', undefined, 'evidence'); right.append(el('p', '请结合新增块内容及其是否进入最终答案判断，不因“发生了补查”就自动给贡献。', 'source'));
    card.append(left, right); root.append(card);
  }));
}
function renderAbstentions() {
  const root = document.getElementById('abstentions');
  source.cases.forEach(c => c.abstentions.forEach(item => {
    const saved = abstentionState(item.target_id);
    const card = el('article', undefined, 'claim');
    const left = el('div', undefined, 'judgement');
    left.append(el('div', c.case_id, 'kicker'), el('h3', '这次 unresolved 是否合理？'));
    left.append(el('p', '系统实际输出：unresolved', 'statement'));
    const finding = el('fieldset'); finding.append(el('legend', '是否应该保持 unresolved'), boolField('abstention-' + item.target_id, saved.should_be_unresolved, v => { saved.should_be_unresolved = v; update(); })); left.append(finding);
    left.append(noteField('abstention-notes-' + item.target_id, saved.notes, v => { saved.notes = v; update(); }));
    const right = el('div', undefined, 'evidence'); right.append(el('p', '请结合该市场的证据覆盖判断是否应当拒答；不是越能生成结论越好。', 'source'));
    card.append(left, right); root.append(card);
  }));
}
function taskState(market) {
  return state.tasks[market] ||= {started_at: null, elapsed_seconds: 0, changes: '', evidence: '', unknown: '', errors: 0};
}
function renderTasks() {
  const root = document.getElementById('tasks');
  ['CN', 'HK'].forEach(market => {
    const saved = taskState(market);
    const card = el('section', undefined, 'task');
    card.append(el('h2', market + ' 用户任务'));
    const start = el('button', '开始 ' + market + ' 任务', 'secondary'); start.type = 'button';
    const time = el('span', saved.elapsed_seconds ? saved.elapsed_seconds + ' 秒' : '尚未开始', 'status');
    start.addEventListener('click', () => { if (!saved.started_at) saved.started_at = Date.now(); time.textContent = '计时中'; update(); });
    card.append(start, time);
    [['changes', '写出三项重要变化'], ['evidence', '写出至少一个变化对应的证据 ref'], ['unknown', '写出仍无法确认的事项']].forEach(([key, label]) => {
      const fieldset = el('fieldset'); fieldset.append(el('legend', label));
      const input = el('textarea'); input.id = 'task-' + market + '-' + key; input.value = saved[key];
      input.addEventListener('input', () => { saved[key] = input.value; update(); });
      fieldset.append(input); card.append(fieldset);
    });
    const errors = el('input'); errors.type = 'number'; errors.min = '0'; errors.step = '1'; errors.id = 'task-' + market + '-errors'; errors.value = saved.errors;
    errors.addEventListener('input', () => { saved.errors = Math.max(0, Number(errors.value) || 0); update(); });
    const ef = el('fieldset'); ef.append(el('legend', '完成任务时发现的错误/误读次数'), errors); card.append(ef);
    root.append(card);
  });
}
function completeLabels() {
  return Object.values(state.claims).every(v => typeof v.should_flag === 'boolean' && v.evidence_support && typeof v.effective_new_finding === 'boolean');
}
function completeQuestions() { return Object.values(state.questions).every(v => typeof v.effective_new_question === 'boolean'); }
function completeOther() {
  return Object.values(state.followups).every(v => v.contribution)
    && Object.values(state.abstentions).every(v => typeof v.should_be_unresolved === 'boolean');
}
function completeTask(saved) { return saved.started_at && saved.changes.trim() && saved.evidence.trim() && saved.unknown.trim(); }
function update() {
  const claimsDone = Object.values(state.claims).filter(v => typeof v.should_flag === 'boolean' && v.evidence_support && typeof v.effective_new_finding === 'boolean').length;
  const questionsDone = Object.values(state.questions).filter(v => typeof v.effective_new_question === 'boolean').length;
  const tasksDone = Object.values(state.tasks).filter(completeTask).length;
  const otherDone = Object.values(state.followups).filter(v => v.contribution).length
    + Object.values(state.abstentions).filter(v => typeof v.should_be_unresolved === 'boolean').length;
  const otherTotal = Object.keys(state.followups).length + Object.keys(state.abstentions).length;
  document.getElementById('label-progress').textContent = claimsDone + ' / ' + targetCount;
  document.getElementById('question-progress').textContent = questionsDone + ' / ' + questionCount;
  document.getElementById('other-progress').textContent = otherDone + ' / ' + otherTotal;
  document.getElementById('task-progress').textContent = tasksDone + ' / 2';
}
function stable(value) {
  if (value === null || typeof value !== 'object') return JSON.stringify(value);
  if (Array.isArray(value)) return '[' + value.map(stable).join(',') + ']';
  return '{' + Object.keys(value).sort().map(k => JSON.stringify(k) + ':' + stable(value[k])).join(',') + '}';
}
async function hash(value) {
  const bytes = new TextEncoder().encode(stable(value));
  const digest = await crypto.subtle.digest('SHA-256', bytes);
  return Array.from(new Uint8Array(digest)).map(x => x.toString(16).padStart(2, '0')).join('');
}
function buildWorksheet() {
  const copy = JSON.parse(JSON.stringify(source));
  copy.cases.forEach(c => {
    c.claims.forEach(claim => Object.assign(claim, claimState(claim.target_id)));
    c.questions.forEach(question => Object.assign(question, questionState(question.target_id)));
    c.followups.forEach(item => Object.assign(item, followupState(item.target_id)));
    c.abstentions.forEach(item => Object.assign(item, abstentionState(item.target_id)));
  });
  delete copy.content_hash;
  return copy;
}
function taskResult() {
  const rows = [];
  Object.entries(state.tasks).forEach(([market, saved]) => {
    rows.push({market, started_at: saved.started_at ? new Date(saved.started_at).toISOString() : null,
      elapsed_seconds: saved.started_at ? Math.max(saved.elapsed_seconds, Math.round((Date.now() - saved.started_at) / 1000)) : 0,
      changes: saved.changes, evidence: saved.evidence, unknown: saved.unknown, errors: saved.errors});
  });
  return {schema_version: 'investigation-user-tasks.1', rows, external_model_calls: 0};
}
async function copyText(text, status) {
  const area = document.getElementById('export-text'); area.value = text; area.focus(); area.select();
  try { await navigator.clipboard.writeText(text); status.textContent = '已复制。请粘贴到对话中。'; }
  catch (_) { status.textContent = '已全选文本，请按 Ctrl+C 复制。'; }
}
document.getElementById('copy-worksheet').addEventListener('click', async () => {
  const status = document.getElementById('export-status');
  if (!completeLabels() || !completeQuestions() || !completeOther()) { status.textContent = '仍有 Claim、问题、补查或拒答标签未完成。'; return; }
  const result = buildWorksheet(); result.content_hash = await hash(result);
  await copyText(JSON.stringify(result, null, 2), status);
});
document.getElementById('copy-tasks').addEventListener('click', async () => {
  const status = document.getElementById('export-status');
  await copyText(JSON.stringify(taskResult(), null, 2), status);
});
document.getElementById('save-draft').addEventListener('click', () => {
  try { localStorage.setItem('__STORAGE_KEY__', JSON.stringify(state)); document.getElementById('draft-status').textContent = '草稿已保存在本机浏览器。'; }
  catch (_) { document.getElementById('draft-status').textContent = '当前浏览器不允许保存草稿，请使用复制 JSON。'; }
});
document.getElementById('restore-draft').addEventListener('click', () => { location.reload(); });
try {
  const saved = JSON.parse(localStorage.getItem('__STORAGE_KEY__') || 'null');
  if (saved) {
    Object.assign(state.claims, saved.claims || {});
    Object.assign(state.questions, saved.questions || {});
    Object.assign(state.followups, saved.followups || {});
    Object.assign(state.abstentions, saved.abstentions || {});
    Object.assign(state.tasks, saved.tasks || {});
  }
} catch (_) { /* Storage is optional; the page works without it. */ }
renderClaims(); renderQuestions(); renderFollowups(); renderAbstentions(); renderTasks(); update();
</script>
'''
html = TEMPLATE.replace('__DATA__', data).replace('__STORAGE_KEY__', OUT.name)
path = OUT / 'user-evaluation.html'
path.write_text(html, encoding='utf-8', newline='\n')
manifest = {'schema_version': 'user-evaluation-page.1', 'result': 'pass',
            'external_model_calls': 0, 'labels_prefilled': False,
            'page_sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
(OUT / 'page-manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps({'page': str(path), 'labels_prefilled': False}, ensure_ascii=False, indent=2))
