"use strict";
const historyMonitors = { selected: "", timer: null, generation: 0, signature: "", requestKeys: {}, events: [], after: 0 };
function resetHistoryMonitors() {
    clearTimeout(historyMonitors.timer);
    historyMonitors.generation++;
    historyMonitors.requestKeys = {};
    historyMonitors.selected = "";
    historyMonitors.signature = "";
    historyMonitors.events = [];
    historyMonitors.after = 0;
    $("history-monitor-list").replaceChildren();
    $("history-monitor-detail").replaceChildren(node("p", "选择监测记录查看逐规则基准和版本变化。"));
    message("history-monitor-message", "");
}
async function subscribeHistory(queryID, panel) {
    const auth = state.authVersion;
    try {
        const key = historyMonitors.requestKeys[queryID] || (historyMonitors.requestKeys[queryID] = crypto.randomUUID());
        const out = await primaryAPI("/v1/history/monitors", { method: "POST", body: { request_key: key, query_id: queryID } });
        if (auth !== state.authVersion)
            return;
        delete historyMonitors.requestKeys[queryID];
        if (panel && (!panel.isConnected || panel.closest("[hidden]")))
            return;
        if (FINRUN_HISTORY_PRIMARY) {
            openFollow(out.monitor.id);
            return;
        }
        selectMonitor(out.monitor.id);
        await historyMonitorsPoll();
        $("history-monitor-section").scrollIntoView({ block: "start", behavior: "smooth" });
    }
    catch (err) {
        if (auth === state.authVersion) {
            if (panel)
                panel.append(node("p", err.message, "form-message error"));
            else
                message("history-monitor-message", err.message, true);
        }
    }
}
async function mutateHistoryMonitor(m, action) {
    const auth = state.authVersion;
    try {
        const method = action === "remove" ? "DELETE" : action === "check" ? "POST" : "PATCH", path = "/v1/history/monitors/" + m.id + (action === "check" ? "/check" : ""), body = action === "remove" ? undefined : action === "check" ? {} : { enabled: action === "resume" };
        await primaryAPI(path, { method, body });
        if (auth !== state.authVersion)
            return;
        message("history-monitor-message", action === "check" ? "已受理检查；结果以后台完成状态为准。" : "监测状态已更新。");
        historyMonitors.signature = "";
        historyMonitorsPoll();
    }
    catch (err) {
        if (auth === state.authVersion)
            message("history-monitor-message", err.message, true);
    }
}
async function historyMonitorsPoll() {
    clearTimeout(historyMonitors.timer);
    if (!state.user || !historyPageActive("monitors"))
        return;
    const gen = ++historyMonitors.generation, auth = state.authVersion;
    try {
        const out = await primaryAPI("/v1/history/monitors" + ($("history-monitor-removed").checked ? "?include_removed=true" : ""));
        if (gen !== historyMonitors.generation || auth !== state.authVersion)
            return;
        $("history-monitor-capacity").textContent = out.capacity_used + " / " + out.capacity_limit;
        const list = $("history-monitor-list");
        list.replaceChildren();
        for (const j of out.migrations || []) {
            if (!j.monitor_id || ["failed", "awaiting_model_approval"].includes(j.status))
                list.append(node("p", "旧订阅迁移：" + j.legacy_monitor_id + " · " + j.status + (j.error_code ? " · " + j.error_code : ""), "status-note"));
        }
        if (out.capacity_used > out.capacity_limit)
            list.append(node("p", "迁移的关注数量已超上限，降至 10 家以下才能添加。", "status-note"));
        for (const m of out.monitors) {
            const b = node("button", null, "task-card");
            b.type = "button";
            b.append(node("strong", [m.company_name, m.market, m.code].filter(Boolean).join(" · ")), node("small", m.removed_at ? "已移除" : !m.enabled ? "已暂停" : m.pending_trigger ? "待检查" : "监测中"));
            b.addEventListener("click", () => {
                selectMonitor(m.id);
                historyMonitorsPoll();
            });
            list.append(b);
        }
        if (!out.monitors.some(m => m.id === historyMonitors.selected))
            selectMonitor(out.monitors[0]?.id || "");
        if (!historyMonitors.selected)
            $("history-monitor-detail").replaceChildren(node("p", "还没有关注公司。可从公司页或财报直接关注。", "empty-row"));
        if (historyMonitors.selected) {
            const id = historyMonitors.selected;
            const detail = await primaryAPI("/v1/history/monitors/" + id);
            if (gen !== historyMonitors.generation || auth !== state.authVersion)
                return;
            const eventOut = await primaryAPI("/v1/history/monitors/" + id + "/events?after=" + historyMonitors.after + "&limit=100");
            if (gen !== historyMonitors.generation || auth !== state.authVersion)
                return;
            detail.monitor.company_name = out.monitors.find(m => m.id === id)?.company_name;
            historyMonitors.events.push(...eventOut.events);
            historyMonitors.events = historyMonitors.events.slice(-200);
            for (const e of eventOut.events)
                historyMonitors.after = Math.max(historyMonitors.after, e.seq);
            const signature = JSON.stringify([detail, historyMonitors.after, eventOut.events.length === 100]);
            if (signature !== historyMonitors.signature) {
                historyMonitors.signature = signature;
                renderHistoryMonitor(detail, historyMonitors.events, eventOut.events.length === 100);
            }
        }
    }
    catch (err) {
        if (gen === historyMonitors.generation && auth === state.authVersion)
            message("history-monitor-message", err.message, true);
    }
    finally {
        if (gen === historyMonitors.generation && state.user && historyPageActive("monitors"))
            historyMonitors.timer = setTimeout(historyMonitorsPoll, 2000);
    }
}
function renderHistoryMonitor(detail, events, loading) {
    const m = detail.monitor, root = $("history-monitor-detail");
    const expanded = Array.from(root.querySelectorAll(":scope > details"), d => d.open);
    root.replaceChildren(node("h2", [m.company_name, m.market, m.code].filter(Boolean).join(" · ")), node("p", m.removed_at ? "已移除，历史证据保留" : m.enabled ? "后台监测已启用" : "监测已暂停（仍占名额）"));
    for (const j of detail.migrations || [])
        root.append(node("p", "迁移状态：" + j.status + " · 原订阅 " + j.legacy_monitor_id + " · 周期监测" + (m.enabled ? "启用" : "暂停") + (j.error_code ? " · " + j.error_code : ""), "status-note"));
    const controls = node("div", null, "report-actions");
    if (!m.removed_at) {
        for (const action of ["check", m.enabled ? "pause" : "resume", "remove"]) {
            const b = node("button", { check: "手动检查", pause: "暂停监测", resume: "恢复监测", remove: "移除监测" }[action], "text-button");
            b.disabled = (action === "check" && !m.enabled) || (action === "resume" && m.compatible === false);
            b.addEventListener("click", async () => {
                if (action === "remove" && !confirm("移除关注后将停止后续检查，原有报告和记录仍可查看。"))
                    return;
                b.disabled = true;
                try {
                    await mutateHistoryMonitor(m, action);
                }
                finally {
                    b.disabled = false;
                }
            });
            controls.append(b);
        }
    }
    if (m.compatible === false)
        root.append(node("p", "此监测保留旧版研究政策及历史证据。请从最新历史查询新建监测，旧基准不会迁移。", "status-note"));
    root.append(controls, node("p", "最近检查：" + stamp(m.last_checked_at) + " · 最近成功：" + stamp(m.last_success_at)));
    if (m.last_error_code)
        root.append(node("p", "最近检查未完成：" + m.last_error_code, "form-message error"));
    if (FINRUN_HISTORY_PRIMARY)
        controls.prepend(companyButton("公司页", () => openCompany(m.market, m.code, m.exchange)));
    root.insertBefore(monitorSummary(detail, events, loading), controls);
    const baselines = node("div"), versions = node("div"), audit = node("div");
    root.append(readingDetails("历史版本与报告", [versions]), readingDetails("各项规则的比较基准", [baselines]), readingDetails("检查记录与完整事件", [audit]));
    root.querySelectorAll(":scope > details").forEach((d, i) => d.open = !!expanded[i]);
    baselines.append(node("h3", "逐规则基准（B1）"), node("p", "整体 partial 时，证据完整且可比的规则可独立更新或解除；unknown、不同比较域和迟到结果保留原基准。", "muted"));
    if (!detail.rule_baselines.length)
        baselines.append(node("p", "尚无确定的规则基准。首次可计算状态会标记为首次观察。"));
    for (const b of detail.rule_baselines) {
        const card = node("div", null, "rule-card");
        const domains = b.comparison_details || [];
        const description = [...new Set(domains.map(d => [d.stage, d.basis, d.currency, d.scope].filter(Boolean).join(" · ")))].join("；");
        card.append(node("h4", ruleNames[b.rule_id] || b.rule_id), badge(b.state), node("p", b.period_end + " · " + description));
        const open = node("button", "查看基准报告", "text-button");
        open.addEventListener("click", () => {
            openHistoryResearch(b.run_id);
            $("history-research-section").scrollIntoView({ behavior: "smooth" });
        });
        card.append(open);
        baselines.append(card);
    }
    versions.append(node("h3", "发现的版本（最近 20 个）"));
    for (const v of detail.versions) {
        const row = node("div", null, "status-note");
        row.append(node("p", v.period_end + " · 修订序号 " + v.period_seq + " · " + ({ ready: "非金融，可研究", financial_display_only: "金融企业，仅展示", eligibility_unconfirmed: "行业未确认，仅展示" }[v.state] || v.state)), node("p", "研究状态：" + (statusNames[v.analysis_status] || v.analysis_status || (v.report_run_id ? "已有发布报告" : "尚未创建研究"))));
        if (v.report_run_id)
            row.append(companyButton("查看已发布报告", () => openHistoryResearch(v.report_run_id)));
        if (v.run_id && v.run_id !== v.report_run_id) {
            const open = node("button", "查看研究", "text-button");
            open.addEventListener("click", () => {
                openHistoryResearch(v.run_id);
                $("history-research-section").scrollIntoView({ behavior: "smooth" });
            });
            row.append(open);
        }
        versions.append(row);
    }
    audit.append(node("h3", "检查记录"));
    for (const c of detail.checks)
        audit.append(node("p", stamp(c.started_at) + " · " + ({ create: "首次订阅", manual: "手动", startup: "启动", scheduled: "每日定时" }[c.trigger] || c.trigger) + " · " + (statusNames[c.status] || c.status) + (c.error_code ? " · " + c.error_code : "")));
    audit.append(node("h3", "规则与发布事件"));
    const names = { rule_first_observed: "首次确定观察", rule_new: "新增关注", rule_continuing: "持续关注", rule_resolved: "关注解除", rule_clear: "未触发", rule_unknown: "无法判断，保留原基准", rule_historical: "历史结果，保留较新基准", rule_incomparable_first_observed: "比较域变化；保留其他域基准", analysis_queued: "有效数据变化，研究已排队", analysis_published: "报告与逐规则结果已事务发布", version_discovered: "发现有效变化", data_revision_no_signal: "数据细节变化（业务信号未变），未派发研究", monitor_stale: "发现的新版本连续多个检查周期未完成研究（MONITOR_STALE）", check_started: "检查已开始", check_completed: "检查已完成", check_failed: "检查未完成" };
    for (const e of events.slice().reverse())
        audit.append(node("p", stamp(e.created_at) + " · " + (e.rule_id ? ruleNames[e.rule_id] + " · " : "") + (names[e.kind] || e.kind)));
    audit.append(node("p", loading ? "正在逐页载入后续事件…" : "显示最近已载入的至多 200 条事件，完整证据由后台保留。", "muted"));
}
$("history-tab").addEventListener("click", historyMonitorsPoll);
$("history-monitor-removed").addEventListener("change", historyMonitorsPoll);
function selectMonitor(id) {
    historyMonitors.selected = id;
    historyMonitors.signature = "";
    historyMonitors.events = [];
    historyMonitors.after = 0;
    $("history-monitor-detail").replaceChildren(node("p", "正在读取关注记录…"));
}
function monitorSummary(detail, events, loading) {
    const { monitor: m, checks, versions } = detail;
    const box = node("section", null, "monitor-summary");
    const check = checks[0], v = versions.find(item => item.id === m.latest_discovered_version_id);
    const other = versions.find(item => item.id !== v?.id && item.period_end < v?.period_end);
    const completed = events.find(e => e.kind === "check_completed" && e.payload?.check_id === check?.id);
    const previous = checks.slice(1).find(c => c.status === "succeeded");
    const revision = events.some(e => e.kind === "data_revision_no_signal" && e.version_id === v?.id && e.run_id && e.run_id === completed?.run_id);
    let title = "等待首次检查";
    if (check?.status === "running")
        title = "正在检查最新数据";
    else if (check?.status === "failed" || m.last_error_code)
        title = "检查未完成，保留上次结果";
    else if (loading)
        title = "正在核对变化记录";
    else if (v) {
        if (check?.version_id && check.version_id !== v.id)
            title = "收到较早版本，保留较新基准";
        else if (revision)
            title = "来源数据修订，业务信号未变";
        else if (previous?.version_id === v.id)
            title = "本次检查未发现新财报或有效变化";
        else if (v.period_seq > 1)
            title = "历史修订 · " + v.period_end;
        else if (other)
            title = "新财期 · " + other.period_end + " → " + v.period_end;
        else
            title = "首次观察 · " + v.period_end;
    }
    box.append(node("h3", title));
    if (v) {
        box.append(node("p", "当前财期 " + v.period_end + " · 第 " + v.period_seq + " 版"));
        if (v.state !== "ready")
            box.append(node("p", "暂不可比 · 行业资格未确认或仅允许展示数据。"));
        else if (!v.report_run_id)
            box.append(node("p", "该版本尚无已发布报告，原有基准保留。"));
        if (!loading) {
            const changes = { rule_first_observed: "首次观察已触发", rule_continuing: "持续关注", rule_new: "新增关注", rule_resolved: "关注解除", rule_unknown: "暂不可比，保留基准", rule_incomparable_first_observed: "暂不可比，按新口径首次观察", rule_historical: "历史结果，保留较新基准" };
            for (const e of events.filter(e => e.version_id === v.id && changes[e.kind] && (!v.report_run_id || e.run_id === v.report_run_id))) {
                if (e.kind === "rule_first_observed" && e.payload?.state !== "triggered")
                    continue;
                const baseline = e.payload?.publication_baseline;
                const comparison = baseline?.period_end ? " · 对照 " + baseline.period_end + " 第 " + baseline.period_seq + " 版" : "";
                box.append(node("p", "该版规则 · " + (ruleNames[e.rule_id] || e.rule_id) + " · " + changes[e.kind] + comparison));
            }
        }
    }
    if (detail.published_run_id)
        box.append(companyButton("阅读已发布报告 · " + detail.published_period, () => openHistoryResearch(detail.published_run_id)));
    return box;
}
