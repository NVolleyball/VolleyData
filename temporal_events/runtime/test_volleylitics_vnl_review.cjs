// 只在隔离副本验证，不向正式报告写入测试意见。
const {chromium}=require(process.argv[2]);
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const [executablePath,url,output]=process.argv.slice(3);
(async()=>{
  assert.ok(url.includes('/r/volleylitics-vnl-test/'));
  fs.mkdirSync(output,{recursive:true});
  const browser=await chromium.launchPersistentContext(path.join(output,'profile'),{
    executablePath,headless:true,viewport:{width:1440,height:1100},args:['--no-sandbox','--disable-dev-shm-usage']});
  const page=await browser.newPage(),errors=[];page.on('pageerror',e=>errors.push(String(e)));
  try{
    await page.goto(url);await page.waitForFunction(()=>document.querySelector('#status').textContent==='已读取远程记录');
    const data=await page.evaluate(()=>fetch('data.json').then(r=>r.json()));
    const checks=[];
    for(const m of data.matches){
      await page.selectOption('#match',m.id);
      await page.waitForFunction(id=>document.querySelector('#video').src.includes(id+'.mp4')&&document.querySelector('#video').readyState>=2,m.id);
      assert.equal(await page.locator('#rows .row').count(),m.official.length);
      await page.locator('#rows .row').last().click();
      await page.waitForFunction(t=>{const v=document.querySelector('#video');return !v.paused&&!v.seeking&&v.currentTime>t-3;},m.official.at(-1).start);
      const before=await page.locator('#video').evaluate(v=>v.currentTime);
      await page.waitForFunction(t=>document.querySelector('#video').currentTime>t+.3,before);
      await page.locator('#video').evaluate(v=>v.pause());
      assert.equal(await page.locator('#video').evaluate(v=>v.error),null);
      assert.ok(await page.locator('#live').textContent());
      for(const kind of ['predictions','uncertain']){
        await page.selectOption('#kind',kind);assert.equal(await page.locator('#rows .row').count(),m[kind].length);
        if(m[kind].length){await page.locator('#rows .row').first().click();await page.locator('#video').evaluate(v=>v.pause());}
      }
      await page.selectOption('#kind','official');await page.selectOption('#filter','anchor');
      assert.equal(await page.locator('#rows .row').count(),m.official.filter(r=>r.visual_serve).length);
      checks.push({match:m.id,official:m.official.length,predictions:m.predictions.length,uncertain:m.uncertain.length,latePlayback:true});
    }
    await page.selectOption('#match','16121');
    await page.waitForFunction(()=>document.querySelector('#video').readyState>=2);
    await page.fill('#item-note','隔离测试：条目草稿');
    const itemKey=await page.inputValue('#item');
    await page.locator('#rows .row').nth(1).click();await page.locator('#video').evaluate(v=>v.pause());
    await page.locator('#rows .row').first().click();await page.locator('#video').evaluate(v=>v.pause());
    assert.equal(await page.inputValue('#item-note'),'隔离测试：条目草稿');
    await page.selectOption('#decision','needs_work');await page.fill('#note','自动浏览器检查，不代表人工质量验收');
    await page.click('#save');await page.waitForFunction(()=>document.querySelector('#status').textContent==='已保存到远程');
    await page.reload();await page.waitForFunction(()=>document.querySelector('#status').textContent==='已读取远程记录');
    assert.equal(await page.inputValue('#decision'),'needs_work');assert.equal(await page.inputValue('#item'),itemKey);
    assert.equal(await page.inputValue('#item-note'),'隔离测试：条目草稿');
    assert.equal(await page.inputValue('#note'),'自动浏览器检查，不代表人工质量验收');
    await page.waitForFunction(()=>document.querySelector('#video').readyState>=2);
    await page.screenshot({path:path.join(output,'desktop.png'),fullPage:true});
    await page.setViewportSize({width:390,height:844});
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    await page.screenshot({path:path.join(output,'mobile.png'),fullPage:true});
    assert.deepEqual(errors,[]);
    fs.writeFileSync(path.join(output,'result.json'),JSON.stringify({checks,remoteSavedAndReloaded:true,itemDraftPreserved:true,mobileNoOverflow:true,errors},null,2));
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
