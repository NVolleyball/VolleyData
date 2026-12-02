// 只对隔离审批入口写入，正式结果和人工审批不变。
const {chromium}=require(process.argv[2]);
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const [executablePath,url,out,profile]=process.argv.slice(3);
(async()=>{
 assert(url.includes('/r/vnl-auto-grounding-test/'));
 const browser=await chromium.launchPersistentContext(profile,{executablePath,headless:true,args:['--no-sandbox','--disable-dev-shm-usage'],viewport:{width:1500,height:1100}});
 const page=await browser.newPage(),errors=[],checks=[];page.on('pageerror',e=>errors.push(String(e)));
 async function readyFor(key){await page.waitForFunction(k=>ready&&current?.key===k&&document.getElementById('video').readyState>=2&&!document.getElementById('video').seeking,key)}
 try{
  await page.goto(url);await page.waitForFunction(()=>!document.getElementById('save').disabled);
  const keys=await page.locator('#track option').evaluateAll(ns=>ns.map(n=>n.value));assert.equal(keys.length,25);
  const targets=keys.slice(0,3);
  for(const key of targets){
   await page.selectOption('#track',key);await readyFor(key);await page.click('#reference');await readyFor(key);
   const f=Number(await page.inputValue('#seek'));await page.click('#forward');await readyFor(key);assert.equal(Number(await page.inputValue('#seek')),f+1);await page.click('#back');await readyFor(key);assert.equal(Number(await page.inputValue('#seek')),f);
   const buttons=page.locator('#events button');assert.equal(await buttons.count(),1);
   await buttons.first().click();await readyFor(key);const start=Number(await page.inputValue('#seek'));await page.click('#play');await page.waitForFunction(f=>Number(document.getElementById('seek').value)>f+3,start);await page.click('#play');
   await page.locator('[data-method="F"]').uncheck();assert.equal(await page.evaluate(()=>enabled.has('F')),false);await page.locator('[data-method="F"]').check();
   await page.locator('[data-method="raw"]').check();await page.locator('[data-method="raw"]').uncheck();
   const images=await page.locator('#gallery img').evaluateAll(async ns=>await Promise.all(ns.map(async n=>(await fetch(n.src)).status)));assert.deepEqual(images,[200]);
   await page.click('#reference');await readyFor(key);await page.screenshot({path:path.join(out,key+'.png'),fullPage:true});
   assert((await page.locator('#anchors').innerText()).includes('起跳侧取帧'));
   checks.push({key,referenceLanding:f,videoWidth:await page.locator('#video').evaluate(v=>v.videoWidth),autoEvents:await buttons.count()});
  }
  // 其余候选全部可选择；含无候选与端点拒绝情况。
  for(const key of keys.slice(3)){await page.selectOption('#track',key);await readyFor(key)}
  await page.selectOption('#track','18949_r143-7');await readyFor('18949_r143-7');await page.locator('#events button').first().click();await readyFor('18949_r143-7');assert((await page.locator('#eventInfo').innerText()).includes('端点不可靠'));
  await page.locator('#seek').evaluate(e=>{e.value=0;e.dispatchEvent(new Event('input'))});await readyFor('18949_r143-7');assert((await page.locator('#state').innerText()).includes('不投影'));
  assert.equal(await page.locator('#overlay').evaluate(c=>Array.from(c.getContext('2d').getImageData(0,0,c.width,c.height).data).some(x=>x!==0)),false);
  await page.selectOption('#track',targets[0]);await readyFor(targets[0]);await page.selectOption('#decision','needs_changes');await page.fill('#notes','隔离测试：自动起落意见');await page.selectOption('#nextStep','fix_first');await page.click('#save');await page.waitForFunction(()=>document.getElementById('saveState').textContent==='已保存到远程工作区');
  await page.reload();await page.waitForFunction(()=>!document.getElementById('save').disabled);await readyFor(targets[0]);assert.equal(await page.inputValue('#notes'),'隔离测试：自动起落意见');assert.equal(await page.inputValue('#nextStep'),'fix_first');
  await page.evaluate(async()=>{let u='/api/vnl-auto-grounding-test/approval',r=await fetch(u).then(r=>r.json());r.document.notes='并发测试';await fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(r)});});
  await page.fill('#notes','冲突保留');await page.click('#save');await page.waitForFunction(()=>document.getElementById('saveState').textContent.includes('保存失败'));assert.equal(await page.inputValue('#notes'),'冲突保留');
  await page.route('**/api/vnl-auto-grounding-test/approval',route=>route.request().method()==='POST'?route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({error:'断线测试'})}):route.continue());
  await page.fill('#notes','断线保留');await page.click('#save');await page.waitForFunction(()=>document.getElementById('saveState').textContent.includes('断线测试'));assert.equal(await page.inputValue('#notes'),'断线保留');
  await page.setViewportSize({width:390,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));await page.screenshot({path:path.join(out,'mobile.png'),fullPage:true});assert.deepEqual(errors,[]);
  fs.writeFileSync(path.join(out,'validation.json'),JSON.stringify({checks,allTrackSelections:25,rejectedAnchorVisible:true,saveReload:true,conflictRetainsEdits:true,failedSaveRetainsEdits:true,mobileNoOverflow:true,errors},null,2));console.log(JSON.stringify({checks,errors}));
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
