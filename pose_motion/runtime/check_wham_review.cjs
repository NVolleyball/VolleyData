// 仅对隔离审阅副本运行；不向实际报告写入测试审批。
const {chromium}=require(process.argv[2]);
const fs=require('node:fs');
const path=require('node:path');
const assert=require('node:assert/strict');
const [executablePath,base,output,profile]=process.argv.slice(3);
(async()=>{
  const browser=await chromium.launchPersistentContext(profile,{
    executablePath,headless:true,viewport:{width:1440,height:1100},
    args:['--headless=new','--no-sandbox','--disable-dev-shm-usage']
  });
  const results=[];
  try{
    for(const id of ['wham-img9732-local','wham-img9732-global','wham-drone-local','wham-drone-global']){
      const page=await browser.newPage();const errors=[];
      page.on('pageerror',e=>errors.push(String(e)));
      await page.goto(`${base}/r/${id}/review/index.html`);
      await page.waitForFunction(()=>document.getElementById('save-status').textContent.includes('已连接远程'));
      await page.waitForFunction(()=>[...document.querySelectorAll('video')].every(v=>v.readyState>=2));
      await page.click('#play');
      await page.waitForFunction(()=>[...document.querySelectorAll('video')].every(v=>v.currentTime>0.5));
      await page.click('#play');
      const fps=await page.locator('#seek').evaluate(el=>Number(el.dataset.fps));
      await page.locator('#seek').evaluate(el=>{el.value=220;el.dispatchEvent(new Event('input'));});
      await page.waitForFunction(t=>[...document.querySelectorAll('video')].every(v=>!v.seeking&&Math.abs(v.currentTime-t)<0.02),220/fps);
      await page.click('#next');
      await page.waitForFunction(t=>[...document.querySelectorAll('video')].every(v=>!v.seeking&&Math.abs(v.currentTime-t)<0.02),221/fps);
      assert.equal(await page.textContent('#frame'),'221');
      await page.click('#previous');
      await page.waitForFunction(t=>[...document.querySelectorAll('video')].every(v=>!v.seeking&&Math.abs(v.currentTime-t)<0.02),220/fps);
      assert.equal(await page.textContent('#frame'),'220');
      await page.selectOption('#decision','rejected');
      await page.fill('#reason','隔离自动测试；不代表人工质量判断');
      await page.click('#remote-save');
      await page.waitForFunction(()=>document.getElementById('save-status').textContent.startsWith('已保存到远程'));
      await page.reload();
      await page.waitForFunction(()=>document.getElementById('save-status').textContent.includes('已连接远程'));
      assert.equal(await page.inputValue('#decision'),'rejected');
      assert.equal(await page.inputValue('#reason'),'隔离自动测试；不代表人工质量判断');
      assert.deepEqual(errors,[]);
      await page.screenshot({path:path.join(output,id+'.png'),fullPage:true});
      results.push({id,fps,playback:true,seek:true,frameStep:true,saveReload:true,errors});
      await page.close();
    }
    fs.writeFileSync(path.join(output,'browser-results.json'),JSON.stringify(results,null,2));
    console.log(JSON.stringify(results));
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
