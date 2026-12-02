// 只在隔离审批入口写入，生产审批不变。
const {chromium}=require(process.argv[2]);
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const [executablePath,url,out,profile]=process.argv.slice(3);
(async()=>{
 assert(url.includes('/r/vnl-pose-linkage-test/'));
 const browser=await chromium.launchPersistentContext(profile,{executablePath,headless:true,args:['--no-sandbox','--disable-dev-shm-usage'],viewport:{width:1500,height:1100}});
 const page=await browser.newPage(),errors=[],checks=[];page.on('pageerror',e=>errors.push(String(e)));
 async function readyFor(id){await page.waitForFunction(id=>ready&&current?.id===id&&document.getElementById('video').readyState>=2&&!document.getElementById('video').seeking,id);}
 try{
  await page.goto(url);await page.waitForFunction(()=>!document.getElementById('save').disabled);
  const ids=await page.locator('#event option').evaluateAll(ns=>ns.map(n=>n.value));assert.equal(ids.length,3);
  for(const id of ids){
   await page.selectOption('#event',id);await readyFor(id);await page.click('#newLand');await readyFor(id);
   const f=Number(await page.inputValue('#seek'));await page.click('#forward');await readyFor(id);assert.equal(Number(await page.inputValue('#seek')),f+1);await page.click('#back');await readyFor(id);assert.equal(Number(await page.inputValue('#seek')),f);
   await page.click('#oldLand');await readyFor(id);const old=Number(await page.inputValue('#seek'));
   await page.click('#start');await readyFor(id);const start=Number(await page.inputValue('#seek'));await page.click('#play');await page.waitForFunction(f=>Number(document.getElementById('seek').value)>f+3,start);await page.click('#play');
   await page.locator('[data-method="D"]').uncheck();assert.equal(await page.evaluate(()=>enabled.has('D')),false);await page.locator('[data-method="D"]').check();
   const images=await page.locator('#gallery img').evaluateAll(async ns=>await Promise.all(ns.map(async n=>(await fetch(n.src)).status)));assert(images.every(x=>x===200));assert.equal(images.length,1);
   await page.click('#newLand');await readyFor(id);await page.screenshot({path:path.join(out,id+'.png'),fullPage:true});
   checks.push({id,landing:f,oldLanding:old,videoWidth:await page.locator('#video').evaluate(v=>v.videoWidth),evidenceImages:images.length});
  }
  await page.locator('#seek').evaluate(e=>{e.value=0;e.dispatchEvent(new Event('input'))});await readyFor(ids[2]);assert((await page.locator('#state').innerText()).includes('不投影'));
  assert.equal(await page.locator('#overlay').evaluate(c=>Array.from(c.getContext('2d').getImageData(0,0,c.width,c.height).data).some(x=>x!==0)),false);
  await page.selectOption('#event',ids[0]);await readyFor(ids[0]);await page.selectOption('#decision','needs_changes');await page.fill('#notes','隔离测试：边界需复核');
  await page.selectOption('#event',ids[1]);await readyFor(ids[1]);await page.fill('#notes','隔离测试：保留另一个事件备注');await page.selectOption('#expansion','fix_first');await page.click('#save');await page.waitForFunction(()=>document.getElementById('saveState').textContent==='已保存到远程工作区');
  await page.reload();await page.waitForFunction(()=>!document.getElementById('save').disabled);await readyFor(ids[0]);assert.equal(await page.inputValue('#notes'),'隔离测试：边界需复核');assert.equal(await page.inputValue('#decision'),'needs_changes');assert.equal(await page.inputValue('#expansion'),'fix_first');
  await page.evaluate(async()=>{let u='/api/vnl-pose-linkage-test/approval',r=await fetch(u).then(r=>r.json());r.document.notes='另一审阅者';await fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(r)});});
  await page.fill('#notes','冲突保留');await page.click('#save');await page.waitForFunction(()=>document.getElementById('saveState').textContent.includes('保存失败'));assert.equal(await page.inputValue('#notes'),'冲突保留');
  await page.route('**/api/vnl-pose-linkage-test/approval',route=>route.request().method()==='POST'?route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({error:'断线测试'})}):route.continue());
  await page.fill('#notes','断线保留');await page.click('#save');await page.waitForFunction(()=>document.getElementById('saveState').textContent.includes('断线测试'));assert.equal(await page.inputValue('#notes'),'断线保留');
  await page.setViewportSize({width:390,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));await page.screenshot({path:path.join(out,'mobile.png'),fullPage:true});assert.deepEqual(errors,[]);
  fs.writeFileSync(path.join(out,'validation.json'),JSON.stringify({checks,saveReload:true,conflictRetainsEdits:true,failedSaveRetainsEdits:true,mobileNoOverflow:true,errors},null,2));console.log(JSON.stringify({checks,errors}));
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
