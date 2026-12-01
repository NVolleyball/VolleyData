// 只写隔离报告的审批副本；真实报告保持 pending。
const {chromium}=require(process.argv[2]);
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const [executablePath,url,out,profile]=process.argv.slice(3);
(async()=>{
  assert(url.includes('/r/court-jump-test/'));
  const browser=await chromium.launchPersistentContext(profile,{executablePath,headless:true,
    args:['--no-sandbox','--disable-dev-shm-usage'],viewport:{width:1500,height:1100}});
  const page=await browser.newPage(),errors=[],checks=[];
  page.on('pageerror',e=>errors.push(String(e)));
  async function ready(id){await page.waitForFunction(id=>data?.clip.id===id&&ready&&document.getElementById('video').readyState>=2&&!document.getElementById('video').seeking,id);}
  try{
    await page.goto(url);await page.waitForFunction(()=>!document.getElementById('save').disabled);
    const ids=await page.locator('#clip option').evaluateAll(ns=>ns.map(n=>n.value));assert.equal(ids.length,2);
    for(const id of ids){
      await page.selectOption('#clip',id);await ready(id);await page.click('#validStart');await ready(id);
      const start=await page.locator('#seek').inputValue();await page.click('#forward');await ready(id);assert.equal(Number(await page.locator('#seek').inputValue()),Number(start)+1);
      await page.click('#back');await ready(id);assert.equal(await page.locator('#seek').inputValue(),start);
      await page.click('#play');await page.waitForFunction(f=>Number(document.getElementById('seek').value)>f+5,Number(start));await page.click('#play');
      const events=await page.locator('#event option').evaluateAll(ns=>ns.map(n=>n.value));
      for(const e of events){await page.selectOption('#event',e);await page.click('#jumpTo');await ready(id);assert((await page.locator('#eventInfo').innerText()).includes('不是精度提升'));}
      const evidence=await page.locator('#gallery img').evaluateAll(async ns=>await Promise.all(ns.map(async n=>{const r=await fetch(n.src);return r.status})));assert(evidence.every(s=>s===200));
      await page.locator('#seek').evaluate(el=>{el.value=0;el.dispatchEvent(new Event('input'))});await ready(id);assert((await page.locator('#state').innerText()).includes('不投影'));
      const pixels=await page.locator('#overlay').evaluate(c=>Array.from(c.getContext('2d').getImageData(0,0,c.width,c.height).data).some(x=>x!==0));assert.equal(pixels,false);
      await page.click('#jumpTo');await ready(id);await page.screenshot({path:path.join(out,id+'.png'),fullPage:true});
      checks.push({id,events,holdoutImages:evidence.length,decodedWidth:await page.locator('#video').evaluate(v=>v.videoWidth),invalidFrameCleared:true});
    }
    await page.selectOption('#clip',ids[0]);await ready(ids[0]);await page.selectOption('#decision','needs_changes');await page.fill('#notes','隔离测试：检查场地与起落标注');
    await page.selectOption('#clip',ids[1]);await ready(ids[1]);await page.fill('#notes','隔离测试：另一片段');await page.click('#save');await page.waitForFunction(()=>document.getElementById('saveState').textContent==='已保存到远程工作区');
    await page.reload();await page.waitForFunction(()=>!document.getElementById('save').disabled);await ready(ids[0]);assert.equal(await page.inputValue('#decision'),'needs_changes');assert.equal(await page.inputValue('#notes'),'隔离测试：检查场地与起落标注');
    // 并发审批冲突：服务拒绝旧 revision，前端保留未保存编辑。
    await page.evaluate(async()=>{let u='/api/court-jump-test/approval',r=await fetch(u).then(r=>r.json());r.document.notes='另一审阅者';await fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(r)});});
    await page.fill('#notes','冲突后保留');await page.click('#save');await page.waitForFunction(()=>document.getElementById('saveState').textContent.includes('保存失败'));assert.equal(await page.inputValue('#notes'),'冲突后保留');
    await page.route('**/api/court-jump-test/approval',route=>route.request().method()==='POST'?route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({error:'隔离测试断线'})}):route.continue());
    await page.fill('#notes','断线后仍保留');await page.click('#save');await page.waitForFunction(()=>document.getElementById('saveState').textContent.includes('隔离测试断线'));assert.equal(await page.inputValue('#notes'),'断线后仍保留');
    await page.setViewportSize({width:390,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));await page.screenshot({path:path.join(out,'mobile.png'),fullPage:true});assert.deepEqual(errors,[]);
    fs.writeFileSync(path.join(out,'browser-validation.json'),JSON.stringify({checks,saveReload:true,conflictRetainsEdits:true,failedSaveRetainsEdits:true,mobileNoOverflow:true,errors},null,2));console.log(JSON.stringify({checks,errors}));
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
