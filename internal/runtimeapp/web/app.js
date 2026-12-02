"use strict";

// Source and model strings are always inert text. No HTML/Markdown renderer,
// third-party assets, localStorage, or browser-side model credentials are used.
const useHistoryPrimary = typeof FINRUN_HISTORY_PRIMARY !== "undefined" && FINRUN_HISTORY_PRIMARY;
const $ = (id) => document.getElementById(id);
const state = {user:null, csrf:"", selected:"", runs:[], timer:null, generation:0, authVersion:0, controller:null, report:null, reportID:"", submitting:false, requestKey:"", fingerprint:"", listSignature:"", detailSignature:"", detailData:null, retryKeys:{}, controls:{}, controlNotice:null, checkpoint:null, inspecting:null, inspectController:null};
const monitorState = {active:false, selected:"", rows:[], detail:null, events:[], capacity:0, includeRemoved:false, timer:null, generation:0, controller:null, commands:{}, createRequest:null, requestKey:"", fingerprint:"", notice:"", failure:false};
const statusNames = {queued:"排队中", starting:"准备研究", running:"研究中", checkpoint_ready:"基础分析已保存", succeeded:"已完成", failed:"未完成", interrupted:"已中断", stopping:"正在停止", cancelling:"正在取消", cancelled:"已取消", paused:"已暂停"};
const metricNames = {revenue_yoy:"营业收入同比", parent_net_profit_yoy:"归母净利润同比", operating_cash_flow_yoy:"经营现金流同比", debt_ratio:"资产负债率", net_margin:"合并净利率", cashflow_profit_coverage:"现金流利润覆盖率", operating_cash_flow_change_amount:"经营净现金流绝对变化", cashflow_profit_gap:"经营净现金流与合并净利润差额", previous_debt_ratio:"比较期资产负债率", debt_ratio_change:"资产负债率变化（比例值）"};
const fieldNames = {revenue:"营业收入", parent_net_profit:"归母净利润", net_profit:"合并净利润", operating_cash_flow:"经营活动净现金流", total_assets:"总资产", total_liabilities:"总负债", short_term_borrowings:"短期借款", long_term_borrowings:"长期借款", monetary_funds:"货币资金", operating_cash_receipts:"经营现金流入明细", operating_cash_payments:"经营现金流出明细"};
const ruleNames = {"R-01":"营收下降关注", "R-02":"归母利润下降关注", "R-03":"利润与现金流背离", "R-04":"资产负债率关注"};
const ruleConditions = {"R-01":"可比营业收入同比 ≤ −10%", "R-02":"可比归母净利润同比 ≤ −20%，或从正转负", "R-03":"合并净利润 > 0，且经营净现金流 < 0", "R-04":"资产负债率 ≥ 70%"};
const states = {available:"可计算", not_applicable:"不适用", unknown:"无法判断", triggered:"触发", not_triggered:"未触发"};
const directions = {positive:"为正", negative:"为负", zero:"为零", increase:"增加", decrease:"减少", unchanged:"不变"};
const toolNames = {cashflow_analysis:"现金流质量分析", debt_analysis:"负债结构分析"};
const periodBasisNames = {point_in_time:"期末存量", year_to_date:"年初至报告期末累计", single_quarter:"单季口径", unknown:"口径未确认"};
const latestNames = {source_confirmed_latest:"来源已确认的最新报告", latest_unconfirmed:"最新性未确认", latest_data_pending:"最新报告数据待收录", revision_data_unconfirmed:"修订数据待确认"};
const checkpointPhases = {fetch:"取数与核对", metrics:"基础财务计算", decision:"补充分析范围决策", tool:"补充工具分析", explain:"模型解释与证据校验", propose:"报告校验与发布", done:"分析步骤已完成"};
const recoveryReasons = {ready:"当前检查允许申请恢复；提交时服务端会再次检查。", eligible:"当前检查允许申请恢复；提交时服务端会再次检查。", recovery_not_ready:"旧执行退出、输入或版本尚未满足恢复条件。", budget_exhausted:"原任务累计预算已用尽，不能通过恢复重置预算。", incompatible:"工作流或提示词版本不兼容，请新建研究。", version_mismatch:"工作流或提示词版本不兼容，请新建研究。", CHECKPOINT_VERSION_MISMATCH:"工作流或提示词版本不兼容，请新建研究。", active_resources:"旧执行尚未确认退出，当前不能恢复。", old_execution_unconfirmed:"旧执行尚未确认退出，当前不能恢复。", not_paused:"当前任务状态不允许恢复。", running:"任务仍在执行；此检查点不表示已经暂停。", missing:"当前没有已保存的工作流检查点。", cancelled:"任务已取消，不能恢复。", succeeded:"报告已发布，无需恢复。"};
const reasonNames = {cashflow_quality:"核查经营现金流与利润的关系及变化", leverage_structure:"核查负债率与可取得的结构数据", debt_structure:"核查负债率与可取得的结构数据", sufficient_evidence:"现有证据足够，不再追加补充工具"};
const errorNames = {authentication_required:"本机会话已过期，正在自动恢复。", session_unavailable:"暂时无法读取本机会话，请稍后重试。", csrf_rejected:"页面会话已变化，请刷新后重试。", origin_rejected:"请从本机配置的访问地址打开页面。", invalid_input:"请输入正确的沪深股票代码，例如 600519 或 SZ000858。", invalid_json:"输入内容不符合要求，请检查后重试。", queue_full:"待研究任务已满，请等已有任务完成后重试。", idempotency_conflict:"本次提交内容已变化，请刷新后重新研究。", store_unavailable:"研究记录暂时不可用，请稍后重试。", not_found:"当前身份无法查看此记录，或记录已不存在。", RUNTIME_NOT_READY:"服务正在恢复已有研究，请稍后重试。", MODEL_NOT_CONFIGURED:"尚未配置 DeepSeek 密钥。请完成本机配置后重新研究。", MODEL_KEY_MISSING:"尚未配置 DeepSeek 密钥。请完成本机配置后重新研究。", MODEL_AUTH_FAILED:"模型认证未通过，请检查本机配置。", MODEL_RATE_LIMITED:"模型服务请求受限，请稍后重新研究。", MODEL_AUTHENTICATION:"DeepSeek 认证未通过，请检查本机密钥配置后重新研究。", MODEL_PERMISSION:"当前模型访问权限不足，请核对账户权限和模型配置。", MODEL_RATE_LIMIT:"模型服务请求受限，本次未发布报告，请稍后重新研究。", MODEL_ACCOUNT:"模型账户暂不可用，请检查余额及账户状态后重新研究。", MODEL_SERVICE:"模型服务暂时不可用，本次未发布报告，请稍后重新研究。", MODEL_TIMEOUT_UNKNOWN:"模型请求已超时，尚无法确认调用结果。本次未发布报告，请查看执行记录后再处理。", MODEL_TRANSPORT_UNKNOWN:"模型连接中断，尚无法确认调用结果。本次未发布报告，请查看执行记录后再处理。", MODEL_CORRECTION_EXHAUSTED:"模型解释未通过数值与证据校验，本次未发布报告。已取得的数据保留，可重新研究。", CONTROL_REJECTED:"研究步骤未通过执行检查，本次未发布报告。已取得的数据保留，请查看执行记录后重新研究。", AGENT_INTERNAL:"分析过程发生异常，本次未发布报告。已取得的数据保留，请查看执行记录后重新研究。", WORKER_EXECUTION_FAILED:"分析进程意外停止，本次未发布报告。已取得的数据保留，请查看执行记录后重新研究。", LATEST_DATA_PENDING:"已发现最新报告，财务数据尚未收录。", ANNOUNCEMENT_FETCH_FAILED:"公告查询未完成，不能确认最新财报。", REVISION_DATA_UNCONFIRMED:"已发现修订公告，结构化数据版本尚未确认。"};
Object.assign(errorNames, {control_conflict:"任务状态已变化，当前操作未被接受。请刷新记录后重试。", recovery_not_ready:"旧执行退出、检查点或版本尚未满足恢复条件。请查看检查点后再处理。", budget_exhausted:"原任务累计预算已用尽，不能通过恢复重置预算。", checkpoint_unavailable:"检查点暂时无法读取，请稍后重试。"});
Object.assign(errorNames, {monitor_limit_reached:"最多关注 10 家公司。暂停仍占关注名额，可先移除不再关注的公司。", monitor_cooldown:"检查间隔不足 60 秒，请等待页面提示的时间后再试。", monitor_paused:"这项监测已暂停，请先恢复监测。", monitor_removed:"这项监测已移除，历史报告和事件仍可查看。", monitor_conflict:"监测状态已变化，请刷新后重试。", monitor_unavailable:"监测服务暂时不可用，请稍后重试。"});

Object.assign(errorNames, {RESEARCH_REVISION_UNCHANGED:"返修后的分析内容未改变，研究已停止。原数据和未解决的审查意见已保留。", RESEARCH_REVISION_UNRESOLVED:"返修尚未完成审查要求的修改，研究已停止，未发布报告。"});

function node(tag, text, className) {
  const el = document.createElement(tag);
  if (text !== undefined && text !== null) el.textContent = String(text);
  if (className) el.className = className;
  return el;
}
function message(id, text, error=false) { $(id).textContent = text || ""; $(id).classList.toggle("error", error); }
function stamp(value) {
  if (!value) return "未提供";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString("zh-CN", {timeZone:"Asia/Shanghai", hour12:false});
}
function badge(value, name) {
  const kind = value === "succeeded" || value === "not_triggered" || value === "complete" ? "good" : value === "failed" || value === "triggered" ? "error" : value === "running" || value === "starting" ? "active" : value === "partial" || value === "interrupted" || value === "unknown" ? "warn" : "";
  return node("span", name || statusNames[value] || states[value] || value, "badge " + kind);
}
function runBadge(run) {
  const active = ["starting", "running"].includes(run.status);
  if (active && run.control_intent === "cancel") return badge("interrupted", "取消中");
  if (active && run.control_intent === "pause") return badge("interrupted", "暂停中");
  return badge(run.status);
}
function clearInspection() {
  if (state.inspectController) state.inspectController.abort();
  state.inspectController = null; state.inspecting = null; state.checkpoint = null;
}
function cookieCSRF() {
  const found = document.cookie.split(";").map((part) => part.trim()).find((part) => part.startsWith("finrun_csrf="));
  return found ? decodeURIComponent(found.slice("finrun_csrf=".length)) : "";
}
function stopPolling() {
  state.generation += 1;
  clearTimeout(state.timer);
  state.timer = null;
  if (state.controller) state.controller.abort();
  state.controller = null;
}
function resetSession(text="") {
  if (typeof resetHistory === "function") resetHistory();
  stopPolling();
  resetMonitors();
  clearInspection();
  state.authVersion += 1;
  Object.assign(state, {user:null, csrf:"", selected:"", runs:[], report:null, reportID:"", submitting:false, requestKey:"", fingerprint:"", detailData:null, retryKeys:{}, controls:{}, controlNotice:null});
  $("workspace").hidden = false; $("identity").hidden = true; $("local-label").hidden = false;
  $("task-list").replaceChildren(); $("detail-content").replaceChildren(); $("detail-content").hidden = true; $("detail-empty").hidden = false;
  $("storage-warning").hidden = true;
  message("workspace-message", text, Boolean(text));
}
function activateSession(user, csrf) {
  resetMonitors();
  state.authVersion += 1; state.listSignature = ""; state.detailSignature = "";
  state.user = user; state.csrf = csrf || cookieCSRF();
  $("user-label").textContent = "本机工作区";
  $("workspace").hidden = false; $("identity").hidden = false; $("local-label").hidden = true;
  message("workspace-message", "");
  refreshStorageWarning();
  if (useHistoryPrimary) { if (typeof openPrimaryPageFromLocation === "function") openPrimaryPageFromLocation(); else window.addEventListener("finrun-primary-ready", openPrimaryWhenReady, {once:true}); } else beginPolling();
}
async function refreshStorageWarning() {
  if (!state.user) return;
  try {
    const stats = await api("/v1/storage");
    const el = $("storage-warning");
    if (!el) return;
    const ratios = [stats.quota_used_ratio || 0];
    if (stats.main_store && stats.main_store.quota_used_ratio) ratios.push(stats.main_store.quota_used_ratio);
    const percent = Math.round(Math.max(...ratios) * 100);
    if (percent >= 90) { el.hidden = false; el.classList.add("error"); el.textContent = "存储用量已达 " + percent + "%：配额耗尽后新任务将失败，请尽快清理或归档。"; }
    else if (percent >= 80) { el.hidden = false; el.classList.remove("error"); el.textContent = "存储用量已达 " + percent + "%，接近配额上限。"; }
    else el.hidden = true;
  } catch (_) { /* quota telemetry is best-effort */ }
}
function openPrimaryWhenReady() { if (state.user) openPrimaryPageFromLocation(); }
async function api(path, options={}) {
  if (useHistoryPrimary && !options.primary) path = path.replace(/^\/v1\/(runs|monitors)(?=\/|\?|$)/, "/v1/archive/$1");
  const authVersion = state.authVersion;
  const method = options.method || "GET";
  const headers = {Accept:"application/json"};
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET" && method !== "HEAD") headers["X-CSRF-Token"] = state.csrf || cookieCSRF();
  const response = await fetch(path, {method, headers, body:options.body === undefined ? undefined : JSON.stringify(options.body), credentials:"same-origin", cache:"no-store", signal:options.signal});
  let data = null;
  if (response.status !== 204) {
    const text = await response.text();
    try { data = JSON.parse(text); } catch (_) { data = {error:text.trim()}; }
  }
  if (!response.ok) {
    const code = data && data.error;
    if (response.status === 401 && state.user && authVersion === state.authVersion) {
      resetSession();
      restoreSession();
    }
    const error = new Error(errorNames[code] || (response.status === 503 ? "服务暂时不可用，请稍后重试。" : "请求未完成，请刷新后重试。"));
    error.status = response.status; error.code = code;
    if (code === "monitor_cooldown") { error.retryAfter = Number(data.retry_after_seconds); error.nextManualCheckAt = data.next_manual_check_at; }
    throw error;
  }
  return data;
}
function requestKey() { return "web_" + crypto.randomUUID().replaceAll("-", ""); }

$("research-form").addEventListener("submit", (event) => { event.preventDefault(); submit($("stock-code").value.trim(), "online"); });
$("sample-submit").addEventListener("click", () => submit("000000", "sample"));
$("refresh").addEventListener("click", () => beginPolling());
async function submit(code, mode) {
  if (state.submitting || !state.user) return;
  const upper = code.toUpperCase();
  if (!/^(?:(?:SH|SZ))?\d{6}(?:\.(?:SH|SZ))?$/.test(upper)) { message("research-message", errorNames.invalid_input, true); return; }
  const fingerprint = mode + ":" + upper;
  if (state.fingerprint !== fingerprint || !state.requestKey) { state.fingerprint = fingerprint; state.requestKey = requestKey(); }
  state.submitting = true; $("research-submit").disabled = true; $("sample-submit").disabled = true;
  const authVersion = state.authVersion;
  message("research-message", mode === "sample" ? "正在提交虚构样例；仍使用已配置模型，不计入真实取数验收…" : "正在提交研究…");
  try {
    const result = await api("/v1/runs", {method:"POST", body:{code:upper, source_mode:mode, request_key:state.requestKey}});
    if (authVersion !== state.authVersion || !state.user) return;
    state.requestKey = ""; message("research-message", mode === "sample" ? "虚构样例已提交。报告将明确标识样例来源。" : "研究已提交，取数与模型分析可能需要几分钟。");
    selectRun(result.run.id);
  } catch (error) { if (state.user && authVersion === state.authVersion) message("research-message", error.message, true); }
  finally { state.submitting = false; $("research-submit").disabled = false; $("sample-submit").disabled = false; }
}
function selectRun(id) {
  if (monitorState.active) showWorkspaceView("research", false);
  if (state.selected !== id) { state.report = null; state.reportID = ""; state.detailSignature = ""; state.detailData = null; state.controlNotice = null; clearInspection(); }
  state.selected = id; renderList(); beginPolling();
}
function renderList() {
  const signature = JSON.stringify([state.selected,state.runs]);
  if (signature === state.listSignature) return;
  state.listSignature = signature;
  const list = $("task-list"); list.replaceChildren(); $("task-count").textContent = String(state.runs.length);
  if (!state.runs.length) { list.append(node("p", "暂无研究记录。", "list-note")); return; }
  for (const run of state.runs) {
    const button = node("button", null, "task-button" + (run.id === state.selected ? " selected" : ""));
    button.type = "button"; button.setAttribute("aria-pressed", String(run.id === state.selected));
    const top = node("div", null, "task-top"); top.append(node("span", run.code, "task-code"), runBadge(run));
    button.append(top, node("div", (run.source_mode === "sample" ? "虚构样例" : "联网研究") + " · " + stamp(run.created_at), "task-sub"));
    button.addEventListener("click", () => selectRun(run.id)); list.append(button);
  }
}
function beginPolling() {
  stopPolling(); const generation = state.generation;
  if (!state.user || monitorState.active) return;
  async function tick() {
    if (generation !== state.generation || !state.user) return;
    const controller = new AbortController(); state.controller = controller;
    try {
      const data = await api("/v1/runs?limit=50", {signal:controller.signal});
      if (generation !== state.generation) return;
      state.runs = data.runs || []; renderList();
      if (!state.selected && state.runs.length) state.selected = state.runs[0].id;
      if (state.selected) {
        const id = state.selected;
        const [detail, history] = await Promise.all([api("/v1/runs/"+encodeURIComponent(id), {signal:controller.signal}), api("/v1/runs/"+encodeURIComponent(id)+"/events?limit=100", {signal:controller.signal})]);
        if (generation !== state.generation || id !== state.selected) return;
        if (detail.run.status === "succeeded" && (state.reportID !== id || !state.report)) {
          const report = await api("/v1/runs/"+encodeURIComponent(id)+"/report", {signal:controller.signal});
          if (generation !== state.generation || id !== state.selected) return;
          if (report.formal_report !== true || report.status !== "published") throw new Error("报告尚未正式发布，请稍后刷新。");
          state.report = report; state.reportID = id;
        }
        renderDetail(detail.run, history.events || []); renderList();
      }
      message("workspace-message", "");
    } catch (error) { if (error.name !== "AbortError" && generation === state.generation && state.user) message("workspace-message", error.message, true); }
    finally { if (generation === state.generation && state.user) state.timer = setTimeout(tick, 2000); }
  }
  tick();
}

function section(title) {
  const el = node("section", null, "report-section"); el.append(node("h3", title)); return el;
}
function note(text, failure=false) { return node("div", text, "status-note" + (failure ? " failure" : "")); }
function safeLink(text, value) {
  try {
    const url = new URL(value);
    if (url.protocol !== "https:" || url.username || url.password) return node("span", value || "未提供");
    const a = node("a", text); a.href = url.href; a.target = "_blank"; a.rel = "noopener noreferrer"; return a;
  } catch (_) { return node("span", value || "未提供"); }
}
function table(headers) {
  const wrap = node("div", null, "table-wrap"), el = node("table"), head = node("thead"), row = node("tr"), body = node("tbody");
  for (const text of headers) row.append(node("th", text)); head.append(row); el.append(head, body); wrap.append(el); return {wrap, body};
}
function subjectLabel(id) {
  const parts = String(id).split(".");
  if (parts[0] === "current" || parts[0] === "previous") return (parts[0] === "current" ? "本期" : "比较期") + (fieldNames[parts[1]] || parts[1]);
  if (parts[parts.length-1] === "absolute_change") return (metricNames[parts[0]] || parts[0]) + "对应金额变化";
  return metricNames[parts[parts.length-1]] || id;
}
function eventName(event) {
  const p = event.payload || {};
  const known = {queued:"研究进入队列", attempt_claimed:"已获得执行名额", worker_create_intent:"准备分析环境", worker_created:"分析环境已准备", worker_started:"开始研究", snapshot_frozen:"财报数据已取得并冻结", metrics_checkpoint_saved:"基础指标已保存", report_candidate_staged:"解释与数值校验完成，等待发布", report_published:"正式报告已发布", worker_reconciled:"旧分析环境已核查", operation_completed:"当前步骤结果已保存", operation_failed:"当前步骤未完成", operation_reconciled:"中断步骤已核查", pause_requested:"暂停请求已登记，等待安全边界与退出确认", cancel_requested:"取消请求已登记，等待执行停止", paused:"已确认暂停", resumed:"恢复已重新进入队列", resume_queued:"恢复已重新进入队列", cancelled:"研究已确认取消", review_blocked:"审查终止：有结论被标记为需人工复核（详见事件内容，报告未发布）"};
  if (event.kind === "step_permitted") return stepName(p.step_id);
  if (event.kind === "operation_started") return p.kind === "data" ? "查询财报及财务数据" : p.kind === "model" ? "请求模型分析" : "执行已注册计算工具";
  if (event.kind === "attempt_finished") return "当前执行已结束：" + (statusNames[p.status] || "结果已保存");
  return known[event.kind] || "研究进度已更新";
}
function stepName(id) {
  const value = String(id || "");
  if (value.includes("fetch")) return "取得并核对财报数据";
  if (value.includes("metrics")) return "计算基础财务指标";
  if (value.includes("decide")) return "模型判断补充分析范围";
  if (value.includes("explain")) return "模型组织带证据的解释";
  if (value.includes("publish") || value.includes("validate") || value.includes("propose")) return "校验报告及数值引用";
  if (value.includes("cashflow")) return "补充分析现金流质量";
  if (value.includes("debt")) return "补充分析负债结构";
  return "推进分析步骤";
}
function refreshDetail() {
  state.detailSignature = "";
  if (state.detailData && state.detailData.run.id === state.selected) renderDetail(state.detailData.run, state.detailData.events);
}
function runVersion(run) { return [run.status,run.epoch,run.control_intent || ""].join(":"); }
function controlResult(action, run) {
  if (action === "pause") return run.status === "paused" ? "已确认暂停。继续研究时将使用原检查点与已冻结输入。" : "暂停请求已登记，正在等待当前步骤保存和退出确认。";
  if (action === "cancel") return run.status === "cancelled" ? "已确认取消，所属本机执行已停止。" : "取消请求已登记，正在等待所属本机执行停止并清理。";
  return run.status === "queued" ? "恢复已进入队列；将沿用原检查点、冻结输入及累计预算。" : "恢复请求已处理，请以当前服务端任务状态为准。";
}
async function controlRun(id, action) {
  if (!state.user || state.selected !== id || state.controls[id] || !["pause", "resume", "cancel", "force_stop"].includes(action)) return;
  const request = {id, action, authVersion:state.authVersion}; state.controls[id] = request;
  state.controlNotice = {run_id:id, action, text:"正在提交"+({pause:"暂停",resume:"恢复",cancel:"取消",force_stop:"强制停止"}[action])+"请求…"}; refreshDetail();
  try {
    const result = await api("/v1/runs/"+encodeURIComponent(id)+"/"+action, {method:"POST", body:{}});
    if (request.authVersion !== state.authVersion || !state.user || state.selected !== id) return;
    if (!result || !result.run || result.run.id !== id) throw new Error("控制结果尚未确认，请刷新研究记录。");
    state.runs = state.runs.map((run) => run.id === id ? result.run : run);
    if (state.detailData && state.detailData.run.id === id) state.detailData.run = result.run;
    state.controlNotice = {run_id:id, action, text:controlResult(action,result.run)};
    clearInspection(); renderList();
  } catch (error) {
    if (request.authVersion === state.authVersion && state.user && state.selected === id) {
      state.controlNotice = {run_id:id, error:true, text:error.status ? error.message : "控制请求的结果尚未确认，请刷新研究记录后再处理。"};
    }
  } finally {
    if (state.controls[id] === request) delete state.controls[id];
    if (request.authVersion === state.authVersion && state.user && state.selected === id) { refreshDetail(); beginPolling(); }
  }
}
function projectCheckpoint(data) {
  const out = {};
  for (const key of ["run_id","exists","phase","snapshot_id","snapshot_hash","workflow_version","prompt_version","metrics_ref","report_ref","checkpoint_id","can_resume","reason","compatible","resume_kind"]) {
    if (typeof data[key] === "string" || typeof data[key] === "boolean" || data[key] === null) out[key] = data[key];
  }
  out.next = Array.isArray(data.next) ? data.next.filter((item) => item === "gate" || item === "effect") : [];
  out.model_refs = Array.isArray(data.model_refs) ? data.model_refs.filter((item) => typeof item === "string" && /^[a-f0-9]{64}$/.test(item)) : [];
  out.interrupts = Array.isArray(data.interrupts) ? data.interrupts.filter((item) => item && typeof item.step_id === "string" && typeof item.input_hash === "string").map((item) => ({step_id:item.step_id,input_hash:item.input_hash})) : [];
  return out;
}
async function loadCheckpoint(id) {
  if (!state.user || state.selected !== id || state.inspecting) return;
  const request = {id,authVersion:state.authVersion}; const controller = new AbortController();
  state.inspecting = request; state.inspectController = controller; refreshDetail();
  try {
    const result = await api("/v1/runs/"+encodeURIComponent(id)+"/checkpoint", {signal:controller.signal});
    if (request.authVersion !== state.authVersion || state.selected !== id || state.inspecting !== request) return;
    if (!result || !result.checkpoint || result.checkpoint.run_id !== id) throw new Error("检查点身份未确认，请刷新后重试。");
    const current = state.detailData && state.detailData.run;
    state.checkpoint = {id, data:projectCheckpoint(result.checkpoint), checked_at:new Date().toISOString(), run_version:current && current.id === id ? runVersion(current) : ""};
  } catch (error) {
    if (error.name !== "AbortError" && request.authVersion === state.authVersion && state.selected === id && state.inspecting === request) {
      state.controlNotice = {run_id:id,error:true,text:error.status ? error.message : "检查点尚未读取完成，请稍后重试。"};
    }
  } finally {
    if (state.inspecting === request) { state.inspecting = null; state.inspectController = null; refreshDetail(); }
  }
}
async function retryRun(id) {
  if (!state.user || state.selected !== id || state.controls[id]) return;
  if (!window.confirm("重试将创建一个新研究：\n· 使用原任务的冻结数据重新分析，不复用未确认的模型结果；\n· 原任务中未确认的模型调用可能已经产生费用，系统不退款；\n· 原任务保留原状，仅用于审计。")) return;
  const authVersion = state.authVersion; state.controls[id] = {action:"retry"};
  const key = state.retryKeys[id] || (state.retryKeys[id] = crypto.randomUUID()); refreshDetail();
  try {
    const result = await api("/v1/runs/"+encodeURIComponent(id)+"/retry",{method:"POST",body:{request_key:key}});
    if (authVersion !== state.authVersion || !state.user || state.selected !== id) return;
    if (!result.run || result.run.retry_of !== id) throw new Error("重试关联尚未确认，请刷新记录。");
    selectRun(result.run.id);
  } catch (error) { if (authVersion === state.authVersion && state.selected === id) state.controlNotice = {run_id:id,error:true,text:error.message}; }
  finally { delete state.controls[id]; if (authVersion === state.authVersion && state.user) {refreshDetail();beginPolling();} }
}
function renderControls(container, run) {
  const busy = Boolean(state.controls[run.id]); const pending = ["starting","running"].includes(run.status) && ["pause","cancel"].includes(run.control_intent);
  // The server is the single source of which actions exist; the UI only
  // renders them (plus local busy/pending visual state).
  const allowed = Array.isArray(run.allowed_actions) ? run.allowed_actions : [];
  const actions = node("div", null, "report-actions");
  function button(action, label, disabled=false) {
    const el = node("button", label, "download-link control-"+action); el.type = "button"; el.disabled = disabled;
    el.addEventListener("click", () => action === "inspect" ? loadCheckpoint(run.id) : action === "retry" ? retryRun(run.id) : controlRun(run.id,action)); actions.append(el);
  }
  if (allowed.includes("pause") && !pending) button("pause", "暂停研究", busy);
  if (allowed.includes("resume") && !pending) {
    const observed = state.checkpoint && state.checkpoint.id === run.id && state.checkpoint.run_version === runVersion(run);
    button("resume", run.status === "interrupted" ? "继续研究" : "从检查点恢复", busy || Boolean(observed && state.checkpoint.data.can_resume !== true));
  }
  if (allowed.includes("cancel") && run.control_intent !== "cancel") button("cancel", "取消研究", busy);
  if (allowed.includes("force_stop")) {
    const force = node("button", "强制停止", "download-link control-force_stop");
    force.type = "button"; force.disabled = busy;
    force.addEventListener("click", () => {
      if (!window.confirm("强制停止会立即终止所属执行：\n· 进行中的模型调用结果将永远未知（可能已产生费用，不退款）；\n· 任务将以 USER_FORCED_STOP 失败，未确认的模型结果不复用；\n· 只能通过“重试该数据版本”从冻结输入新建研究。")) return;
      controlRun(run.id, "force_stop");
    });
    actions.append(force);
  }
  if (run.control_intent && run.control_requested_at && ["starting","running"].includes(run.status)) {
    const waited = Math.max(0, Math.round((Date.now() - new Date(run.control_requested_at).getTime()) / 1000));
    container.append(node("p", (run.control_intent === "pause" ? "暂停" : "取消") + "请求已等待约 " + waited + " 秒；软停止会在当前步骤结束后生效（模型单步最长 180 秒），等待过久可选择强制停止。", "status-note"));
  }
  if (allowed.includes("retry")) {
    button("retry","重试该数据版本",busy);
    container.append(node("p","创建关联的新研究，使用原冻结数据；模型和执行预算重新计算。","muted"));
  }
  if (allowed.includes("new_research") && !useHistoryPrimary) {
    const latest=node("button","重新查询最新数据","download-link");latest.type="button";latest.disabled=state.submitting;
    latest.addEventListener("click",()=>submit(run.code,run.source_mode));actions.append(latest);
  }
  if (run.retry_of) container.append(node("p","本次使用原任务冻结数据；关联原研究："+run.retry_of,"muted"));
  button("inspect", state.inspecting && state.inspecting.id === run.id ? "正在读取检查点…" : state.checkpoint && state.checkpoint.id === run.id ? "刷新检查点" : "查看检查点", Boolean(state.inspecting));
  container.append(actions);
  if (allowed.includes("cancel")) container.append(node("p", "取消会停止本机后续步骤与所属执行，不保证撤回已送达模型服务的请求或费用。", "muted"));
  if (state.controlNotice && state.controlNotice.run_id === run.id) container.append(note(state.controlNotice.text, state.controlNotice.error));
}
function renderCheckpoint(container, run) {
  if (!state.checkpoint || state.checkpoint.id !== run.id) return;
  const cp = state.checkpoint.data; const sectionEl = section("检查点与恢复条件");
  sectionEl.append(node("p", "本次检查时间："+stamp(state.checkpoint.checked_at)+"。这是只读检查，不代表已暂停或下一次一定可以恢复。", "muted"));
  if (state.checkpoint.run_version !== runVersion(run)) sectionEl.append(note("任务状态已变化，此次检查结果需刷新。"));
  const list = node("ul", null, "note-list");
  list.append(node("li", cp.exists === true ? "工作流进度已保存；所在阶段："+(checkpointPhases[cp.phase] || "阶段待确认")+"。" : "尚无持久化工作流检查点；早期步骤能否继续，由服务端恢复检查决定。"));
  list.append(node("li", "任务已冻结输入："+(run.snapshot_ref ? run.snapshot_ref.slice(0,16)+"…" : "尚未冻结")+"；检查点关联输入："+(cp.snapshot_hash ? cp.snapshot_hash.slice(0,16)+"…" : "尚未登记")+"。"));
  list.append(node("li", "已用活跃执行时间："+Math.floor((run.active_elapsed_us || 0)/1000000)+" 秒 / 600 秒；任务已用模型请求："+(run.model_budget_used || 0)+" / 6。恢复不会重置预算。"));
  list.append(node("li", "检查点已登记基础指标："+(cp.metrics_ref ? "已保存" : "尚未保存")+"；已登记模型结果："+cp.model_refs.length+" 项。"));
  list.append(node("li", "版本：工作流 "+(cp.workflow_version || "未确认")+"；提示词 "+(cp.prompt_version || "未确认")+"。"));
  list.append(node("li", cp.can_resume === true ? "当前检查允许提交恢复申请，提交时服务端仍会核对退出、版本和预算。" : recoveryReasons[cp.reason] || "当前尚未满足恢复条件，请刷新检查点或查看执行记录。"));
  sectionEl.append(list);
  const raw = node("details", null, "checkpoint-records"); raw.append(node("summary", "查看检查点安全摘要"), node("pre", JSON.stringify(cp,null,2))); sectionEl.append(raw); container.append(sectionEl);
}
function renderDetail(run, events) {
  if (state.controlNotice && state.controlNotice.run_id === run.id && !state.controlNotice.error && !state.controls[run.id]) {
    const action = state.controlNotice.action;
    if (action === "pause" && run.status === "paused" || action === "cancel" && run.status === "cancelled" || action === "resume" && run.status !== "queued") state.controlNotice = null;
  }
  state.detailData = {run,events};
  const signature = JSON.stringify([run,events,state.reportID,state.controls[run.id],state.controlNotice,state.checkpoint,state.inspecting]);
  if (signature === state.detailSignature) return;
  state.detailSignature = signature;
  const content = $("detail-content"); const oldLog = content.querySelector("details.raw-records"), oldOpen = oldLog && oldLog.open;
  content.replaceChildren(); content.hidden = false; $("detail-empty").hidden = true;
  const report = state.reportID === run.id && run.status === "succeeded" ? state.report : null;
  const heading = node("div", null, "detail-heading"), title = node("div");
  title.append(node("h2", report ? report.company.name + " · " + report.company.code : (run.source_mode === "sample" ? "虚构非金融演示公司" : "股票 " + run.code)));
  const meta = node("div", null, "detail-meta"); meta.append(node("span", run.source_mode === "sample" ? "虚构样例 · 000000" : "沪深 A 股 · 联网取数"), node("span", "创建于 " + stamp(run.created_at)));
  title.append(meta); heading.append(title, runBadge(run)); content.append(heading);
  renderControls(content,run);
  const phases = ["取数与核对", "基础计算", "模型分析", "校验与发布"];
  let phase = 0;
  for (const event of events) {
    if (event.kind === "snapshot_frozen") phase = Math.max(phase,1);
    if (event.kind === "metrics_checkpoint_saved") phase = Math.max(phase,2);
    const sid = String((event.payload || {}).step_id || "");
    if (/decide|explain|cashflow|debt/.test(sid)) phase = Math.max(phase,2);
    if (/publish|validate|propose/.test(sid) || event.kind === "report_candidate_staged") phase = 3;
    if (event.kind === "report_published") phase = 4;
  }
  if (run.status === "succeeded") phase = 4;
  const progress = node("div", null, "business-progress");
  phases.forEach((name,index) => { if (index) progress.append(node("span", "→", "progress-arrow")); progress.append(node("span", (index < phase ? "已完成 · " : "") + name, "progress-item " + (index < phase ? "done" : index === phase ? "current" : ""))); });
  content.append(progress);
  if (report) renderReport(content, report, run.id);
  else if (run.control_intent === "cancel" && ["starting","running"].includes(run.status)) content.append(note("取消中：正在等待所属本机执行停止与清理确认。当前尚未取消完成。"));
  else if (run.control_intent === "pause" && ["starting","running"].includes(run.status)) content.append(note("暂停中：等待当前有界步骤保存检查点，并确认所属执行退出。当前尚未暂停完成。"));
  else if (run.status === "paused") content.append(note("已确认暂停，执行名额已释放。恢复会重新排队，沿用原检查点、冻结数据与累计预算。"));
  else if (run.status === "cancelled") content.append(note("已确认取消，后续步骤与所属本机执行已停止。已送达外部模型服务的请求或费用不承诺撤回。"));
  else if (["stopping","cancelling"].includes(run.status)) content.append(note("正在停止处理：等待所属执行退出与清理确认，当前不能恢复。"));
  else if (run.status === "failed") {
    const failed = [...events].reverse().find((e) => e.payload && e.payload.error_code);
    content.append(note(failed ? (errorNames[failed.payload.error_code] || "研究未完成，尚未发布正式报告。已取得的数据保留，请查看执行记录后重新研究。") : "研究未完成，尚未发布正式报告。已取得的数据和计算结果保留在执行记录中。请检查本机配置或数据来源后，新建研究重试。", true));
  } else if (run.status === "checkpoint_ready") content.append(note("基础分析已保存。本次任务没有正式报告；该状态不表示模型解释已经完成。"));
  else if (run.status === "interrupted") content.append(note("旧分析环境已确认退出，本次研究已中断。可查看检查点并申请恢复；服务端会再次核对旧执行、版本与预算。", true));
  else content.append(note(run.status === "queued" ? (run.snapshot_ref ? "研究正在排队。轮到此任务后会沿用已冻结数据与检查点继续研究。" : "研究正在排队。轮到此任务后会开始联网取数。") : "正在核对数据并分析。页面可以刷新，任务仍由本机服务继续执行。"));
  renderCheckpoint(content,run);
  const timelineSection = section("研究过程"), timeline = node("ol", null, "timeline");
  // Business progress hides repetitive execution internals; raw records remain inspectable.
  const visible = events.filter((e) => !["worker_create_intent", "worker_created", "operation_started", "operation_completed"].includes(e.kind));
  for (const event of visible.slice(-14)) {
    const li = node("li", eventName(event)); li.append(node("time", stamp(event.created_at))); timeline.append(li);
  }
  if (!visible.length) timeline.append(node("li", "等待研究开始"));
  timelineSection.append(timeline); content.append(timelineSection);
  const raw = node("details", null, "raw-records"); raw.open = Boolean(oldOpen); raw.append(node("summary", "查看原始执行记录"));
  const text = {task:run, events}; raw.append(node("pre", JSON.stringify(text,null,2))); content.append(raw);
}

function renderReport(container, report, id) {
  const metadata = report.metadata || {}, source = metadata.source || {};
  const reportInfo = section("研究报告"), quality = report.quality === "partial" ? "部分数据" : "本次分析范围内完整";
  reportInfo.append(badge(report.quality, quality));
  reportInfo.append(node("p", "报告期 " + report.current_period.start + " 至 " + report.current_period.end + " · 比较期 " + report.comparison_period.end, "muted"));
  reportInfo.append(node("p", "披露：" + stamp(source.disclosed_at) + "　查询：" + stamp(source.queried_at) + "　财务取数：" + stamp(source.financial_fetched_at), "muted"));
  reportInfo.append(node("p", "最新状态：" + (latestNames[source.latest_status] || source.latest_status || "未提供；不能据此声明最新性") + " · 模型 " + metadata.model + " · " + metadata.model_calls + " 次调用", "muted"));
  const sourceLine = node("p", "公告/原文：", "muted"); sourceLine.append(safeLink("打开来源 ↗", source.announcement_url)); reportInfo.append(sourceLine);
  if (report.source_mode === "sample") reportInfo.append(note("虚构样例：这些数值不是任何真实上市公司的财报，不计入真实联网取数验收。"));
  if (metadata.model_mode !== "live") reportInfo.append(note("模拟模型输出：本报告不计入真实模型验收。", true));
  const links = node("div", null, "report-actions");
  for (const [format,label] of [["markdown","下载 Markdown"],["json","下载结构化结果"]]) {
    const a = node("a", label, "download-link"); a.href = "/v1/runs/"+encodeURIComponent(id)+"/report?format="+format; a.download = "finrun-"+report.company.code+(format === "markdown" ? ".md" : ".json"); links.append(a);
  }
  const follow = node("button", "开启财报监测", "text-button"); follow.type = "button";
  follow.addEventListener("click", () => { showWorkspaceView("monitors"); createMonitor(report.company.code, report.source_mode); }); if (!useHistoryPrimary) links.append(follow);
  reportInfo.append(links); container.append(reportInfo);
  const summary = section("分析摘要"), list = node("ul", null, "report-summary");
  for (const claim of report.claims || []) {
    const text = claim.kind === "hypothesis" ? claim.text : subjectLabel(claim.subject_id)+"："+claim.value_decimal+"（"+(claim.unit === "yuan" ? "元" : "比例值")+"），"+(directions[claim.direction] || claim.direction)+"。";
    const li = node("li", text); li.append(node("small", "证据："+(claim.evidence_ids || []).join("、"), "muted")); list.append(li);
  }
  summary.append(list); container.append(summary);
  const metrics = section("六项基础指标"), metricTable = table(["指标", "比例值", "适用性 / 证据"]);
  for (const [key, value] of Object.entries(report.metrics || {})) {
    const tr = node("tr"), refs = node("td", states[value.status] || value.status);
    refs.append(node("small", (value.evidence_ids || []).map((ref) => ref+"="+((report.evidence[ref] || {}).value_decimal ?? "缺失")).join("；")));
    refs.append(node("small", "公式："+value.formula));
    if (value.reason) refs.append(node("small", value.reason.message));
    tr.append(node("td", metricNames[key] || key), node("td", value.value_decimal ?? "—", "numeric"), refs); metricTable.body.append(tr);
  }
  metrics.append(metricTable.wrap, node("p", "比例值以小数表示，0.1 对应 10%；规则按未舍入原值判断。", "muted")); container.append(metrics);
  const signals = section("财务关注信号"), grid = node("div", null, "rule-grid");
  for (const [key,value] of Object.entries(report.rules || {})) {
    const card = node("div", null, "rule-card"), top = node("div", null, "rule-top"); top.append(node("h4", key+" · "+(ruleNames[key] || key)), badge(value.state));
    card.append(top, node("p", ruleConditions[key] || value.condition), node("p", "证据："+(value.evidence_ids || []).join("、"))); grid.append(card);
  }
  signals.append(grid, node("p", "阈值为本项目演示规则，不是行业标准或投资评级。", "muted")); container.append(signals);
  const tools = section("Agent 补充分析");
  for (const decision of metadata.tool_decisions || []) {
    const line = node("p", "工具选择：" + (decision.tool_name ? toolNames[decision.tool_name] || decision.tool_name : "分析范围判断"), "muted");
    line.append(node("span", " · "+(reasonNames[decision.reason_code] || "选择理由与引用见执行记录")+"；证据："+(decision.evidence_ids || []).join("、"))); tools.append(line);
  }
  if (!Object.keys(report.supplemental || {}).length) tools.append(node("p", "本次未选择补充工具。模型选择依据已保存在本次任务记录中。", "muted"));
  for (const [name,result] of Object.entries(report.supplemental || {})) {
    const block = node("div", null, "tool-block"); block.append(node("h4", toolNames[name] || name));
    for (const [key,metric] of Object.entries(result.metrics || {})) block.append(node("p", (metricNames[key] || key)+"："+(metric.value_decimal ?? "无法计算")+"（"+(metric.unit === "yuan" ? "元" : "比例值")+"）；"+(states[metric.status] || metric.status)));
    for (const item of result.uncovered_items || []) block.append(node("p", "未覆盖："+(fieldNames[item.field_id] || item.field_id)+"。冻结数据无该字段，未估算、未填零。"));
    tools.append(block);
  }
  container.append(tools);
  const limitations = section("数据不足与分析范围"), notes = node("ul", null, "note-list");
  notes.append(node("li", report.scope_notice));
  const allLimits = [...(report.limitations || []), ...Object.values(report.supplemental || {}).flatMap((tool) => tool.limitations || [])];
  for (const item of allLimits) notes.append(node("li", (metricNames[item.metric_id] || item.metric_id)+"："+(states[item.status] || item.status)+"；"+(item.reason || {}).message));
  if (!allLimits.length) notes.append(node("li", "已计算指标没有字段缺失；补充工具未覆盖范围已在上文列出。"));
  limitations.append(notes); container.append(limitations);
  const evidence = section("数值证据与来源"), evidenceTable = table(["字段 / 期间", "原始值", "来源引用"]);
  for (const [ref,item] of Object.entries(report.evidence || {})) {
    const tr = node("tr"), field = node("td", subjectLabel(ref)); field.append(node("small", item.period.end+" · "+(periodBasisNames[item.period_basis] || "口径未确认")));
    const value = node("td", item.value_decimal ?? "缺失", "numeric"); value.append(node("small", item.currency+" / "+item.amount_unit));
    const source = node("td"); source.append(safeLink("查看来源 ↗", item.source_ref));
    tr.append(field,value,source); evidenceTable.body.append(tr);
  }
  evidence.append(evidenceTable.wrap); container.append(evidence);
}

const monitorStatusNames = {initializing:"正在建立完整基准", idle:"等待下次检查", ready:"等待下次检查", checking:"正在检查披露", waiting_data:"等待财务数据", latest_data_pending:"等待财务数据", revision_unconfirmed:"修订数据待确认", revision_data_unconfirmed:"修订数据待确认", waiting_confirmation:"修订数据待确认", pending_analysis:"发现版本，待分析", analysis_pending:"发现版本，待分析", queue_full:"研究队列已满，版本待分析", analyzing:"新版本研究中", analysis_failed:"版本分析未完成", failed:"最近检查未完成", check_failed:"最近检查未完成", no_update:"本次检查无更新", partial:"部分分析完成", completed:"本次分析完成", paused:"监测已暂停", removed:"已移除，历史保留"};
const monitorEventNames = {monitor_created:"开启监测", monitor_paused:"暂停监测", monitor_resumed:"恢复监测", monitor_removed:"移除监测，历史保留", version_discovered:"发现财报或有效数据新版本", discovered:"发现财报或有效数据新版本", analysis_queued:"新版本已进入研究队列", analysis_failed:"版本分析未完成", analysis_partial:"部分分析完成，不更新完整基准", analysis_completed:"版本分析完成", baseline_initialized:"建立首份完整基准", baseline_advanced:"完整基准已推进", check_failed:"检查未完成", waiting_data:"发现公告，等待财务数据", revision_unconfirmed:"修订已发现，数据待确认", signal_changed:"关注信号比较", rule_changed:"关注信号比较", historical_report:"迟到版本作为历史报告保留"};
const monitorChangeNames = {added:"新增关注", new:"新增关注", persistent:"持续关注", continued:"持续关注", resolved:"关注解除", incomparable:"无法比较，不能视为解除", not_comparable:"无法比较，不能视为解除"};
Object.assign(monitorStatusNames, {waiting_baseline:"等待建立完整基准",checking_recovery:"检查仍待核对",queued:"新版本研究排队中",starting:"准备新版本研究",running:"新版本研究中",succeeded:"版本分析完成",interrupted:"关联研究已中断"});
Object.assign(monitorEventNames, {partial_completed:"部分分析完成，不更新完整基准",historical_completed:"迟到版本作为历史报告保留",baseline_established:"建立首份完整基准",rule_incomparable:"口径无法比较，不能视为解除",rule_added:"新增关注信号",rule_persisted:"关注信号持续",rule_resolved:"关注信号解除"});
monitorChangeNames.persisted = "持续关注";

function stopMonitorPolling(abortMutations=false) {
  monitorState.generation += 1; clearTimeout(monitorState.timer); monitorState.timer = null;
  if (monitorState.controller) monitorState.controller.abort(); monitorState.controller = null;
  if (abortMutations) {
    for (const command of Object.values(monitorState.commands)) command.controller.abort();
    monitorState.commands = {};
    if (monitorState.createRequest) monitorState.createRequest.controller.abort();
    monitorState.createRequest = null;
  }
}
function resetMonitors() {
  stopMonitorPolling(true);
  Object.assign(monitorState, {active:false,selected:"",rows:[],detail:null,events:[],capacity:0,includeRemoved:false,commands:{},createRequest:null,requestKey:"",fingerprint:"",notice:"",failure:false,listSignature:"",detailSignature:""});
  $("research-view").hidden = false; $("monitors-view").hidden = true;
  $("research-tab").setAttribute("aria-pressed", "true"); $("monitors-tab").setAttribute("aria-pressed", "false");
  $("research-tab").classList.toggle("selected", true); $("monitors-tab").classList.toggle("selected", false);
  $("monitor-list").replaceChildren(); $("monitor-detail").replaceChildren(); $("monitor-detail").hidden = true; $("monitor-empty").hidden = false;
  $("monitor-code").value = ""; message("monitor-message", "");
}
function showWorkspaceView(view, poll=true) {
  if (typeof resetHistory === "function") resetHistory();
  const monitors = view === "monitors"; monitorState.active = monitors;
  $("research-view").hidden = monitors; $("monitors-view").hidden = !monitors;
  $("research-tab").setAttribute("aria-pressed", String(!monitors)); $("monitors-tab").setAttribute("aria-pressed", String(monitors));
  $("research-tab").classList.toggle("selected", !monitors); $("monitors-tab").classList.toggle("selected", monitors);
  if (monitors) { stopPolling(); clearInspection(); if (poll) beginMonitorPolling(); }
  else { stopMonitorPolling(true); if (poll) beginPolling(); }
}
function monitorNotice(text, failure=false) { monitorState.notice = text; monitorState.failure = failure; message("monitor-message", text, failure); }
function selectMonitor(id) {
  if (id !== monitorState.selected) { monitorState.detail = null; monitorState.events = []; monitorState.detailSignature = ""; monitorNotice(""); }
  monitorState.selected = id; renderMonitorList(); beginMonitorPolling();
}
function beginMonitorPolling() {
  stopMonitorPolling(); if (!state.user || !monitorState.active) return;
  const generation = monitorState.generation, authVersion = state.authVersion;
  async function tick() {
    if (generation !== monitorState.generation || authVersion !== state.authVersion || !state.user || !monitorState.active) return;
    const controller = new AbortController(); monitorState.controller = controller;
    try {
      const list = await api("/v1/monitors"+(monitorState.includeRemoved ? "?include_removed=true" : ""), {signal:controller.signal});
      if (generation !== monitorState.generation || authVersion !== state.authVersion) return;
      monitorState.rows = list.monitors || []; monitorState.capacity = Number(list.capacity_used) || 0;
      if (!monitorState.selected && monitorState.rows.length) monitorState.selected = monitorState.rows[0].id;
      renderMonitorList();
      if (monitorState.selected) {
        const id = monitorState.selected, after = monitorState.events.reduce((value,item) => Math.max(value, Number(item.seq) || 0), 0);
        const [detail, history] = await Promise.all([api("/v1/monitors/"+encodeURIComponent(id), {signal:controller.signal}), api("/v1/monitors/"+encodeURIComponent(id)+"/events?after="+after+"&limit=100", {signal:controller.signal})]);
        if (generation !== monitorState.generation || authVersion !== state.authVersion || id !== monitorState.selected) return;
        monitorState.detail = detail;
        const events = new Map(monitorState.events.map(item => [item.seq,item])); for (const event of history.events || []) events.set(event.seq,event);
        monitorState.events = [...events.values()].sort((a,b) => a.seq-b.seq).slice(-200); renderMonitorDetail();
      }
    } catch (error) { if (error.name !== "AbortError" && generation === monitorState.generation && authVersion === state.authVersion && state.user) monitorNotice(error.message, true); }
    finally { if (generation === monitorState.generation && authVersion === state.authVersion && state.user && monitorState.active) monitorState.timer = setTimeout(tick, 3000); }
  }
  tick();
}
async function createMonitor(code, mode) {
  if (!state.user || monitorState.createRequest || !monitorState.active) return;
  const upper = String(code).trim().toUpperCase();
  if (!/^(?:(?:SH|SZ))?\d{6}(?:\.(?:SH|SZ))?$/.test(upper) || !["online","sample"].includes(mode)) { monitorNotice(errorNames.invalid_input,true); return; }
  const fingerprint = mode+":"+upper;
  if (fingerprint !== monitorState.fingerprint || !monitorState.requestKey) { monitorState.fingerprint = fingerprint; monitorState.requestKey = requestKey(); }
  const request = {authVersion:state.authVersion,generation:monitorState.generation,controller:new AbortController()}; monitorState.createRequest = request; renderMonitorList(); monitorNotice("正在登记监测…");
  try {
    const result = await api("/v1/monitors", {method:"POST",body:{code:upper,source_mode:mode,request_key:monitorState.requestKey},signal:request.controller.signal});
    if (request.authVersion !== state.authVersion || request.generation !== monitorState.generation || !state.user || !monitorState.active || monitorState.createRequest !== request) return;
    monitorState.requestKey = ""; monitorState.selected = result.monitor.id; monitorState.detail = null; monitorState.events = []; monitorState.detailSignature = "";
    monitorNotice(mode === "sample" ? "虚构样例监测已登记，不代表真实公司披露。" : "监测已登记，后台将检查当前版本。已有完整报告时建立基准，否则安排基准研究。"); beginMonitorPolling();
  } catch (error) { if (error.name !== "AbortError" && request.authVersion === state.authVersion && request.generation === monitorState.generation && monitorState.active && monitorState.createRequest === request) monitorNotice(error.message,true); }
  finally { if (monitorState.createRequest === request) { monitorState.createRequest = null; renderMonitorList(); } }
}
async function mutateMonitor(id, action, enabled) {
  if (!state.user || !monitorState.active || monitorState.selected !== id || monitorState.commands[id]) return;
  const request = {authVersion:state.authVersion,generation:monitorState.generation,controller:new AbortController()}; monitorState.commands[id] = request; renderMonitorDetail();
  try {
    const method = action === "check" ? "POST" : action === "remove" ? "DELETE" : "PATCH";
    const result = await api("/v1/monitors/"+encodeURIComponent(id)+(action === "check" ? "/check" : ""), {method,body:action === "enabled" ? {enabled} : {},signal:request.controller.signal});
    if (request.authVersion !== state.authVersion || request.generation !== monitorState.generation || !state.user || !monitorState.active || monitorState.selected !== id || monitorState.commands[id] !== request) return;
    if (monitorState.detail) monitorState.detail.monitor = result.monitor;
    monitorNotice(action === "check" ? "检查已登记，后台结果就绪后更新；收到请求不表示财报没有变化。" : action === "remove" ? "监测已移除，历史报告和事件保留；已创建的研究任务继续按其状态执行。" : enabled ? "监测已恢复，后续按计划检查，也可手动检查当前版本。" : "监测已暂停，不再启动后续检查；已经创建的研究任务不会自动取消。"); beginMonitorPolling();
  } catch (error) {
    if (error.name !== "AbortError" && request.authVersion === state.authVersion && request.generation === monitorState.generation && state.user && monitorState.active && monitorState.selected === id && monitorState.commands[id] === request) {
      if (error.code === "monitor_cooldown" && monitorState.detail) {
        const seconds = Number.isFinite(error.retryAfter) && error.retryAfter > 0 && error.retryAfter <= 60 ? error.retryAfter : 60;
        monitorState.detail.monitor.next_manual_check_at = Number.isNaN(Date.parse(error.nextManualCheckAt)) ? new Date(Date.now()+seconds*1000).toISOString() : error.nextManualCheckAt;
      }
      monitorNotice(error.message,true);
    }
  } finally { if (monitorState.commands[id] === request) { delete monitorState.commands[id]; if (monitorState.selected === id) renderMonitorDetail(); } }
}
function monitorStatus(monitor) {
  if (monitor.removed_at) return "已移除，历史保留"; if (!monitor.enabled) return "监测已暂停"; if (monitor.checking && monitor.current_check_error_code) return "检查仍待核对"; if (monitor.checking) return "正在检查披露";
  return monitorStatusNames[monitor.status] || "等待后台更新";
}
function renderMonitorList() {
  $("monitor-capacity").textContent = monitorState.capacity+" / 10 家";
  $("monitor-submit").disabled = Boolean(monitorState.createRequest) || monitorState.capacity >= 10; $("monitor-sample").disabled = Boolean(monitorState.createRequest) || monitorState.capacity >= 10;
  $("monitor-history").setAttribute("aria-pressed",String(monitorState.includeRemoved)); $("monitor-history").textContent = monitorState.includeRemoved ? "隐藏已移除记录" : "显示已移除记录";
  const signature = JSON.stringify([monitorState.selected,monitorState.rows]); if (signature === monitorState.listSignature) return; monitorState.listSignature = signature;
  const list = $("monitor-list"); list.replaceChildren(); if (!monitorState.rows.length) list.append(node("p","暂无关注记录。可直接输入公司代码，或从报告开启监测。","list-note"));
  for (const monitor of monitorState.rows) {
    const button = node("button",null,"task-button"+(monitor.id === monitorState.selected ? " selected" : "")); button.type = "button"; button.setAttribute("aria-pressed",String(monitor.id === monitorState.selected));
    const top = node("div",null,"task-top"); top.append(node("span",monitor.company_name || monitor.code,"task-code"),badge(monitor.enabled ? "running" : "paused",monitorStatus(monitor)));
    button.append(top,node("div",monitor.code+" · "+(monitor.source_mode === "sample" ? "虚构样例" : "真实公司监测"),"task-sub"),node("div","最近检查："+stamp(monitor.last_checked_at),"task-sub")); button.addEventListener("click",() => selectMonitor(monitor.id)); list.append(button);
  }
}
function monitorVersionLabel(version) { return version ? (version.period_end || "报告期未确认")+" · "+(Number(version.period_seq)>0 ? "数据版本 "+version.period_seq : "数据版本待确认") : "尚未发现"; }
function monitorHistoricalVersion(version, baseline) { return Boolean(version.report_ref && baseline && (version.period_end < baseline.period_end || version.period_end === baseline.period_end && Number(version.period_seq) < Number(baseline.period_seq))); }
function monitorRunLink(runID, label) { const button = node("button",label,"text-button"); button.type = "button"; button.addEventListener("click",() => selectRun(runID)); return button; }
function renderMonitorDetail() {
  const detail = monitorState.detail, monitor = detail && detail.monitor, container = $("monitor-detail");
  if (!monitor || monitor.id !== monitorState.selected) { container.hidden = true; $("monitor-empty").hidden = false; return; }
  const remaining = Math.max(0,Math.ceil((Date.parse(monitor.next_manual_check_at)-Date.now())/1000)) || 0;
  const signature = JSON.stringify([detail,monitorState.events,Boolean(monitorState.commands[monitor.id]),monitorState.notice,monitorState.failure,remaining]); if (signature === monitorState.detailSignature) return; monitorState.detailSignature = signature;
  container.replaceChildren(); container.hidden = false; $("monitor-empty").hidden = true;
  const heading = node("div",null,"detail-heading"); heading.append(node("h2",monitor.company_name || monitor.code),badge(monitor.enabled ? "running" : "paused",monitorStatus(monitor))); container.append(heading,node("p",monitor.code+" · "+(monitor.source_mode === "sample" ? "虚构样例监测，不计真实披露验收" : "沪深 A 股公司监测"),"muted"));
  const actions = node("div",null,"control-actions"), pending = Boolean(monitorState.commands[monitor.id]);
  function action(label,key,disabled,enabled) { const button = node("button",label,"text-button monitor-"+key); button.type = "button"; button.disabled = pending || disabled; button.addEventListener("click",() => mutateMonitor(monitor.id,key,enabled)); actions.append(button); }
  if (!useHistoryPrimary && !monitor.removed_at) { action(monitor.checking ? "检查已在进行" : remaining ? remaining+" 秒后可检查" : "立即检查","check",!monitor.enabled || monitor.checking || remaining > 0); action(monitor.enabled ? "暂停监测" : "恢复监测","enabled",false,!monitor.enabled); action("移除监测","remove",false); }
  container.append(actions); if (monitorState.notice) container.append(note(monitorState.notice,monitorState.failure));
  if (monitor.checking && monitor.current_check_error_code || monitor.status === "checking_recovery") container.append(note("检查仍待核对：旧执行或回执尚未确认，不会启动重复检查。此时不能判断为无更新，也不表示检查已经失败结束。"));
  if (monitor.source_mode === "sample") container.append(note("虚构样例的版本由独立受控数据提供，不表示当日有真实公司公告。"));
  if (!monitor.enabled) container.append(note(monitor.removed_at ? "已经移除；历史事件与报告仍可查看，不会删除已创建的研究任务。" : "监测已暂停；已经创建的研究任务不会自动取消。"));
  container.append(node("p","最近检查："+stamp(monitor.last_checked_at)+"　最近成功检查："+stamp(monitor.last_successful_check_at),"muted"));
  if (monitor.last_error_code) container.append(note("最近检查失败（"+stamp(monitor.last_error_at)+"）："+(errorNames[monitor.last_error_code] || "未完成数据核对，请稍后检查。")+" 不能据此判断财报无更新。",true));
  const waters = section("发现进度与完整基准"); waters.append(node("p","最新发现版本："+monitorVersionLabel(monitor.latest_discovered_version)),node("p","最近完整分析版本："+(monitor.latest_successful_version ? monitorVersionLabel(monitor.latest_successful_version) : "尚未建立，等待完整报告")),node("p","发现新版本不代表分析已经完成。部分分析不推进完整基准；迟到旧版本保留为历史报告，不倒退当前基准。","muted"));
  if (monitor.baseline_run_id) waters.append(monitorRunLink(monitor.baseline_run_id,"查看完整基准报告 →")); if (monitor.latest_run) waters.append(monitorRunLink(monitor.latest_run.id,"查看最近关联研究："+(statusNames[monitor.latest_run.status] || "查看状态")+" →")); container.append(waters);
  const versions = section("最近版本与关联报告"), listing = table(["报告期 / 版本","数据状态","分析状态","关联研究"]);
  for (const version of detail.versions || []) {
    const tr = node("tr"), run = node("td"); if (version.run_id) run.append(monitorRunLink(version.run_id,version.report_ref ? "查看报告 →" : "查看任务 →")); else run.textContent = "尚未创建研究";
    const status = version.report_quality === "partial" ? "部分分析完成，不推进完整基准" : monitorHistoricalVersion(version,monitor.latest_successful_version) || ["historical","late","published_late"].includes(version.analysis_status) ? "历史报告，不更新当前基准" : statusNames[version.analysis_status] || monitorStatusNames[version.analysis_status] || (version.report_quality === "complete" ? "完整报告" : "等待分析结果");
    const comparison = node("td",status); if (version.comparison_baseline_report_id) comparison.append(node("small","生成时比较基准："+version.comparison_baseline_report_id));
    tr.append(node("td",monitorVersionLabel(version)),node("td",version.data_status === "ready" ? "数据已就绪" : monitorStatusNames[version.data_status] || "等待数据核对"),comparison,run); listing.body.append(tr);
  }
  versions.append(listing.wrap); if (!(detail.versions || []).length) versions.append(node("p","尚无已发现版本；后台检查失败时不会用旧数据冒充新报告。","muted")); container.append(versions);
  const history = section("监测事件"), feed = node("ol",null,"timeline");
  for (const event of [...monitorState.events].reverse()) {
    const payload = event.payload || {}, li = node("li",monitorEventNames[event.kind] || "监测状态记录"); li.append(node("time",stamp(event.created_at)));
    if (payload.rule_id && payload.change) li.append(node("p",(ruleNames[payload.rule_id] || "关注规则")+"："+(monitorChangeNames[payload.change] || "比较结果已记录")));
    if (payload.comparison_baseline_report_id) li.append(node("small","实际比较基准："+payload.comparison_baseline_report_id,"muted")); if (payload.run_id) li.append(monitorRunLink(payload.run_id,"查看关联研究 →")); feed.append(li);
  }
  history.append(feed); if (!monitorState.events.length) history.append(node("p","尚无监测事件。重复版本不重复生成发现或变化事件。","muted")); container.append(history);
}

$("research-tab").addEventListener("click",() => showWorkspaceView("research"));
$("monitors-tab").addEventListener("click",() => showWorkspaceView("monitors"));
$("monitor-form").addEventListener("submit",event => { event.preventDefault(); createMonitor($("monitor-code").value,"online"); });
$("monitor-sample").addEventListener("click",() => createMonitor("000000","sample"));
$("monitor-refresh").addEventListener("click",() => beginMonitorPolling());
$("monitor-history").addEventListener("click",() => { monitorState.includeRemoved = !monitorState.includeRemoved; renderMonitorList(); beginMonitorPolling(); });

async function restoreSession() {
  const authVersion = state.authVersion;
  try {
    const session = await api("/v1/me");
    if (authVersion === state.authVersion) activateSession(session.user_id, cookieCSRF());
  } catch (error) {
    if (authVersion === state.authVersion) resetSession(error.message);
  }
}
window.addEventListener("pagehide",() => { stopPolling(); stopMonitorPolling(true); });
restoreSession();

Object.assign(errorNames, {RESEARCH_MODEL_CONTEXT_MISMATCH:"审查回复与派发时的父稿或身份不一致，已停止，请检查执行记录。"});
