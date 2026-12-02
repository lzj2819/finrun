// File-only browser verification; no server, external requests or production UI.
const fs = require('fs');
const path = require('path');
const {pathToFileURL} = require('url');
const {chromium} = require(process.env.FINRUN_PLAYWRIGHT_PACKAGE);

(async () => {
  const report = path.resolve(process.argv[2]);
  const output = path.resolve(process.argv[3]);
  fs.mkdirSync(output, {recursive:false});
  const reading = JSON.parse(fs.readFileSync(path.join(report, 'reading.json'), 'utf8'));
  const record = {status:'running', company:reading.company.ticker, scope:'isolated static offline candidate',
                  cases:[], page_errors:[], blocked_external_requests:[], live_model_calls:0};
  const browser = await chromium.launch({headless:true, executablePath:process.env.FINRUN_CHROMIUM_PATH,
                                         args:['--disable-background-networking']});
  try {
    const context = await browser.newContext();
    await context.route('**/*', route => {
      const url = route.request().url();
      if (url.startsWith('file:') || url.startsWith('data:')) return route.continue();
      record.blocked_external_requests.push(url);
      return route.abort();
    });
    const page = await context.newPage();
    page.on('pageerror', error => record.page_errors.push(String(error)));
    for (const width of [1280, 390]) {
      await page.setViewportSize({width, height:900});
      await page.goto(pathToFileURL(path.join(report, 'report.html')).href);
      const body = await page.locator('body').innerText();
      for (const claim of reading.claims) {
        if (!body.includes(claim.text_zh)) throw Error('missing claim '+claim.claim_id);
      }
      if (!await page.evaluate(() => [...document.images].every(image => image.complete && image.naturalWidth>0)))
        throw Error('chart did not load');
      if (await page.evaluate(() => document.documentElement.scrollWidth>innerWidth)) throw Error('default overflow');
      await page.screenshot({path:path.join(output, width+'-default.png'), fullPage:true});
      const anchors = page.locator('a[href^="#evidence-"]');
      const n = await anchors.count();
      for (let i=0; i<n; i++) {
        const href = await anchors.nth(i).getAttribute('href');
        await anchors.nth(i).click();
        if (await page.evaluate(() => location.hash) !== href) throw Error('wrong evidence target');
        const target = page.locator(href);
        await target.evaluate(element => element.open=true);
        const expected = reading.evidence.find(item => '#'+item.anchor===href);
        if ((await target.locator('.quote').innerText()) !== expected.source_text) throw Error('quote changed');
      }
      if (await page.evaluate(() => document.documentElement.scrollWidth>innerWidth)) throw Error('expanded overflow');
      await page.screenshot({path:path.join(output, width+'-evidence.png'), fullPage:true});
      record.cases.push({width, claims:reading.claims.length, evidence_links:n, charts_loaded:true,
                          no_overflow:true, exact_source_quotes:true});
    }
    if (record.page_errors.length || record.blocked_external_requests.length) throw Error('unexpected activity');
    record.status='pass';
  } catch (error) {
    record.status='failed'; record.error=String(error);
  } finally {
    await browser.close();
    fs.writeFileSync(path.join(output, 'browser.json'), JSON.stringify(record,null,2)+'\n', {flag:'wx'});
  }
  console.log(JSON.stringify(record));
  process.exitCode = record.status==='pass' ? 0 : 1;
})();
