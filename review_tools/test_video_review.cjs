// 仅对隔离报告运行：参数为 Playwright 模块、Chrome、服务 URL、证据目录。
const {chromium} = require(process.argv[2]);
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const [executablePath, base, run] = process.argv.slice(3);
(async () => {
  const browser = await chromium.launchPersistentContext(path.join(run, 'browser-profile'), {
    executablePath, headless: true, viewport: {width: 1440, height: 1100},
    args: ['--headless=new', '--no-sandbox', '--disable-dev-shm-usage']
  });
  const results = [];
  try {
    for (const id of ['deep-eiou-smoke', 'wasb-smoke']) {
      const page = await browser.newPage();
      const errors = [];
      page.on('pageerror', error => errors.push(String(error)));
      await page.goto(`${base}/r/${id}/review/index.html`);
      await page.waitForFunction(() => document.getElementById('save-status').textContent.includes('已连接远程'));
      await page.waitForFunction(() => [...document.querySelectorAll('video')].every(v => v.readyState >= 2));
      await page.click('#play');
      await page.waitForFunction(() => [...document.querySelectorAll('video')].every(v => v.currentTime > .5));
      await page.click('#play');
      await page.locator('#seek').evaluate(el => { el.value = 80; el.dispatchEvent(new Event('input')); });
      await page.waitForFunction(() => [...document.querySelectorAll('video')].every(v => !v.seeking && Math.abs(v.currentTime - 3.2) < .02));
      await page.click('#next');
      assert.equal(await page.textContent('#frame'), '81');
      await page.click('#previous');
      assert.equal(await page.textContent('#frame'), '80');
      await page.selectOption('#decision', 'rejected');
      await page.fill('#reason', '隔离浏览器测试，不代表人工质量决定');
      await page.click('#remote-save');
      await page.waitForFunction(() => document.getElementById('save-status').textContent.startsWith('已保存到远程'));
      await page.reload();
      await page.waitForFunction(() => document.getElementById('save-status').textContent.includes('已连接远程'));
      assert.equal(await page.inputValue('#decision'), 'rejected');
      assert.equal(await page.inputValue('#reason'), '隔离浏览器测试，不代表人工质量决定');
      const saved = await page.evaluate(async () => (await (await fetch('approval.json')).json()));
      assert.equal(saved.quality_approved, false);
      // 另一页面保存后，旧版本不能覆盖；输入保留供备份。
      const other = await browser.newPage();
      await other.goto(page.url());
      await other.waitForFunction(() => !document.getElementById('remote-save').disabled);
      await other.fill('#reason', '较新的隔离副本记录');
      await other.click('#remote-save');
      await other.waitForFunction(() => document.getElementById('save-status').textContent.startsWith('已保存到远程'));
      await page.fill('#reason', '旧页面修改应保留');
      await page.click('#remote-save');
      await page.waitForFunction(() => document.getElementById('save-status').textContent.startsWith('保存失败'));
      assert.equal(await page.inputValue('#reason'), '旧页面修改应保留');
      assert.equal((await other.evaluate(async () => (await (await fetch('approval.json')).json()))).note, '较新的隔离副本记录');
      await page.screenshot({path: path.join(run, `${id}.png`)});
      assert.deepEqual(errors, []);
      results.push({id, playback: true, seek: true, saveReload: true, conflictPreserved: true, errors});
      await other.close();
      page.on('dialog', dialog => dialog.accept());
      await page.close();
    }
    fs.writeFileSync(path.join(run, 'browser-results.json'), JSON.stringify(results, null, 2));
    console.log(JSON.stringify(results));
  } finally { await browser.close(); }
})().catch(error => {console.error(error); process.exitCode = 1;});
