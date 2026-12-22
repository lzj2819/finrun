"use strict";
// Offline UI regression. Serve only embedded assets and a fixed reading5 report.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {chromium} = require(process.env.FINRUN_PLAYWRIGHT_MODULE || "playwright");
const root = path.resolve(__dirname, "..");
const web = path.join(root, "internal/runtimeapp/web");
const origin = "http://127.0.0.1:8179";
const output = path.join(root, "artifacts/validation", "company-workspace-" + Date.now());
const input = JSON.parse(fs.readFileSync(process.argv[2] || path.join(root,"contracts/fixtures/research-reader5-controlled.json")));
const brief = process.argv[3] ? JSON.parse(fs.readFileSync(process.argv[3])) : undefined;
const quick = process.argv[4] ? JSON.parse(fs.readFileSync(process.argv[4])) : undefined;
const report = input.data?.report || input;
const plain=quick?{...quick}:undefined;
if(plain?.Disclosures){
  delete plain.Disclosures;
  plain.Digest="";
  const stable=v=>Array.isArray(v)?v.map(stable):v&&typeof v==="object"?Object.fromEntries(Object.keys(v).sort().map(k=>[k,stable(v[k])])):v;
  plain.Digest=require("node:crypto").createHash("sha256").update(JSON.stringify(stable(plain))).digest("hex");
}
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
  let followed=false,full=true,requested=false;
  const writes=[];
  const entry={followable:true,headline:brief?.Title,run_id:run.id,kind:"history_research",security_id:"security",exchange:report.company.exchange,
    input_hash:report.history_input_hash,observed_at:report.observed_at,source_mode:"online",summary};
  const monitor={company_name:name,market,code,id:"hm_1",security_id:"security",exchange:entry.exchange,enabled:true,compatible:true,
    latest_discovered_version_id:"v2",latest_successful_version_id:"v2",last_checked_at:report.observed_at,last_success_at:report.observed_at};
  const detail={monitor,checks:[{status:"succeeded",id:"check",version_id:"v2",started_at:report.observed_at}],rule_baselines:[],
    published_period:period,published_run_id:run.id,versions:[{id:"v2",period_end:period,period_seq:1,state:"ready",report_run_id:run.id},{id:"v1",period_end:"2025-12-31",period_seq:1,state:"ready"}]};
  page.on("pageerror",e=>errors.push(e.message));
  page.on("dialog",d=>d.accept());
  await page.route("**/*",route=>{
    const req=route.request(),u=new URL(req.url()),s=u.pathname;
    const send=json=>route.fulfill({json});
    if(u.origin!==origin){errors.push("unexpected origin");return route.abort();}
    if(req.method()!=="GET"){
      const body=req.postDataJSON();writes.push({s,body});
      if(s==="/v1/history/queries/query/disclosures"&&quick?.Disclosures){
        requested=true;return send({status:"preparing"});
      }
      if(s==="/v1/monitors"){
        if(full)return route.fulfill({status:409,json:{error:"monitor_limit_reached"}});
        followed=true;return send({monitor});
      }
      if(s==="/v1/monitors/hm_1"&&req.method()==="PATCH"){monitor.enabled=body.enabled;return send({monitor});}
      if(s==="/v1/history/queries")return send({query:{run:{id:"query"}}});
      errors.push("unexpected write "+s);return route.abort();
    }
    if(s==="/companies.json")return send({[market]:{updated:Math.floor(Date.now()/1000),rows:[[code,name,""]]}});
    if(s==="/v1/me")return send({user_id:"controlled"});
    if(s==="/v1/storage")return send({quota_used_ratio:0});
    if(s==="/v1/runs")return send({runs:[{market,run,summary}]});
    if(s==="/v1/history/company")return send({market,code,entries:[entry],monitor_enabled:true,used:followed?1:0,limit:10,monitors:followed?[monitor]:[]});
    if(s==="/v1/runs/"+run.id)return send({market,run,data:{report,brief,eligibility:{state:"nonfinancial"}}});
    if(s.endsWith("/investigations"))return send({status:"unavailable",can_prepare:false});
    if(s==="/v1/monitors")return send({monitors:[monitor],capacity_used:1,capacity_limit:10});
    if(s==="/v1/monitors/hm_1")return send(detail);
    if(s==="/v1/monitors/hm_1/events")return send({events:u.searchParams.get("after")==="0"?[{seq:1,kind:"rule_new",rule_id:"R-01",payload:{publication_baseline:{period_end:"2025-12-31",period_seq:1}},run_id:run.id,version_id:"v2",created_at:report.observed_at}]:[]});
    if(s==="/v1/history/queries")return send({queries:[]});
    if(s==="/v1/history/queries/query")return send(quick ?
      {market,run:{...run,id:"query",model_budget_used:0},data:{quick:requested?quick:plain,disclosure_status:requested?"ready":"available",quick_status:"ready",company:report.company,input_hash:quick.SourceHash,periods:[],sources:[],observed_at:report.observed_at}} :
      {market,run:{id:"query",code,status:"queued"}});
    if(s==="/workspace-config.js")return route.fulfill({contentType:"text/javascript",
      body:fs.readFileSync(web+s,"utf8").replace("PRIMARY = false","PRIMARY = true")});
    if(s==="/" || /^\/(fonts\/)?[\w.-]+\.(html|woff2|js|css)$/.test(s))
      return route.fulfill({path:web+(s==="/"?"/index.html":s)});
    if(s==="/favicon.ico")return route.fulfill({status:204});
    errors.push(s);
    return route.abort();
  });
  const shot=suffix=>page.screenshot({path:path.join(output,width+"-"+suffix+".png")});
  const btn=name=>page.getByRole("button",{name,exact:true});
  const fits=async()=>assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.goto(origin+"/#/research");
  await page.selectOption("#primary-market",market);
  await page.fill("#primary-code",code);
  await btn("查看公司").click();
  await btn("阅读财报").waitFor();
  await fits();await shot("company");
  if(quick){
    const start=Date.now();
    await btn("生成基础速读").click();
    const section=page.locator("#history-detail .financial-brief");
    await section.waitFor();
    assert.ok(await section.evaluate(el=>el.getBoundingClientRect().top<innerHeight/2));
    console.log(JSON.stringify({width,offlineClickToBriefMs:Date.now()-start}));
    assert.ok((await section.innerText()).includes(quick.Title));
    assert.equal(await page.locator('#history-detail a[href*="/export?format=brief"]').count(),2);
    if(quick.Comparison){
      const rows=section.locator(".compare-table tbody tr");
      assert.equal(await rows.count(),quick.Comparison.Rows.length);
      for(const [i,row] of quick.Comparison.Rows.entries()){
        const cells=await rows.nth(i).locator("td").allTextContents();
        assert.deepEqual(cells,[row.Prior,row.Current,row.Change]);
      }
      await rows.first().locator("button").click();
      const drawer=page.locator("#evidence-drawer");
      await drawer.waitFor();
      assert.equal(await drawer.locator(".evidence-card").count(),quick.Comparison.Rows[0].Anchors.length);
      await page.keyboard.press("Escape");
    }
    if(quick.Disclosures){
      await btn("查阅同期公告（不调用模型）").click();
      await section.locator(".filing-notes").waitFor();
      const notes=section.locator(".filing-notes");
      assert.equal(await notes.locator(".filing-answer").count(),quick.Disclosures.items.length);
      assert.ok((await notes.innerText()).includes(quick.Disclosures.coverage));
      for(const [i,item] of quick.Disclosures.items.entries()){
        const card=notes.locator(".filing-answer").nth(i);
        assert.equal(await card.locator("a").first().getAttribute("href"),quick.Disclosures.url+"#page="+item.page);
        assert.equal(await card.locator("blockquote").first().textContent(),item.quote);
        if(item.amount_page){
          const toggle=card.locator("summary").filter({hasText:"核对金额与同比"});
          await toggle.click();
          assert.equal(await card.locator("blockquote").last().textContent(),item.amount_quote);
          assert.equal(await card.locator("a").last().getAttribute("href"),quick.Disclosures.url+"#page="+item.amount_page);
          await fits();await toggle.click();
        }
      }
      for(const gap of quick.Disclosures.gaps||[]){
        assert.ok((await notes.locator(".filing-gaps").innerText()).includes(gap.explanation));
      }
      await fits();await shot("quick");
      await notes.scrollIntoViewIfNeeded();await shot("notes");
    }else{await fits();await shot("quick");}
    if(quick.Trends){
      await section.getByText(/近三年同期对照/).first().click();
      const trend=section.locator(".brief-trend");
      assert.equal(await trend.count(),quick.Trends.length);
      await trend.first().scrollIntoViewIfNeeded();
      await fits();await shot("trends");
      await btn(quick.Trends[0].Label).first().click();
      await page.locator(".evidence-card").nth(2).waitFor();
    }else await section.locator("button").first().click();
    await page.locator(".evidence-card").first().waitFor();
    assert.equal(writes.length,quick.Disclosures?2:1);
    assert.equal(writes[0].s,"/v1/history/queries");
    assert.equal(writes[0].body.quick,true);
    assert.deepEqual(errors,[]);
    await page.close();return;
  }
  await btn("阅读财报").click();
  const heading=page.locator("#history-study-detail .reader-heading");
  await heading.locator("h2").waitFor();
  assert.ok((await heading.locator("h2").innerText()).includes(name));
  assert.ok((await heading.locator(".reading-scope").innerText()).includes(period));
  // The embedded title duplicates the visible report header and is hidden by CSS.
  if(brief)await page.locator(".reader-v3 .financial-brief").waitFor();
  else await page.locator(".reader-v3").getByText("关键发现",{exact:true}).first().waitFor();
  assert.equal(writes.length,0);
  await btn("关注公司").click();
  await page.getByText(/已达到 10 家上限/).waitFor();
  full=false;
  await btn("关注公司").click();
  await page.locator(".monitor-summary").waitFor();
  assert.equal(writes[0].body.request_key,writes[1].body.request_key);
  assert.equal(writes[1].body.report_run_id,run.id);
  assert.ok(!writes[1].body.query_id);
  const text=await page.locator(".monitor-summary").innerText();
  assert.match(text,/新财期/);assert.match(text,/新增关注/);assert.match(text,/对照 2025-12-31/);
  await page.locator(".monitor-summary").evaluate(el=>el.prepend("模拟监测事件 · 仅用于交互验证"));
  await fits();await shot("follow");
  await btn("暂停监测").click();await btn("恢复监测").click();await btn("暂停监测").waitFor();
  const cases=await page.evaluate(d=>{
    const read=(events=[])=>monitorSummary(d,events,false).textContent;
    const c=d.checks[0],v=d.versions[0],results=[];
    v.period_seq=2;results.push(read());
    d.checks.push({...c});results.push(read());
    results.push(read([{kind:"check_completed",payload:{check_id:c.id},run_id:"x"},{kind:"data_revision_no_signal",version_id:v.id,run_id:"x"}]));
    c.status="failed";results.push(read([{kind:"rule_unknown",version_id:v.id,rule_id:"R-02",run_id:d.published_run_id}]));
    return results;
  },detail);
  for(const [i,pattern] of [/历史修订/,/未发现新财报/,/业务信号未变/,/检查未完成.*暂不可比.*阅读已发布报告/].entries())assert.match(cases[i],pattern);
  await btn("阅读已发布报告 · "+period).click();
  await btn("公司页").click();
  await btn("已关注 · 查看变化").waitFor();
  await btn("查看历史数据").click();
  await page.waitForFunction(()=>historyState.selected==="query");
  assert.equal(writes.at(-1).body.version,report.history_input_hash);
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
