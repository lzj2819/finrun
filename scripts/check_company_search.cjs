"use strict";
// Read-only local check. Refuse all writes and any off-origin requests.
const {chromium}=require(process.env.FINRUN_PLAYWRIGHT_MODULE || "playwright");
const assert=require("node:assert/strict");
const fs=require("node:fs"),path=require("node:path");
const port=Number(process.argv[2]||8080);
assert.ok(Number.isInteger(port)&&port>0&&port<=65535);
const origin="http://127.0.0.1:"+port;
const output=path.join(__dirname,"../artifacts/validation/company-search-"+Date.now());
async function check(browser,width){
 const page=await browser.newPage({viewport:{width,height:880}});
 page.setDefaultTimeout(8500);
 const errors=[],requests=[];
 let offline=false;
 page.on("pageerror",e=>errors.push(e.message));
 await page.route("**/*",route=>{
  const req=route.request(),u=new URL(req.url());
  if(req.method()!=="GET"||u.origin!==origin){errors.push(req.method()+" "+u.pathname);return route.abort();}
  if(u.pathname==="/companies.json"){
   assert.equal(u.search,"");
   if(offline)return route.fulfill({json:{}});
  }
  if(u.pathname==="/v1/history/company")requests.push(Object.fromEntries(u.searchParams));
  return route.continue();
 });
 const search=page.locator("#primary-code"),market=page.locator("#primary-market");
 const options=page.getByRole("option").and(page.locator(".company-match"));
 const choose=async(text,code)=>{
  await search.fill(text);
  await options.filter({hasText:code}).first().waitFor();
 };
 const fits=async()=>assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 const open=async(m,c)=>{
  await page.locator(".company-panel").first().waitFor();
  assert.deepEqual(requests.at(-1),{market:m,code:c});
  await fits();
  await page.getByRole("button",{name:"← 查其他公司"}).click();
  await search.waitFor();
 };
 await page.goto(origin+"/#/research");
 await choose("比亚迪","002594");await options.filter({hasText:"01211"}).waitFor();
 await fits();
 await page.screenshot({path:path.join(output,width+"-matches.png")});
 await options.filter({hasText:"01211"}).click();await open("HK","01211");
 await choose("茅台","600519");
 // Simulate delayed notification of a route that has already been rendered.
 await page.evaluate(()=>window.dispatchEvent(new HashChangeEvent("hashchange")));
 assert.ok(await options.filter({hasText:"600519"}).first().isVisible());
 await search.press("ArrowDown");await search.press("Enter");await open("CN","600519");
 await choose("GZMT","600519");await search.press("Enter");await open("CN","600519");
 await choose("腾讯","00700");await options.filter({hasText:"00700"}).click();await open("HK","00700");
 await choose("苹果","AAPL");await options.filter({hasText:"AAPL"}).click();await open("US","AAPL");
 await choose("Apple Inc","AAPL");await search.press("Escape");assert.equal(await options.count(),0);
 await market.selectOption("CN");await choose("比亚迪","002594");
 assert.equal(await options.filter({hasText:"01211"}).count(),0);
 await search.fill("查无此证券甲乙丙");await page.getByText(/未找到匹配公司/).waitFor();
 await search.press("Enter");await page.getByText(/未找到匹配公司/).waitFor();assert.equal(requests.length,5);
 offline=true;await page.reload();await market.selectOption("ALL");
 await search.fill("茅台");await page.getByText(/目录不可用/).first().waitFor();
 await search.fill("600519.SH");await search.press("Enter");await open("CN","600519.SH");
 await search.fill("AAPL");await search.press("Enter");await open("US","AAPL");
 assert.deepEqual(errors,[]);
 await page.close();
}
(async()=>{
 fs.mkdirSync(output,{recursive:true});
 const browser=await chromium.launch({headless:true,executablePath:process.env.FINRUN_CHROMIUM_EXECUTABLE});
 try{for(const width of [1240,390])await check(browser,width);}
 finally{await browser.close();}
 console.log(JSON.stringify({result:"pass",output,widths:[1240,390]}));
})().catch(e=>{console.error(e);process.exitCode=1;});
