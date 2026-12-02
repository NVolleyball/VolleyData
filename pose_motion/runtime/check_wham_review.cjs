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
    const ids=process.env.WHAM_REVIEW_IDS?.split(',')||['wham-img9732-local','wham-img9732-global','wham-drone-local','wham-drone-global'];
    for(const id of ids){
      const page=await browser.newPage();const errors=[];
      page.on('pageerror',e=>errors.push(String(e)));
      await page.goto(`${base}/r/${id}/review/index.html`);
      await page.waitForFunction(()=>document.getElementById('save-status').textContent.includes('已连接远程'));
      await page.waitForFunction(()=>[...document.querySelectorAll('#src,#out')].every(v=>v.readyState>=2));
      await page.click('#play');
      await page.waitForFunction(()=>[...document.querySelectorAll('#src,#out')].every(v=>v.currentTime>0.5));
      await page.click('#play');
      const fps=await page.locator('#seek').evaluate(el=>Number(el.dataset.fps));
      const frame=Math.min(220,Number(await page.locator('#seek').getAttribute('max'))-2);
      await page.locator('#seek').evaluate((el,f)=>{el.value=f;el.dispatchEvent(new Event('input'));},frame);
      await page.waitForFunction(t=>[...document.querySelectorAll('#src,#out')].every(v=>!v.seeking&&Math.abs(v.currentTime-t)<0.02),frame/fps);
      await page.click('#next');
      await page.waitForFunction(t=>[...document.querySelectorAll('#src,#out')].every(v=>!v.seeking&&Math.abs(v.currentTime-t)<0.02),(frame+1)/fps);
      assert.equal(await page.textContent('#frame'),String(frame+1));
      await page.click('#previous');
      await page.waitForFunction(t=>[...document.querySelectorAll('#src,#out')].every(v=>!v.seeking&&Math.abs(v.currentTime-t)<0.02),frame/fps);
      assert.equal(await page.textContent('#frame'),String(frame));
      const images=await page.locator('img').evaluateAll(async ns=>await Promise.all(ns.map(async n=>(await fetch(n.src)).status)));
      assert(images.every(s=>s===200));
      const jumpButtons=page.locator('button[onclick^="locate("]');
      for(let j=0;j<await jumpButtons.count();j++){
        const button=jumpButtons.nth(j);
        const target=Number((await button.getAttribute('onclick')).match(/\d+/)[0]);
        await button.click();
        await page.waitForFunction(t=>[...document.querySelectorAll('video')].every(v=>!v.seeking&&Math.abs(v.currentTime-t)<0.02),target/fps);
      }
      const diagnostic=page.locator('video:not(#src):not(#out)');
      if(await diagnostic.count()){
        await diagnostic.evaluate(async v=>{v.currentTime=1;await v.play()});
        await page.waitForFunction(()=>document.querySelector('video:not(#src):not(#out)').currentTime>1.3);
        await diagnostic.evaluate(v=>v.pause());
      }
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
      await page.setViewportSize({width:390,height:844});
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));
      await page.setViewportSize({width:1440,height:1100});
      results.push({id,fps,playback:true,seek:true,frameStep:true,jumpButtons:await jumpButtons.count(),saveReload:true,images:images.length,mobileNoOverflow:true,errors});
      await page.close();
    }
    fs.writeFileSync(path.join(output,'browser-results.json'),JSON.stringify(results,null,2));
    console.log(JSON.stringify(results));
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
