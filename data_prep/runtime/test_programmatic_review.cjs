// 仅在隔离服务上操作审批。验证媒体跳转、远程保存及刷新恢复。
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const [modulePath, executablePath, url, work] = process.argv.slice(2);
const {chromium} = require(modulePath);
(async () => {
  assert(new URL(url).pathname.startsWith('/r/programmatic-test/'));
  const browser = await chromium.launchPersistentContext(path.join(work, 'profile'), {
    executablePath, headless: true, args: ['--no-sandbox','--disable-dev-shm-usage'],
    viewport: {width: 1300, height: 900}, downloadsPath: work
  });
  const errors = [], checked = [], compared=[];
  try {
    const page = await browser.newPage();
    page.on('pageerror', e => errors.push(String(e)));
    const ready = () => page.waitForFunction(() => document.querySelector('#message').textContent === '已连接远程');
    await page.goto(url);
    await ready();
    const ids = await page.locator('#match option').evaluateAll(nodes => nodes.map(n => n.value));
    assert.equal(ids.length,4);
    for (const id of ids) {
      await page.selectOption('#match',id);
      await page.waitForFunction(() => document.querySelector('video').readyState >= 1);
      await page.selectOption('#mode','offset');
      assert(await page.locator('svg circle').count() > 0);
      if(await page.locator('#start-review:visible').count()){
        await page.waitForFunction(id=>current.id===id && currentRallies===rallyCache.get(id),id);
        await page.uncheck('#follow');
        const row=page.locator('.rally-row').nth(2);
        await row.click();
        const expected=await page.evaluate(()=>currentRallies.find(r=>r.rally===selectedRallyNo).recommended_clip);
        for(const [mode,pts] of [['new',expected.start],['old',expected.serve_pred]]){
          const button=page.locator('[data-compare="'+mode+'"]');
          assert.equal(Number(await button.getAttribute('data-play')),pts);
          await button.click();
          await page.waitForFunction(t=>{
            const v=document.querySelector('video');
            return !v.paused && !v.seeking && v.currentTime>t+.1 && v.currentTime<t+2;
          },pts);
          await page.evaluate(()=>document.querySelector('video').pause());
        }
        await page.locator('#start-review summary').click();
        assert(await page.locator('#whistles svg').count()>0);
        await page.locator('#start-review summary').click();
        await page.setViewportSize({width:390,height:844});
        assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
        await page.setViewportSize({width:1300,height:900});
        compared.push(id);
      }
      const target = page.locator('figure button').first();
      const t = Number(await target.getAttribute('data-pts'));
      await target.click();
      await page.waitForFunction(t => {
        const v = document.querySelector('video');
        return !v.seeking && v.readyState >= 2 && Math.abs(v.currentTime-t)<.25;
      }, t);
      await page.evaluate(() => document.querySelector('video').play());
      await page.waitForFunction(t => document.querySelector('video').currentTime > t+.25,t);
      await page.evaluate(() => document.querySelector('video').pause());
      checked.push(id);
    }
    await page.fill('#notes','隔离浏览器往返验证');
    await page.selectOption('#decision','changes_requested');
    await page.click('#save');
    await page.waitForFunction(() => document.querySelector('#message').textContent==='已保存到远程');
    await page.reload();
    await ready();
    assert.equal(await page.inputValue('#notes'),'隔离浏览器往返验证');
    assert.equal(await page.inputValue('#decision'),'changes_requested');
    const concurrent=await browser.newPage();
    await concurrent.goto(url);
    await concurrent.waitForFunction(()=>!document.querySelector('#save').disabled);
    await concurrent.selectOption('#decision','pending');
    await concurrent.click('#save');
    await concurrent.waitForFunction(()=>document.querySelector('#message').textContent==='已保存到远程');
    await concurrent.close();
    const conflict=page.waitForResponse(r=>r.url().endsWith('/api/programmatic-test/approval') && r.status()===409);
    await page.fill('#notes','保留编辑');
    await page.click('#save');
    await page.waitForFunction(() => document.querySelector('#message').textContent.includes('保存失败'));
    await conflict;
    assert.equal(await page.inputValue('#notes'),'保留编辑');
    await page.setViewportSize({width:390,height:844});
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    assert.deepEqual(errors,[]);
    fs.writeFileSync(path.join(work,'browser.json'),JSON.stringify({
      switched_played_and_sought:checked,new_old_seek_and_play:compared,real_revision_conflict:true,saved_and_reloaded:true,failed_save_retains_edits:true,
      mobile_no_overflow:true,errors
    },null,2));
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
