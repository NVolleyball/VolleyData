// 仅在隔离审批副本验证，不为正式报告填写人工决定。
const {chromium}=require(process.argv[2]);
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const [executablePath,url,out]=process.argv.slice(3);
(async()=>{
  assert(url.includes('/r/vnl-dual-test/'));
  const browser=await chromium.launchPersistentContext(path.join(out,'browser-profile'),{
    executablePath,headless:true,args:['--no-sandbox','--disable-dev-shm-usage'],
    viewport:{width:1600,height:1100}});
  const page=await browser.newPage(),errors=[],results=[];
  page.on('pageerror',e=>errors.push(String(e)));
  async function ready(){await page.waitForFunction(()=>[...document.querySelectorAll('video')].every(v=>v.readyState>=2&&!v.seeking));}
  try{
    await page.goto(url);await page.waitForFunction(()=>!document.getElementById('save').disabled);await ready();
    const ids=await page.locator('#clip option').evaluateAll(nodes=>nodes.map(x=>x.value));
    assert.equal(ids.length,8);
    for(const id of ids){
      await page.selectOption('#clip',id);await ready();
      await page.click('#serve');await ready();
      const start=await page.locator('#original').evaluate(v=>v.currentTime);
      await page.click('#play');
      await page.waitForFunction(t=>[...document.querySelectorAll('video')].every(v=>v.currentTime>t+.4),start);
      await page.click('#pause');
      const times=await page.locator('video').evaluateAll(vs=>vs.map(v=>v.currentTime));
      assert(Math.max(...times)-Math.min(...times)<.2);
      await page.click('#next');await ready();
      const stepped=await page.locator('video').evaluateAll(vs=>vs.map(v=>v.currentTime));
      assert(Math.max(...stepped)-Math.min(...stepped)<.002);
      await page.locator('#seek').evaluate(el=>{el.value=Number(el.max)-.2;el.dispatchEvent(new Event('input'));});
      await ready();
      const atEnd=await page.locator('video').evaluateAll(vs=>vs.map(v=>({time:v.currentTime,duration:v.duration,width:v.videoWidth})));
      assert(atEnd.every(v=>v.width===1920&&v.duration-v.time<.5));
      results.push({id,syncTimes:times,stepTimes:stepped,atEnd});
    }
    await page.selectOption('#clip',ids[0]);await ready();
    await page.selectOption('#tracking-decision','mixed');await page.fill('#clip-notes','隔离测试：检查 ID 连续性');
    await page.selectOption('#clip',ids[1]);await ready();await page.selectOption('#ball-decision','failed');
    await page.fill('#clip-notes','隔离测试：球漏检');await page.click('#save');
    await page.waitForFunction(()=>document.getElementById('status').textContent==='已保存到远程');
    await page.reload();await page.waitForFunction(()=>!document.getElementById('save').disabled);await ready();
    assert.equal(await page.inputValue('#tracking-decision'),'mixed');
    assert.equal(await page.inputValue('#clip-notes'),'隔离测试：检查 ID 连续性');
    await page.selectOption('#clip',ids[1]);await ready();assert.equal(await page.inputValue('#ball-decision'),'failed');
    await page.route('**/api/vnl-dual-test/approval',route=>route.request().method()==='POST'?route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({error:'隔离测试断线'})}):route.continue());
    await page.fill('#clip-notes','断线后仍保留');await page.click('#save');
    await page.waitForFunction(()=>document.getElementById('status').textContent.includes('保存失败'));
    assert.equal(await page.inputValue('#clip-notes'),'断线后仍保留');
    await page.screenshot({path:path.join(out,'desktop.png'),fullPage:true});
    await page.setViewportSize({width:390,height:844});
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));
    await page.screenshot({path:path.join(out,'mobile.png'),fullPage:true});
    assert.deepEqual(errors,[]);
    fs.writeFileSync(path.join(out,'browser-validation.json'),JSON.stringify({clips:results,
      savedAndReloaded:true,failedSaveRetainsEdits:true,mobileNoOverflow:true,errors},null,2));
    console.log(JSON.stringify({clips:results.length,savedAndReloaded:true,failedSaveRetainsEdits:true,errors}));
  }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exit(1);});
