// 隔离副本验证连续播放、逐帧对齐、四回合切换与审批保存。
const {chromium}=require(process.argv[2]);
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {spawn,execFileSync}=require('node:child_process');
const [executablePath,experiment,profile]=process.argv.slice(3);
const root=path.join(experiment,'browser-test'),site=path.join(root,'site');
fs.mkdirSync(path.join(site,'review'),{recursive:true});
for(const name of ['index.html','review-client.js','approval.json','data.json'])fs.copyFileSync(path.join(experiment,'review',name),path.join(site,'review',name));
const data=JSON.parse(fs.readFileSync(path.join(experiment,'review/data.json')));
const v4=!!data.decision_log, modes=v4?['v4_full','v4_structure_only','v3_tight']:['tight','fixed','v2'];
const files=['results.json','plan.json','annotations.json','calibration.json','clips','gate_checks.json',...(v4?['decision_log.json','comparison.json','review/visual_audit']:['evidence','v2_vs_v3_comparison.json','annotation_diff.json','visual_audit'])];
for(const name of files)if(!fs.existsSync(path.join(site,name)))fs.symlinkSync(path.join(experiment,name),path.join(site,name));
for(const c of data.clips){const cid=c.clip.id;if(!fs.existsSync(path.join(site,'review',cid)))fs.symlinkSync(path.join(experiment,'review',cid),path.join(site,'review',cid))}
const registry=path.join(root,'reports.json');execFileSync('python3',['review_tools/serve.py','--registry',registry,'register','rally-test','--root',site,'--title','隔离测试','--approval','review/approval.json']);
const port=v4?18785:18775,log=fs.openSync(path.join(root,'server.log'),'w');
const server=spawn('python3',['review_tools/serve.py','--registry',registry,'serve','--port',String(port)],{stdio:['ignore',log,log]});
(async()=>{let browser;
try{
 for(let i=0;i<60;i++){try{if((await fetch(`http://127.0.0.1:${port}/health`)).ok)break}catch{}await new Promise(r=>setTimeout(r,200))}
 browser=await chromium.launchPersistentContext(profile,{executablePath,headless:true,args:['--no-sandbox','--disable-dev-shm-usage'],viewport:{width:1480,height:1100}});
 const page=await browser.newPage(),errors=[],checked=[];page.on('pageerror',e=>errors.push(String(e)));
 await page.goto(`http://127.0.0.1:${port}/r/rally-test/review/index.html`);await page.waitForFunction(()=>!!current&&!document.getElementById('save').disabled&&presented>=0);
 assert.match(await page.textContent('#gate-summary'),/硬红线/);assert.match(await page.textContent('#residual-summary'),/全量留出/);
 const ids=await page.locator('#clip option').evaluateAll(o=>o.map(x=>x.value));assert.equal(ids.length,4);
 for(const id of ids){
  await page.selectOption('#clip',id);await page.waitForFunction(id=>document.getElementById('video-canvas').dataset.clip===id,id);
  for(const mode of modes){
    await page.selectOption('#variant',mode);
    assert.equal(await page.inputValue('#variant'),mode);
    if(v4){
      assert.equal(await page.evaluate(()=>current.variant),mode);
      assert.equal(await page.evaluate(()=>current.protocol),mode==='v3_tight'?'vnl_rally_human_linkage_v3':'vnl_rally_human_linkage_v4');
      const decisions=await page.textContent('#decision-rows');
      assert.match(decisions,mode==='v3_tight'?/历史 v3/:/候选|触球时刻|网面切分|低姿/);
    }else{
      assert.equal(await page.evaluate(()=>current.protocol),mode==='v2'?'vnl_rally_human_linkage_v2':'vnl_rally_human_linkage_v3');
      if(mode!=='v2')assert.equal(await page.evaluate(()=>current.variant),mode==='tight'?'tight_human':'fixed_human')
    }
  }
  await page.selectOption('#variant',modes[0]);
  await page.click('#end');await page.waitForFunction(()=>presented===current.events.at(-1).frame);
  await page.click('#previous');await page.waitForFunction(()=>presented===current.events.at(-1).frame-1);
  await page.click('#next');await page.waitForFunction(()=>presented===current.events.at(-1).frame);
  await page.click('#start');await page.waitForFunction(()=>presented===current.events[0].frame);
  await page.click('#play');await page.waitForFunction(()=>presented>current.events[0].frame+5);await page.click('#play');
  const events=await page.evaluate(()=>current.events.map(e=>e.frame));
  for(const f of events){await page.locator(`#events button[data-frame="${f}"]`).click();await page.waitForFunction(f=>presented===f,f);assert.equal(await page.inputValue('#seek'),String(f))}
  const mid=events[Math.floor(events.length/2)];await page.locator(`#events button[data-frame="${mid}"]`).click();await page.waitForFunction(f=>presented===f,mid);
  await page.screenshot({path:path.join(root,`${id}-desktop.png`),fullPage:true});await page.locator('.grid').screenshot({path:path.join(root,`${id}-preview.png`)});
  await page.evaluate(async()=>{v.currentTime=0;v.playbackRate=4;await v.play()});await page.waitForFunction(()=>v.paused&&presented===current.valid_frames[1],{},{timeout:20000});
  assert.equal(await page.evaluate(()=>presented),await page.evaluate(()=>current.valid_frames[1]));
  await page.selectOption('#clip-decision','needs_changes');await page.fill('#clip-notes',`隔离测试 ${id}`);
  if(id==='18949_r035'){if(v4)await page.selectOption('#variant','v3_tight');await page.evaluate(()=>seek(159));await page.waitForFunction(()=>presented===159);const markers=await page.evaluate(()=>{const canvas=document.getElementById('video-canvas'),ctx=canvas.getContext('2d'),arcs=[],texts=[],arc=ctx.arc,fill=ctx.fillText;ctx.arc=function(x,y,r,...args){if(r===12)arcs.push({dash:this.getLineDash(),x,y});return arc.call(this,x,y,r,...args)};ctx.fillText=function(text,...args){texts.push(text);return fill.call(this,text,...args)};draw(159);ctx.arc=arc;ctx.fillText=fill;return {arcs,texts,exact:JSON.parse(canvas.dataset.exactEvents),near:JSON.parse(canvas.dataset.neighborEvents)}});assert.deepEqual(markers.exact,[159]);assert.deepEqual(markers.near,[160]);assert.equal(markers.arcs.filter(x=>x.dash.length===0).length,1);assert.equal(markers.arcs.filter(x=>x.dash.length>0).length,1);assert(markers.texts.includes('f160'));await page.evaluate(()=>seek(158));await page.waitForFunction(()=>presented===158);assert.deepEqual(await page.evaluate(()=>JSON.parse(document.getElementById('video-canvas').dataset.exactEvents)),[])}
  checked.push({id,variants:modes,decisionLogChecked:v4,exactAndNeighborMarkers:id==='18949_r035',eventSeeks:events.length,continuousPlayback:true,previousNextAligned:true});
 }
 await page.selectOption('#decision','needs_changes');await page.fill('#notes','隔离测试，正式审批不变');await page.click('#save');await page.waitForFunction(()=>document.getElementById('status').textContent==='已保存到远程');
 await page.reload();await page.waitForFunction(()=>!!current&&!document.getElementById('save').disabled);assert.equal(await page.inputValue('#decision'),'needs_changes');
 for(const id of ids){await page.selectOption('#clip',id);assert.equal(await page.inputValue('#clip-notes'),`隔离测试 ${id}`)}
 await page.route('**/api/rally-test/approval',route=>route.request().method()==='POST'?route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({error:'模拟断线'})}):route.continue());await page.fill('#clip-notes','断线后保留意见');await page.click('#save');await page.waitForFunction(()=>document.getElementById('status').textContent.includes('保存失败'));assert.equal(await page.inputValue('#clip-notes'),'断线后保留意见');
 await page.setViewportSize({width:390,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));await page.screenshot({path:path.join(root,'mobile.png'),fullPage:true});assert.deepEqual(errors,[]);
 assert.equal(JSON.parse(fs.readFileSync(path.join(experiment,'review/approval.json'))).status,'pending');
 const result={checked,savedAndReloaded:true,failedSaveRetainsEdits:true,mobileNoOverflow:true,productionApprovalUntouched:true,errors};fs.writeFileSync(path.join(root,'browser-validation.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));
}finally{if(browser)await browser.close();server.kill();fs.closeSync(log)}
})().catch(e=>{console.error(e);process.exitCode=1});
