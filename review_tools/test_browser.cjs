// 使用外部已有 Playwright/Chrome；所有输出与浏览器数据放入指定联调目录。
// 参数：Playwright 模块路径、Chrome 路径、隔离测试报告 URL、运行目录。
const { chromium } = require(process.argv[2]);
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const [executablePath, url, run] = process.argv.slice(3);

(async () => {
  const browser = await chromium.launchPersistentContext(path.join(run, 'browser-profile'), {
    executablePath, headless: true, args: ['--no-sandbox', '--disable-dev-shm-usage'],
    downloadsPath: run, viewport: {width: 1440, height: 1000}
  });
  const page = await browser.newPage();
  const errors = [];
  page.on('pageerror', error => errors.push(String(error)));
  const results = [];
  try {
    await page.goto(url);
    await page.waitForFunction(() => document.getElementById('save-status').textContent.includes('已连接远程'));
    assert.equal(await page.locator('#local-file').isVisible(), false);
    for (const match of ['women', 'men']) {
      await page.selectOption('#match', match);
      await page.waitForFunction(() => document.getElementById('video').readyState >= 2);
      await page.evaluate(() => document.querySelectorAll('.sample img').forEach(img => img.loading = 'eager'));
      await page.waitForFunction(() => [...document.querySelectorAll('.sample img')].every(img => img.complete && img.naturalWidth > 0));
      await page.evaluate(() => seek(3600));
      await page.waitForFunction(() => { const v = document.getElementById('video'); return !v.seeking && v.readyState >= 2 && Math.abs(v.currentTime - 3600) < 2; });
      await page.evaluate(() => document.getElementById('video').play());
      await page.waitForFunction(() => document.getElementById('video').currentTime > 3600.5);
      await page.evaluate(() => document.getElementById('video').pause());
      results.push(await page.evaluate(() => ({match: document.getElementById('match').value,
        images: document.querySelectorAll('.sample img').length,
        time: document.getElementById('video').currentTime,
        width: document.getElementById('video').videoWidth})));
    }
    await page.selectOption('#decision', 'needs_work');
    await page.fill('#note', '浏览器自动测试：仅隔离副本，不代表人工审核');
    await page.locator('.sample select').first().selectOption('UNCERTAIN');
    await page.click('#remote-save');
    await page.waitForFunction(() => document.getElementById('save-status').textContent.startsWith('已保存到远程'));
    await page.reload();
    await page.waitForFunction(() => document.getElementById('save-status').textContent.includes('已连接远程'));
    assert.equal(await page.inputValue('#decision'), 'needs_work');
    assert.equal(await page.inputValue('#note'), '浏览器自动测试：仅隔离副本，不代表人工审核');
    await page.selectOption('#match', 'men');
    assert.equal(await page.locator('.sample select').first().inputValue(), 'UNCERTAIN');
    assert.deepEqual(errors, []);
    await page.screenshot({path: path.join(run, 'browser-check.png')});
    fs.writeFileSync(path.join(run, 'browser-results.json'), JSON.stringify({results, savedAndReloaded: true, errors}, null, 2));
    console.log(JSON.stringify({results, savedAndReloaded: true, errors}));
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
