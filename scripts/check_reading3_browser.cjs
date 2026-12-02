const baseURL=process.env.FINRUN_READER_PREVIEW_URL||'http://127.0.0.1:18932/';
const fs=require('fs');
const path=require('path');
const {chromium}=require(process.env.FINRUN_PLAYWRIGHT_PACKAGE);
(async()=>{
 const target=path.resolve(process.argv[2]);
 const browser=await chromium.launch({headless:true,executablePath:process.env.FINRUN_CHROMIUM_PATH});
 const context=await browser.newContext();const page=await context.newPage();
 const errors=[],requests=[];page.on('pageerror',e=>errors.push(String(e)));page.on('request',r=>requests.push(r.url()));
 const record={result:'running',scope:'offline actual application JS / synthetic reports',live_model_calls:0,new_source_requests:0,cases:[]};
 try{
 await page.goto(baseURL);
 record.fixture_model_modes=await page.evaluate(()=>[...new Set(Object.values(fixture.reports).map(r=>r.metadata.model_mode))]);
 record.scope='Retained '+record.fixture_model_modes.join('/')+' reports / actual application JS, zero new dispatch';
 for(const width of [1280,390])for(const market of ['CN','HK','US']){
  await page.setViewportSize({width,height:900});await page.evaluate(m=>showReport(m),market);
  await page.waitForSelector('.reader-v3 h2');
  const p=await page.evaluate(m=>fixture.reports[m].reading.reader,market);
  const body=await page.locator('.reader-v3').innerText();
  for(const c of p.claims){if(!await page.locator('#'+c.claim_id).count())throw Error('missing claim '+c.claim_id);}
  const links=page.locator('.reader-v3 a').filter({hasText:'依据'});const n=await links.count();
  for(let i=0;i<n;i++){
   await links.nth(i).evaluate(el=>{for(let p=el.parentElement;p;p=p.parentElement)if(p.tagName==='DETAILS')p.open=true;});
   const claimId=await links.nth(i).evaluate(el=>el.parentElement.id);
   const expected=p.claims.find(c=>c.claim_id===claimId).evidence_anchors;
   await links.nth(i).click();
   const actual=await page.locator('[data-selected-evidence] a').evaluateAll(rows=>rows.map(a=>a.hash.slice(1)));
   if(JSON.stringify(expected)!==JSON.stringify(actual))throw Error('evidence anchor set mismatch');
   const good=await page.evaluate(()=>{const panel=document.querySelector('[data-selected-evidence]');return panel&&panel.querySelectorAll('a').length===document.querySelectorAll('.evidence-selected').length&&panel.closest('details').open;});if(!good)throw Error('evidence mismatch');
  }
  const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth);if(overflow)throw Error('overflow '+market+width);
  await page.screenshot({path:path.join(target,market+'-'+width+'.png'),fullPage:true});
  await page.getByRole('button',{name:'报告信息',exact:true}).click();if(!(await page.locator('#history-study-detail').innerText()).includes(p.report_info))throw Error('report_info mismatch');
  await page.getByRole('button',{name:'返回阅读报告',exact:true}).click();await page.waitForSelector('.reader-v3 h2');
  for(const suffix of ['report.md','reading.zip']){const response=await page.request.get(baseURL+market+'-'+suffix);if(response.status()!==200)throw Error('download');}
  record.cases.push({market,width,all_claims:p.claims.length,evidence_links:n,no_overflow:true,report_info:true,downloads:true});
 }
 await page.evaluate(()=>{fixture.reports.CN.reading.reader.claims[0].text='tampered';showReport('CN');});await page.getByText('阅读内容与获准报告不一致，未展示。',{exact:true}).waitFor();
 record.tamper_rejected=true;record.api_calls=await page.evaluate(()=>apiCalls);record.page_errors=errors;record.external_requests=requests.filter(u=>!u.startsWith(baseURL));if(errors.length||record.api_calls||record.external_requests.length)throw Error('unwanted activity');record.result='pass';
 }catch(e){record.error=String(e);record.result='fail';}finally{fs.writeFileSync(path.join(target,'browser-r3.json'),JSON.stringify(record,null,2)+'\n');await browser.close();}
 console.log(JSON.stringify(record));process.exitCode=record.result==='pass'?0:1;
})();
