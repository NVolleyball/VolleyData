// 仅在隔离报告中保存测试意见，正式审批保持 pending。
const {chromium}=require(process.argv[2]);
const fs=require('node:fs');
const path=require('node:path');
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const [executablePath,root,profile]=process.argv.slice(3);
const port=18771, url=`http://127.0.0.1:${port}/r/vnl-ball-test/review/index.html`;
const log=fs.openSync(path.join(root,'server.log'),'w');
const server=spawn('python3',['review_tools/serve.py','--registry',path.join(root,'reports.json'),'serve','--port',String(port)],{stdio:['ignore',log,log]});
(async()=>{
 let browser;
 try{
  for(let i=0;i<60;i++){try{const r=await fetch(`http://127.0.0.1:${port}/health`);if(r.ok)break;}catch{}await new Promise(r=>setTimeout(r,200));}
  browser=await chromium.launchPersistentContext(profile,{executablePath,headless:true,args:['--no-sandbox','--disable-dev-shm-usage'],viewport:{width:1500,height:1100}});
  const page=await browser.newPage(),errors=[],checked=[];
  page.on('pageerror',e=>errors.push(String(e)));
  await page.goto(url);await page.waitForFunction(()=>!!selected&&!document.getElementById('save').disabled);
  const ids=await page.locator('#segment option').evaluateAll(o=>o.map(x=>x.value));
  assert.equal(ids.length,2);
  for(const id of ids){
   await page.selectOption('#segment',id);
   await page.waitForFunction(id=>current.segment.id===id&&document.getElementById('video-canvas').dataset.segment===id,id);
   const vars=await page.locator('#variant option').evaluateAll(o=>o.map(x=>x.value));
   assert.equal(vars.length,12);
   for(const v of vars){await page.selectOption('#variant',v);assert.equal(await page.evaluate(()=>selected.id),v);assert(!(await page.textContent('#holdout')).includes('NaN'));}
   await page.selectOption('#variant','fitted');
   for(const frame of await page.evaluate(()=>[Number(document.getElementById('seek').min),current.segment.start.frame,current.segment.end.frame,Number(document.getElementById('seek').max)])){
    await page.locator('#seek').evaluate((e,f)=>{e.value=f;e.dispatchEvent(new Event('input'));},frame);
    await page.waitForFunction(f=>document.getElementById('video-canvas').dataset.frame===String(f),frame);
   }
   await page.click('#previous');
   await page.waitForFunction(()=>document.getElementById('video-canvas').dataset.frame===String(Number(document.getElementById('seek').max)-1));
   for(const view of ['xy','xz','3d'])await page.selectOption('#view',view);
   await page.click('#events button:first-child');await page.click('#play');
   await page.waitForFunction(()=>Number(document.getElementById('seek').value)>current.segment.start.frame+2);await page.click('#play');
   await page.locator('details').evaluate(e=>e.open=true);
   await page.click('#load-video');await page.waitForFunction(()=>document.getElementById('original').readyState>=2);
   await page.evaluate(async()=>{const v=document.getElementById('original');v.muted=true;await v.play();});
   await page.waitForFunction(()=>document.getElementById('original').currentTime>.15);
   await page.evaluate(()=>document.getElementById('original').pause());
   await page.fill('#segment-notes',`隔离测试 ${id}`);await page.selectOption('#segment-decision','needs_changes');
   checked.push({id,variants:vars.length,frames:true,videoPlayed:true});
  }
  await page.selectOption('#decision','needs_changes');await page.fill('#notes','隔离测试意见');await page.click('#save');
  await page.waitForFunction(()=>document.getElementById('status').textContent==='已保存到远程');
  await page.reload();await page.waitForFunction(()=>!!selected&&!document.getElementById('save').disabled);
  assert.equal(await page.inputValue('#decision'),'needs_changes');
  for(const id of ids){await page.selectOption('#segment',id);assert.equal(await page.inputValue('#segment-notes'),`隔离测试 ${id}`);}
  await page.selectOption('#segment',ids[0]);await page.click('#events button:first-child');
  await page.waitForFunction(()=>document.getElementById('video-canvas').dataset.segment===current.segment.id);
  await page.screenshot({path:path.join(root,'desktop.png'),fullPage:true});
  await page.route('**/api/vnl-ball-test/approval',route=>route.request().method()==='POST'?route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({error:'模拟断线'})}):route.continue());
  await page.fill('#segment-notes','断线后保留的意见');await page.click('#save');
  await page.waitForFunction(()=>document.getElementById('status').textContent.includes('保存失败'));
  assert.equal(await page.inputValue('#segment-notes'),'断线后保留的意见');
  await page.setViewportSize({width:390,height:844});
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));
  await page.screenshot({path:path.join(root,'mobile.png'),fullPage:true});
  assert.deepEqual(errors,[]);
  const result={checked,savedAndReloaded:true,failedSaveRetainsEdits:true,mobileNoOverflow:true,errors};
  fs.writeFileSync(path.join(root,'browser-validation.json'),JSON.stringify(result,null,2));
  console.log(JSON.stringify(result));
 }finally{if(browser)await browser.close();server.kill();fs.closeSync(log);}
})().catch(e=>{console.error(e);process.exitCode=1;});
