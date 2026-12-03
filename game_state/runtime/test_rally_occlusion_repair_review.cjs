// 真浏览器验证；只能写隔离报告审批，正式approval字节保持不变。
const {chromium}=require(process.argv[2]);
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const [executablePath,url,out,profile,formalApproval]=process.argv.slice(3);
(async()=>{
 const reportId=new URL(url).pathname.split('/')[2];assert(reportId.endsWith('-test'));
 const before=fs.readFileSync(formalApproval,'utf8');assert.equal(JSON.parse(before).status,'pending');
 const browser=await chromium.launchPersistentContext(profile,{executablePath,headless:true,args:['--no-sandbox','--disable-dev-shm-usage'],viewport:{width:1500,height:1100}});
 const page=await browser.newPage(),errors=[],checks=[];page.on('pageerror',e=>errors.push(String(e)));
 page.on('dialog',d=>d.accept());
 async function ready(){await page.waitForFunction(()=>video.readyState>=2&&!video.seeking&&!!c&&!!v)}
 try{
  await page.goto(url);await page.waitForFunction(()=>!document.getElementById('save').disabled);await ready();
  assert((await page.locator('h1').innerText()).includes('v2.1'));
  const ids=await page.locator('#clip option').evaluateAll(ns=>ns.map(n=>n.value));assert.equal(ids.length,2);
  assert.equal(await page.locator('#methods button').count(),4);
  assert.equal(await page.locator('#timeline').evaluate(el=>el.height),220);
  for(const id of ids){
   await page.selectOption('#clip',id);await page.waitForFunction(id=>c?.id===id,id);await ready();assert.equal(await page.evaluate(()=>c.id),id);assert(await page.evaluate(()=>c.global_overlap_counts.length===c.frames&&c.global_overlap_counts.some(n=>n>0)));
   for(const method of ['B0','L1','L2A','L2B']){
    const time=await page.evaluate(()=>video.currentTime);await page.click(`[data-method="${method}"]`);await ready();
    assert.equal(await page.evaluate(()=>method),method);assert.equal(await page.evaluate(()=>video.currentTime),time);
    assert.equal(await page.locator('#roster button').count(),12);assert.equal(await page.locator('#stats tr').count(),4);
    await page.click('#main');await ready();const start=Number(await page.inputValue('#seek'));
    await page.click('#next');await ready();assert.equal(Number(await page.inputValue('#seek')),start+1);
    await page.click('#prev');await ready();assert.equal(Number(await page.inputValue('#seek')),start);
    for(const button of await page.locator('#checks button').evaluateAll(ns=>ns.map(n=>+n.dataset.frame))){
     await page.locator(`#checks [data-frame="${button}"]`).click();await ready();assert.equal(Number(await page.inputValue('#seek')),button);
    }
    for(const p of await page.locator('#roster button').evaluateAll(ns=>ns.map(n=>n.id))){await page.click('#'+p);assert.equal(await page.evaluate(()=>selected),p.slice(2));assert((await page.locator('#'+p).getAttribute('class')).includes('active'));await page.click('#'+p)}
    const unknown=await page.locator('#unassigned option').evaluateAll(ns=>ns.map(n=>n.value).filter(Boolean));
    if(unknown.length){await page.selectOption('#unassigned',unknown[0]);assert.equal(await page.evaluate(()=>selected),unknown[0]);await page.selectOption('#unassigned','')}
    await page.evaluate(()=>seek(0));await ready();assert((await page.locator('#frame').innerText()).includes('非主镜头'));
    assert.equal(await page.locator('#overlay').evaluate(x=>Array.from(x.getContext('2d').getImageData(0,0,x.width,x.height).data).some(v=>v)),false);
    checks.push({clip:id,method,keyframes:await page.locator('#checks button').count(),slots:12,unassignedChoices:unknown.length});
   }
   await page.click('#main');await ready();const start=Number(await page.inputValue('#seek'));await page.click('#play');await page.waitForFunction(f=>Number(document.getElementById('seek').value)>f+5,start);await page.click('#play');
   await page.click('#tail');await ready();assert.equal(Number(await page.inputValue('#seek')),await page.evaluate(()=>c.main_shot[1]));
   await page.evaluate(()=>seek(c.frames-1));await ready();assert.equal(Number(await page.inputValue('#seek')),await page.evaluate(()=>c.frames-1));
   await page.evaluate(()=>seek(Math.round((c.main_shot[0]+c.main_shot[1])/2)));await ready();await page.screenshot({path:path.join(out,id+'.png'),fullPage:true});
  }
  await page.selectOption('#decision','needs_changes');await page.fill('#notes','隔离测试：四方案逐帧对照');await page.click('#save');await page.waitForFunction(()=>document.getElementById('save-state').textContent==='已保存到远程');
  await page.reload();await page.waitForFunction(()=>!document.getElementById('save').disabled);await page.selectOption('#clip',ids[1]);await page.waitForFunction(id=>c?.id===id,ids[1]);await ready();await page.click('[data-method="L2B"]');assert.equal(await page.inputValue('#notes'),'隔离测试：四方案逐帧对照');
  await page.click('[data-method="B0"]');assert.equal(await page.inputValue('#notes'),'');await page.click('[data-method="L2B"]');
  await page.evaluate(async reportId=>{const u=`/api/${reportId}/approval`,r=await fetch(u).then(r=>r.json());r.document.test='并发';const res=await fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(r)});if(!res.ok)throw Error('并发测试写入失败')},reportId);
  await page.fill('#notes','冲突保留');await page.click('#save');await page.waitForFunction(()=>document.getElementById('save-state').textContent.includes('保存失败'));assert.equal(await page.inputValue('#notes'),'冲突保留');
  await page.route(`**/api/${reportId}/approval`,r=>r.request().method()==='POST'?r.fulfill({status:503,contentType:'application/json',body:JSON.stringify({error:'断线测试'})}):r.continue());
  await page.fill('#notes','断线保留');await page.click('#save');await page.waitForFunction(()=>document.getElementById('save-state').textContent.includes('断线测试'));assert.equal(await page.inputValue('#notes'),'断线保留');
  await page.setViewportSize({width:390,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));await page.screenshot({path:path.join(out,'mobile.png'),fullPage:true});
  assert.deepEqual(errors,[]);assert.equal(fs.readFileSync(formalApproval,'utf8'),before);
  const result={checks,all96SeededPlayerSelections:true,saveReload:true,perClipMethodApproval:true,conflictRetainsEdits:true,failedSaveRetainsEdits:true,mobileNoOverflow:true,formalApprovalUnchanged:true,errors};
  fs.writeFileSync(path.join(out,'validation.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
