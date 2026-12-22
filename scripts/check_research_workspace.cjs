"use strict";
// Offline UI regression. Serve only embedded assets and a fixed reading5 report.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {chromium} = require(process.env.FINRUN_PLAYWRIGHT_MODULE || "playwright");
const root = path.resolve(__dirname, "..");
const web = path.join(root, "internal/runtimeapp/web");
const origin = "http://127.0.0.1:8179";
const output = path.join(root, "artifacts/validation", "research-workspace-" + Date.now());
const input = JSON.parse(fs.readFileSync(process.argv[2] || path.join(root,"contracts/fixtures/research-reader5-controlled.json")));
const brief = process.argv[3] ? JSON.parse(fs.readFileSync(process.argv[3])) : undefined;
const report = input.data?.report || input;
const {market,code,name} = report.company;
const period = report.reading.latest_period_end;
const run = {id:"h_"+"a".repeat(32),code,status:"succeeded",source_mode:report.source_mode,
  created_at:input.run?.created_at || report.observed_at, model_budget_used:input.run?.model_budget_used ?? 0,
  active_elapsed_us:input.run?.active_elapsed_us ?? 0};
const summary = {company_name:name,period_end:period,model_mode:report.metadata.model_mode};

async function check(browser,width){
  const page = await browser.newPage({viewport:{width,height:825}});
  page.setDefaultTimeout(6500);
  const errors=[];
  let list=0,detail=0,failList=false,failDetail=false,tamper=false;
  page.on("pageerror",e=>errors.push(e.message));
  await page.route("**/*",route=>{
    const req=route.request(),u=new URL(req.url()),s=u.pathname;
    if(u.origin!==origin || req.method()!=="GET"){errors.push("unexpected request");return route.abort();}
    if(s==="/v1/me")return route.fulfill({json:{user_id:"controlled"}});
    if(s==="/v1/storage")return route.fulfill({json:{quota_used_ratio:0}});
    if(s==="/v1/runs"){
      list++;
      if(failList)return route.fulfill({status:503,json:{error:"unavailable"}});
      return route.fulfill({json:{runs:[{market,run,summary}]}});
    }
    if(s==="/v1/runs/"+run.id+"/investigations")
      return route.fulfill({json:{status:"unavailable",reason:"evidence_unavailable",can_prepare:false}});
    if(s==="/v1/runs/"+run.id){
      detail++;
      if(failDetail)return route.fulfill({status:503,json:{error:"unavailable"}});
      const body=structuredClone(report);
      if(tamper&&!brief)body.reading.reader.headline="unverified";
      return route.fulfill({json:{market,run,data:{report:body,trace:input.data?.trace,brief:tamper&&brief?{...brief,Title:"unverified"}:brief}}});
    }
    if(s==="/workspace-config.js")return route.fulfill({contentType:"text/javascript",
      body:fs.readFileSync(web+s,"utf8").replace("PRIMARY = false","PRIMARY = true")});
    if(s==="/" || /^\/(fonts\/)?[\w.-]+\.(html|woff2|js|css)$/.test(s))
      return route.fulfill({path:web+(s==="/"?"/index.html":s)});
    if(s==="/favicon.ico")return route.fulfill({status:204});
    errors.push(s);
    return route.abort();
  });
  const shot=suffix=>page.screenshot({path:path.join(output,width+"-"+suffix+".png")});
  const metrics=page.locator(".reader5-metrics");
  const card=page.locator(".research-record").first();
  const drawer=page.locator("#evidence-drawer");
  const reportURL=origin+"/#/research/"+run.id;
  const button=name=>page.getByRole("button",{name,exact:true});
  await page.goto(origin+"/#/research");
  assert.ok((await card.innerText()).includes(name));
  assert.ok((await card.innerText()).includes(period));
  assert.ok((await card.innerText()).includes(summary.model_mode==="mock"?"模拟模型":"真实模型"));
  assert.equal(detail,0);
  await shot("list");
  const previous=list;
  failList=true;
  await card.click();
  if(brief){
    const view=page.locator(".financial-brief");
    await view.waitFor();
    assert.equal(await view.locator("h2").innerText(),brief.Title);
    assert.equal(await view.locator("td:first-child").count(),brief.Rows.length);
    assert.equal(await page.locator('.export-options a[href*="format=brief"]').count(),2);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await shot("brief");
    await view.locator(".brief-proof").first().click();
    await drawer.waitFor();
    assert.equal(await drawer.locator(".evidence-card").count(),(brief.Findings?.[0]??brief.Research?.Checks?.[0]??brief.Comparison?.Rows?.[0]??brief.Rows[0]).Anchors.length);
    await page.keyboard.press("Escape");
    if(brief.Research){
      const deep=view.locator(".deep-checks");
      assert.ok((await deep.innerText()).includes(brief.Research.Coverage));
      const proof=deep.locator(".brief-proof");
      assert.equal(await proof.count(),brief.Research.Checks.length);
      for(const [i,check] of brief.Research.Checks.entries()){
        assert.ok((await deep.innerText()).includes(check.Text));
        if(check.Hypothesis)assert.ok((await deep.innerText()).includes(check.Hypothesis));
        await proof.nth(i).click();
        await drawer.waitFor();
        assert.equal(await drawer.locator(".evidence-card").count(),check.Anchors.length);
        await page.keyboard.press("Escape");
      }
      await deep.scrollIntoViewIfNeeded();
      await shot("checks");
      if(input.data?.trace){
        await button("报告详情").click();
        const usage=page.locator(".research-usage");
        await usage.waitFor();
        const t=input.data.trace;
        assert.ok((await usage.innerText()).includes(t.model_sends_reserved+" / "+t.max_model_sends));
        assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
        await shot("usage");
        await button("返回阅读报告").click();
        await view.waitFor();
      }
    }
    if(brief.Comparison){
      const table=view.locator(".compare-table");
      assert.equal(await table.locator("tbody tr").count(),brief.Comparison.Rows.length);
      await table.locator(".brief-proof").first().click();
      await drawer.waitFor();
      assert.equal(await drawer.locator(".evidence-card").count(),brief.Comparison.Rows[0].Anchors.length);
      assert.ok((await drawer.innerText()).includes("SHA-256"));
      await page.keyboard.press("Escape");
    }
    if(brief.Notices?.some(n=>n.startsWith("R-01"))){
      await view.getByText("核对期间").first().click();
      await drawer.getByText(/原始比例/).waitFor();
      await page.keyboard.press("Escape");
    }
    await page.getByText("原报告、趋势图与完整证据").click();
    await metrics.waitFor();
    tamper=true;
    await page.reload();
    await page.getByText("阅读内容与获准报告不一致，未展示。",{exact:true}).waitFor();
    const html=path.join(path.dirname(process.argv[3]),"index.html");
    if(fs.existsSync(html)){
      await page.setContent(fs.readFileSync(html,"utf8"));
      assert.equal(await page.locator("h1").innerText(),brief.Title);
      for(const f of [...(brief.Findings||[]),...(brief.Research?.Checks||[])])assert.ok((await page.locator("main").innerText()).includes(f.Text));
      await page.locator("summary").filter({hasText:"复核依据"}).click();
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      assert.equal(await page.locator("table.comparison tbody tr").count(),brief.Comparison?.Rows.length ?? 0);
      const metricsTable=page.locator("table:not(.comparison)");
      assert.equal(await metricsTable.locator("tbody tr").count(),brief.Rows.length);
      await metricsTable.scrollIntoViewIfNeeded();
      await shot("offline");
    }
    assert.deepEqual(errors,[]);
    await page.close();
    return;
  }
  await metrics.waitFor();
  assert.equal(page.url(),reportURL);
  assert.equal(detail,1);
  assert.equal(list,previous);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  const missing=report.reading.reader.evidence.filter(e=>e.raw_value===null);
  for(const e of missing)assert.ok((await page.locator(".reader-quality").innerText()).includes(e.label));
  await shot("report");
  assert.equal(await page.evaluate(()=>{
    const missing=reader5MetricTable([{label:"missing",period_end:"2026-01-01",basis:"test",evidence_anchors:[]}],new Map());
    return !missing.querySelector("button,a") && missing.textContent.includes("暂无依据");
  }),true);
  const metric=metrics.getByRole("button").first();
  assert.equal(await metric.evaluate(b=>b.parentNode.tagName),"TD");
  assert.equal(await metrics.locator(".history-scroll").evaluate(el=>el.scrollWidth<=el.clientWidth),true);
  await metrics.scrollIntoViewIfNeeded();
  await shot("metrics");
  await metric.scrollIntoViewIfNeeded();
  await metric.focus();
  const y=await page.evaluate(()=>scrollY);
  await page.keyboard.press("Enter");
  await drawer.waitFor();
  const anchors=report.reading.reader.metric_table[0].evidence_anchors;
  assert.equal(await drawer.locator(".evidence-card").count(),anchors.length);
  for(const id of anchors){
    const e=report.reading.reader.evidence.find(row=>row.anchor===id);
    assert.ok((await drawer.innerText()).includes(e.value));
  }
  await shot("evidence");
  await page.keyboard.press("Escape");
  assert.equal(await metric.evaluate(b=>b===document.activeElement),true);
  assert.equal(await page.evaluate(()=>scrollY),y);
  assert.equal(page.url(),reportURL);
  await page.locator(".reader-v3 p a").first().click();
  await drawer.waitFor();
  await button("关闭证据抽屉").click();
  const menu=page.locator(".research-export summary");
  await menu.click();
  assert.deepEqual(await page.locator(".export-options a").evaluateAll(links=>links.map(a=>new URL(a.href).searchParams.get("format"))),["json","markdown","bundle"]);
  await menu.press("Escape");
  await button("报告详情").click();
  await button("查看检查点").waitFor();
  await button("返回阅读报告").click();
  await metrics.waitFor();
  failList=false;
  await page.goBack();
  await card.waitFor();
  failList=true;
  failDetail=true;
  await page.goForward();
  await button("重新读取").waitFor();
  failDetail=false;
  await button("重新读取").click();
  await metrics.waitFor();
  assert.equal(list,previous+1);
  tamper=true;
  await page.reload();
  await page.getByText("阅读内容与获准报告不一致，未展示。",{exact:true}).waitFor();
  assert.equal(await page.locator(".reader-quality").count(),0);
  assert.deepEqual(errors,[]);
  await page.close();
}
(async()=>{
  fs.mkdirSync(output,{recursive:true});
  const browser=await chromium.launch({headless:true,executablePath:process.env.FINRUN_CHROMIUM_EXECUTABLE});
  try{
    for(const width of [1240,390])await check(browser,width);
    console.log(JSON.stringify({result:"pass",widths:[1240,390],output}));
  }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
