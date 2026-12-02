// 在隔离副本验证交互与保存，不写入正式人工审批。
const {chromium}=require(process.argv[2]);
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {spawn,execFileSync}=require('node:child_process');
const [executablePath,experiment,profile]=process.argv.slice(3);
const root=path.join(experiment,'browser-test'),site=path.join(root,'site');
fs.mkdirSync(path.join(site,'review'),{recursive:true});
for(const name of ['index.html','review-client.js','approval.json'])fs.copyFileSync(path.join(experiment,'review',name),path.join(site,'review',name));
for(const name of ['results.json','plan.json','annotations.json','ball','evidence'])if(!fs.existsSync(path.join(site,name)))fs.symlinkSync(path.join(experiment,name),path.join(site,name));
if(!fs.existsSync(path.join(site,'review','frames')))fs.symlinkSync(path.join(experiment,'review','frames'),path.join(site,'review','frames'));
const registry=path.join(root,'reports.json');
execFileSync('python3',['review_tools/serve.py','--registry',registry,'register','linkage-test','--root',site,'--title','隔离测试','--approval','review/approval.json']);
const port=18774,url=`http://127.0.0.1:${port}/r/linkage-test/review/index.html`;
const log=fs.openSync(path.join(root,'server.log'),'w');
const server=spawn('python3',['review_tools/serve.py','--registry',registry,'serve','--port',String(port)],{stdio:['ignore',log,log]});
(async()=>{let browser;
try{
 for(let i=0;i<60;i++){try{if((await fetch(`http://127.0.0.1:${port}/health`)).ok)break}catch{}await new Promise(r=>setTimeout(r,200))}
 browser=await chromium.launchPersistentContext(profile,{executablePath,headless:true,args:['--no-sandbox','--disable-dev-shm-usage'],viewport:{width:1480,height:1100}});
 const page=await browser.newPage(),errors=[],checked=[];page.on('pageerror',e=>errors.push(String(e)));
 await page.goto(url);await page.waitForFunction(()=>!!selected&&!document.getElementById('save').disabled);
 const ids=await page.locator('#segment option').evaluateAll(o=>o.map(x=>x.value));assert.equal(ids.length,2);
 for(const id of ids){
  await page.selectOption('#segment',id);await page.waitForFunction(id=>document.getElementById('video-canvas').dataset.segment===id,id);
  const variants=await page.locator('#variant option').evaluateAll(o=>o.map(x=>x.value));assert.equal(variants.length,12);
  for(const v of variants){await page.selectOption('#variant',v);assert.equal(await page.evaluate(()=>selected.id),v)}
  await page.selectOption('#variant','constrained');await page.click('#end');
  await page.waitForFunction(()=>document.getElementById('video-canvas').dataset.frame===String(current.segment.end.frame));
  await page.click('#previous');await page.waitForFunction(()=>document.getElementById('video-canvas').dataset.frame===String(current.segment.end.frame-1));
  await page.click('#start');await page.click('#play');await page.waitForFunction(()=>Number(document.getElementById('seek').value)>current.segment.start.frame+3);await page.click('#play');
  await page.click('#start');await page.waitForFunction(()=>document.getElementById('video-canvas').dataset.frame===String(current.segment.start.frame));
  await page.screenshot({path:path.join(root,`${id}-desktop.png`),fullPage:true});
  await page.locator('.grid').screenshot({path:path.join(root,`${id}-preview.png`)});
  await page.locator('#context').evaluate(e=>e.open=true);await page.click('#load-video');
  await page.waitForFunction(()=>document.getElementById('original').readyState>=2);
  const initial=await page.evaluate(()=>document.getElementById('original').currentTime);
  await page.evaluate(async()=>{const v=document.getElementById('original');v.muted=true;await v.play()});
  await page.waitForFunction(t=>document.getElementById('original').currentTime>t+.15,initial);await page.evaluate(()=>document.getElementById('original').pause());
  await page.selectOption('#segment-decision','needs_changes');await page.fill('#segment-notes',`隔离测试 ${id}`);
  checked.push({id,variants:variants.length,frameSync:true,videoPlayed:true});
 }
 await page.selectOption('#decision','needs_changes');await page.fill('#notes','隔离测试，正式审批不变');await page.click('#save');await page.waitForFunction(()=>document.getElementById('status').textContent==='已保存到远程');
 await page.reload();await page.waitForFunction(()=>!!selected&&!document.getElementById('save').disabled);assert.equal(await page.inputValue('#decision'),'needs_changes');
 for(const id of ids){await page.selectOption('#segment',id);assert.equal(await page.inputValue('#segment-notes'),`隔离测试 ${id}`)}
 await page.route('**/api/linkage-test/approval',route=>route.request().method()==='POST'?route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({error:'模拟断线'})}):route.continue());
 await page.fill('#segment-notes','断线后保留意见');await page.click('#save');await page.waitForFunction(()=>document.getElementById('status').textContent.includes('保存失败'));assert.equal(await page.inputValue('#segment-notes'),'断线后保留意见');
 await page.setViewportSize({width:390,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));await page.screenshot({path:path.join(root,'mobile.png'),fullPage:true});assert.deepEqual(errors,[]);
 const production=JSON.parse(fs.readFileSync(path.join(experiment,'review','approval.json')));assert.equal(production.status,'pending');
 const result={checked,savedAndReloaded:true,failedSaveRetainsEdits:true,mobileNoOverflow:true,productionApprovalUntouched:true,errors};fs.writeFileSync(path.join(root,'browser-validation.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));
}finally{if(browser)await browser.close();server.kill();fs.closeSync(log)}
})().catch(e=>{console.error(e);process.exitCode=1});
