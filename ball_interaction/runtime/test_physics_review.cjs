// 仅写隔离副本；正式实验的人工决定保持 pending。
const {chromium}=require(process.argv[2]);
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const [executablePath,url,out,profile]=process.argv.slice(3);
(async()=>{
  assert(url.includes('/r/ball-physics-test/'));
  const browser=await chromium.launchPersistentContext(profile,{
    executablePath,headless:true,args:['--no-sandbox','--disable-dev-shm-usage'],
    viewport:{width:1500,height:1100}});
  const page=await browser.newPage(),errors=[],checked=[];
  page.on('pageerror',e=>errors.push(String(e)));
  async function ready(id,fps){await page.waitForFunction(([id,fps])=>bundle?.case.id===id&&Math.abs(bundle.fps-fps)<.001&&selected?.case===id,[id,fps]);}
  try{
    await page.goto(url);await page.waitForFunction(()=>!document.getElementById('save').disabled&&!!selected);
    const ids=await page.locator('#case option').evaluateAll(nodes=>nodes.map(x=>x.value));
    assert.equal(ids.length,11);
    for(const id of ids){
      await page.selectOption('#case',id);
      for(const fps of ['0','1']){
        await page.selectOption('#fps',fps);await ready(id,fps==='0'?25:30000/1001);
        const families=await page.locator('#family option').evaluateAll(nodes=>nodes.map(x=>x.value));
        for(const family of families){
          await page.selectOption('#family',family);await page.click('#worst');
          assert(await page.evaluate(()=>selected.metrics.rmse_m===Math.max(...bundle.runs.filter(r=>r.family===selected.family).map(r=>r.metrics.rmse_m))));
          assert(!(await page.textContent('#rmse')).includes('NaN'));
        }
        checked.push({id,fps,families});
      }
    }
    await page.selectOption('#case','set_spike');await page.selectOption('#fps','0');await ready('set_spike',25);
    await page.click('#worst');
    for(const view of ['xy','xz','yz','3d'])await page.selectOption('#view',view);
    const box=await page.locator('#scene').boundingBox();
    await page.mouse.move(box.x+100,box.y+100);await page.mouse.down();
    await page.mouse.move(box.x+200,box.y+100);await page.mouse.up();
    assert.notEqual(await page.inputValue('#rotation'),'35');
    await page.click('#play');await page.waitForFunction(()=>Number(document.getElementById('time').value)>.1);await page.click('#pause');
    await page.locator('#time').evaluate(el=>{el.value=.75;el.dispatchEvent(new Event('input'));});
    await page.screenshot({path:path.join(out,'desktop.png'),fullPage:true});
    await page.fill('#case-notes','隔离测试：漏触球时中间轨迹偏离');
    await page.selectOption('#case','short_pass');await ready('short_pass',25);
    await page.fill('#case-notes','隔离测试：短传');
    await page.selectOption('#decision','needs_revision');await page.fill('#notes','隔离测试意见');
    await page.click('#save');await page.waitForFunction(()=>document.getElementById('status').textContent==='已保存到远程');
    await page.reload();await page.waitForFunction(()=>!document.getElementById('save').disabled&&!!selected);
    assert.equal(await page.inputValue('#decision'),'needs_revision');
    assert.equal(await page.inputValue('#case-notes'),'隔离测试：短传');
    await page.selectOption('#case','set_spike');await ready('set_spike',25);
    assert.equal(await page.inputValue('#case-notes'),'隔离测试：漏触球时中间轨迹偏离');
    await page.route('**/api/ball-physics-test/approval',route=>route.request().method()==='POST'?route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({error:'隔离测试断线'})}):route.continue());
    await page.fill('#case-notes','断线后仍保留');await page.click('#save');
    await page.waitForFunction(()=>document.getElementById('status').textContent.includes('保存失败'));
    assert.equal(await page.inputValue('#case-notes'),'断线后仍保留');
    await page.setViewportSize({width:390,height:844});
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));
    await page.screenshot({path:path.join(out,'mobile.png'),fullPage:true});
    assert.deepEqual(errors,[]);
    fs.writeFileSync(path.join(out,'browser-validation.json'),JSON.stringify({checked,savedAndReloaded:true,failedSaveRetainsEdits:true,mobileNoOverflow:true,errors},null,2));
    console.log(JSON.stringify({scenes:checked.length,savedAndReloaded:true,failedSaveRetainsEdits:true,mobileNoOverflow:true,errors}));
  }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exit(1);});
