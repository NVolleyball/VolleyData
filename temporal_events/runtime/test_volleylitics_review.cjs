// 仅针对隔离副本验证媒体播放和远程保存；不得向正式审阅写测试决定。
const {chromium} = require(process.argv[2]);
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const [executablePath, url, output] = process.argv.slice(3);

(async () => {
  assert.ok(url.includes('/r/volleylitics-test/'), '必须使用隔离测试报告');
  fs.mkdirSync(output, {recursive: true});
  const browser = await chromium.launchPersistentContext(path.join(output, 'profile'), {
    executablePath, headless: true, viewport: {width: 1360, height: 1000},
    args: ['--no-sandbox', '--disable-dev-shm-usage']
  });
  const page = await browser.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(String(e)));
  try {
    await page.goto(url);
    await page.waitForFunction(() => document.querySelector('#status').textContent === '已读取远程记录');
    await page.waitForFunction(() => document.querySelector('#video').readyState >= 2);
    const buttons = await page.locator('#choices button').count();
    assert.ok(buttons > 0);
    await page.locator('#choices button').first().click();
    await page.waitForFunction(() => !document.querySelector('#video').paused);
    const before = await page.locator('#video').evaluate(v => v.currentTime);
    await page.waitForFunction(t => document.querySelector('#video').currentTime > t + 0.3, before);
    await page.locator('#video').evaluate(v => v.pause());
    for (const [index, audio] of (await page.locator('audio').all()).entries()) {
      await audio.evaluate(a => { a.load(); return a.play(); });
      await page.waitForFunction(i => document.querySelectorAll('audio')[i].currentTime > 0.1, index);
      await audio.evaluate(a => a.pause());
      assert.equal(await audio.evaluate(a => a.error), null);
    }
    await page.selectOption('#decision', 'needs_followup');
    await page.fill('#notes', '自动测试隔离副本：不代表人工验收');
    await page.click('#save');
    await page.waitForFunction(() => document.querySelector('#status').textContent === '已保存到远程');
    await page.reload();
    await page.waitForFunction(() => document.querySelector('#status').textContent === '已读取远程记录');
    assert.equal(await page.inputValue('#decision'), 'needs_followup');
    assert.equal(await page.inputValue('#notes'), '自动测试隔离副本：不代表人工验收');
    assert.deepEqual(errors, []);
    await page.screenshot({path: path.join(output, 'review.png'), fullPage: true});
    const result = {videoPlayed: true, rallyButtons: buttons, audioPlayed: 4, savedAndReloaded: true, errors};
    fs.writeFileSync(path.join(output, 'result.json'), JSON.stringify(result, null, 2));
    console.log(JSON.stringify(result));
  } finally {
    await browser.close();
  }
})().catch(error => {console.error(error); process.exitCode = 1;});
