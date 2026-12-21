"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {createHash} = require("node:crypto");
const {chromium} = require(process.env.FINRUN_PLAYWRIGHT_MODULE || "playwright");

const root = path.resolve(__dirname, "..");
const web = path.join(root, "internal/runtimeapp/web");
const origin = "http://127.0.0.1:8179";
const output = path.join(root, "artifacts/validation", "cashflow-investigation-browser-" +
  new Date().toISOString().replace(/[-:.]/g, ""));
const parentId = "h_" + "a".repeat(32);
const childId = "h_" + "b".repeat(32);
const period = "2026-06-30";
const excerpt = "管理层披露，向供应商支付存货款项的时间提前，使本期经营活动现金流下降。";
const evidenceRef = "c".repeat(64) + ":/page[22]/block[1]";

function canonical(value) {
  if (Array.isArray(value)) return "[" + value.map(canonical).join(",") + "]";
  if (value && typeof value === "object") {
    return "{" + Object.keys(value).sort().map(key => JSON.stringify(key) + ":" + canonical(value[key])).join(",") + "}";
  }
  return JSON.stringify(value);
}

function digest(value) {
  return createHash("sha256").update(canonical(value)).digest("hex");
}

function query(id, data = {}) {
  return {run: {id, code: "09999", status: "succeeded", source_mode: "sample", model_budget_used: 3,
    active_elapsed_us: 3000000, created_at: "2026-11-15T08:00:00Z", allowed_actions: []}, market: "HK", data};
}

function parentQuery(triggered) {
  const claim = {claim_id: "controlled_claim", text: "同期合并净利润为正，经营活动净现金流为负。",
    source_statement_ids: [], evidence_anchors: [], block_ids: []};
  const analyst = {statements: [], question_results: []};
  const report = {schema_version: "history-report.2.8", status: "validated_candidate", formal_report: false,
    company: {name: "合成港股公司"}, observed_at: "2026-11-15T08:00:00Z", input_hash: "d".repeat(64),
    quality: "complete", source_quality: "complete", analysis_quality: "complete",
    rules: [{rule_id: "R-03", state: triggered ? "triggered" : "not_triggered"}],
    research: {analyst, reviewer: {status: "pass", decisions: []}}};
  const reading = {schema_version: "research-reading.5.0", latest_period_end: period,
    source_report_hash: digest(report), findings_hash: digest(analyst), snapshot_hash: report.input_hash,
    coverage_map: {}, blocks: [], charts: [], reader: {title: "合成财报样例", period, observed_at: report.observed_at,
      headline: "原文核查交互演示", summary: [claim], claims: [claim], evidence: [], block_locations: {},
      sections: [{title: "现金流与利润质量", topic: "cashflow_quality", claims: [claim], chart_ids: []}],
      notes: "此页面只用于浏览器验证。", historical: [], questions: [], verification: []}};
  reading.content_hash = digest(reading);
  return query(parentId, {report: {...report, status: "published", formal_report: true, reading}});
}

function childQuery() {
  return query(childId, {report: {schema_version: "investigation-report.2", model_mode: "mock",
    identity: {company: "合成港股公司", market: "HK", code: "09999"}, reading: {schema_version: "investigation-reading.2.0"},
    report_anchor: {parent_run_id: parentId, report_period: period}, questions: [{question_id: "cashflow_r03",
      text: "公司如何解释经营活动净现金流的变化及其与同期合并净利润的背离？", status: "partially_answered",
      coverage: {cashflow_change: true, profit_divergence: false},
      coverage_reasons: {cashflow_change: "supported", profit_divergence: "claim_rejected"}}],
    cashflow_facts: {net_profit: {value_decimal: "1000000", currency: "HKD", unit: "元"},
      operating_cash_flow: {value_decimal: "-500000", currency: "HKD", unit: "元"}},
    claims: [{claim_type: "company_explanation", statement: "公司披露供应商款项支付提前使本期经营现金流下降。",
      evidence_refs: [evidenceRef], limitations: ["没有读到同期净利润与经营现金流的完整对账。"]}],
    source_scope: [{document_title: "合成港股中期报告", report_period: period, page_start: 21, page_end: 147,
      prepared_pages: [21,22,23,147],
      read_pages: [21,22], read_block_count: 3, cited_pages: [22],
      sections: [{label: "管理层讨论与分析"}], excluded_low_confidence_blocks: 1}],
    evidence_index: {[evidenceRef]: {label: "第 22 页 · 管理层讨论与分析", report_period: period,
      document_title: "合成港股中期报告", page_number: 22, locator: "/page[22]/block[1]",
      source_text: excerpt, extraction_method: "native", quality_status: "native",
      official_url: "https://example.invalid/controlled-report.pdf"}}, model_calls: 3,
    evidence_manifest_hash: "e".repeat(64), status: "succeeded"}});
}

const assets = new Map(fs.readdirSync(web).filter(name => /\.(html|css|js)$/.test(name))
  .map(name => ["/" + name, path.join(web, name)]));
assets.set("/", assets.get("/index.html"));
for (const name of fs.readdirSync(path.join(web, "fonts")).filter(name => name.endsWith(".woff2"))) {
  assets.set("/fonts/" + name, path.join(web, "fonts", name));
}

async function capture(page, record, name) {
  const file = path.join(output, name + ".png");
  await page.screenshot({path: file, fullPage: true, animations: "disabled"});
  record.screenshots.push({file: path.relative(root, file), sha256: createHash("sha256").update(fs.readFileSync(file)).digest("hex")});
}

async function checkCase(browser, record, name, viewport, readiness) {
  const context = await browser.newContext({viewport});
  const traffic = {readiness: 0, submitted: [], preparation: [], unexpected: [], paths: []};
  const parent = parentQuery(readiness !== "not_triggered");
  const child = childQuery();
  await context.addCookies([{name: "finrun_csrf", value: "controlled", url: origin}]);
  await context.route("**/*", async route => {
    const request = route.request();
    const url = new URL(request.url());
    const endpoint = url.pathname;
    traffic.paths.push(endpoint);
    if (url.origin !== origin) {
      traffic.unexpected.push(url.href);
      return route.abort();
    }
    if (endpoint === "/v1/me") return route.fulfill({json: {user_id: "controlled"}});
    if (endpoint === "/v1/storage") return route.fulfill({json: {quota_used_ratio: 0}});
    if (endpoint === "/v1/runs") return route.fulfill({json: {runs: [parent]}});
    if (endpoint === "/v1/runs/" + parentId) return route.fulfill({json: parent});
    if (endpoint === "/v1/runs/" + childId) return route.fulfill({json: child});
    if (endpoint === "/v1/runs/" + parentId + "/investigations/prepare") {
      traffic.preparation.push({body: request.postDataJSON(), csrf: request.headers()["x-csrf-token"]});
      return route.fulfill({status: 202, json: {status: "preparing"}});
    }
    if (endpoint === "/v1/runs/" + parentId + "/investigations") {
      if (request.method() === "POST") {
        traffic.submitted.push({body: request.postDataJSON(), csrf: request.headers()["x-csrf-token"]});
        return route.fulfill({status: 202, json: {run_id: childId, created: true}});
      }
      traffic.readiness++;
      if(readiness==="existing"){
        return route.fulfill({json:{status:"ready",existing:{run_id:childId,status:"succeeded"}}});
      }
      if(readiness==="prepare"){
        const status=traffic.preparation.length?(traffic.readiness>2?"ready":"preparing"):"unavailable";
        return route.fulfill({json:{status,reason:status==="unavailable"?"evidence_unavailable":"",can_prepare:status==="unavailable",
          question_id:"cashflow_r03",report_period:period}});
      }
      return route.fulfill({json: {status: readiness === "ready" ? "ready" : "unavailable",
        reason: readiness === "ready" ? "" : readiness, question_id: "cashflow_r03", report_period: period}});
    }
    if (endpoint === "/workspace-config.js") {
      const body = fs.readFileSync(assets.get(endpoint), "utf8").replace(
        "const FINRUN_HISTORY_PRIMARY = false;", "const FINRUN_HISTORY_PRIMARY = true;");
      return route.fulfill({contentType: "text/javascript", body});
    }
    if (assets.has(endpoint)) return route.fulfill({path: assets.get(endpoint)});
    if (endpoint === "/favicon.ico") return route.fulfill({status: 204});
    traffic.unexpected.push(endpoint);
    return route.abort();
  });

  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  page.on("pageerror", error => record.page_errors.push(error.message));
  try {
    await page.goto(origin + "/#/research/" + parentId);
    await page.getByRole("heading", {name: "现金流与利润质量"}).waitFor();
    const start = page.getByRole("button", {name: "核查公司披露"});
    if (readiness === "ready") {
      await start.waitFor();
      await capture(page, record, name + "-parent");
      await start.click();
      await page.waitForURL("**/#/research/" + childId);
      await page.getByText("部分回答", {exact: true}).waitFor();
      await page.getByText("与同期净利润的背离 · 现有解释未通过审查或发布校验。", {exact: true}).waitFor();
      await page.getByRole("heading", {name: "公告取证范围"}).waitFor();
      await page.getByText("可检索原文 · PDF 第 21–23、147 页", {exact: true}).waitFor();
      await page.getByText("实际读取 · PDF 第 21、22 页", {exact: true}).waitFor();
      await page.getByText("正式引用 · PDF 第 22 页", {exact: true}).waitFor();
      await page.getByText("排除了 1 个低置信度 OCR 段落。", {exact: true}).waitFor();
      await page.getByText("导出报告", {exact:true}).click();
      assert.equal(await page.getByRole("link", {name: "下载阅读包"}).getAttribute("href"),
        "/v1/history/runs/" + childId + "/report?format=bundle");
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
      await capture(page, record, name + "-report");

      const show = page.getByRole("button", {name: "查看原文证据"});
      await show.click();
      const drawer = page.locator("#evidence-drawer");
      await drawer.getByText(excerpt, {exact: true}).waitFor();
      await drawer.getByRole("heading", {name: "第 22 页 · 管理层讨论与分析"}).waitFor();
      await drawer.getByText("合成港股中期报告", {exact: true}).waitFor();
      assert.equal(await drawer.getByRole("link", {name: "打开官方公告"}).getAttribute("href"),
        "https://example.invalid/controlled-report.pdf#page=22");
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
      await capture(page, record, name + "-evidence");
      if (viewport.width > 600) await page.keyboard.press("Escape");
      else await drawer.getByRole("button", {name: "关闭证据抽屉"}).click();
      await drawer.waitFor({state: "hidden"});
      assert.equal(await show.evaluate(button => button === document.activeElement), true);

      await page.getByRole("button", {name: "返回主报告"}).click();
      await page.waitForURL("**/#/research/" + parentId);
      await start.waitFor();
      assert.ok(traffic.readiness >= 2);
      assert.equal(traffic.submitted.length, 1);
      const {body, csrf} = traffic.submitted[0];
      assert.equal(csrf, "controlled");
      assert.deepEqual(Object.keys(body).sort(), ["question_id", "request_key"]);
      assert.equal(body.question_id, "cashflow_r03");
      assert.match(body.request_key, /^[a-f0-9-]{36}$/);
    } else if (readiness === "existing") {
      await page.getByRole("button", {name: "查看已有核查"}).click();
      await page.waitForURL("**/#/research/" + childId);
      assert.equal(traffic.submitted.length, 0);
    } else if (readiness === "prepare") {
      await page.getByRole("button", {name: "准备官方公告"}).click();
      await page.getByText("正在准备官方公告原文。", {exact:true}).waitFor();
      await start.waitFor();
      assert.deepEqual(traffic.preparation, [{body:{},csrf:"controlled"}]);
      assert.equal(traffic.submitted.length, 0);
    } else {
      if (readiness === "evidence_unavailable") {
        await page.getByText("此报告期的公告原文尚未准备。", {exact: true}).waitFor();
        assert.ok(traffic.readiness >= 1);
      } else assert.equal(traffic.readiness, 0);
      assert.equal(await start.count(), 0);
      assert.equal(traffic.submitted.length, 0);
    }
    assert.deepEqual(traffic.unexpected, []);
    record.cases.push({name, viewport, readiness, submits: traffic.submitted.length});
  } catch (error) {
    record.failed_case = {name, paths: traffic.paths, unexpected: traffic.unexpected,
      displayed: (await page.locator("body").innerText().catch(() => "")).slice(0, 1200)};
    throw error;
  } finally {
    await context.close();
  }
}

async function main() {
  fs.mkdirSync(output, {recursive: true});
  const record = {result: "fail", synthetic: true, real_model_calls: 0, cases: [], page_errors: [], screenshots: []};
  let browser;
  try {
    browser = await chromium.launch({headless: true, executablePath: process.env.FINRUN_CHROMIUM_EXECUTABLE});
    record.chromium = browser.version();
    await checkCase(browser, record, "desktop", {width: 1280, height: 920}, "ready");
    await checkCase(browser, record, "mobile", {width: 390, height: 844}, "ready");
    await checkCase(browser, record, "missing-evidence", {width: 390, height: 844}, "evidence_unavailable");
    await checkCase(browser, record, "prepare-from-parent", {width: 390, height: 844}, "prepare");
    await checkCase(browser, record, "open-existing", {width: 1280, height: 920}, "existing");
    await checkCase(browser, record, "ineligible", {width: 1280, height: 920}, "not_triggered");
    assert.deepEqual(record.page_errors, []);
    record.result = "pass";
    return 0;
  } catch (error) {
    record.error = String(error.stack || error);
    return 1;
  } finally {
    if (browser) await browser.close();
    const manifest = path.join(output, "manifest.json");
    fs.writeFileSync(manifest, JSON.stringify(record, null, 2) + "\n", {flag: "wx"});
    console.log(JSON.stringify({result: record.result, manifest: path.relative(root, manifest), error: record.error}));
  }
}

main().then(code => {process.exitCode = code;});
