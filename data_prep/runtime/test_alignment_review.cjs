// 仅在隔离副本上运行；参数：Playwright 模块、Chrome、URL、输出目录。
const {chromium}=require(process.argv[2]);
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const [executablePath,url,run]=process.argv.slice(3);
(async()=>{
  assert(url.includes('vis-mapping-test'),'禁止对正式审批运行自动写入测试');
  const browser=await chromium.launchPersistentContext(path.join(run,'browser-profile'),{
    executablePath,headless:true,args:['--no-sandbox','--disable-dev-shm-usage'],
    viewport:{width:1500,height:1100},downloadsPath:run});
  const page=await browser.newPage(),errors=[],results=[];
  page.on('pageerror',e=>errors.push(String(e)));
  async function ready(){await page.waitForFunction(()=>document.getElementById('video').readyState>=2);}
  async function checkJump(selector){
    const el=page.locator(selector).first(),target=Number(await el.getAttribute('data-seek'));
    await el.click();
    await page.waitForFunction(t=>{const v=document.getElementById('video');return !v.seeking&&v.readyState>=2&&Math.abs(v.currentTime-(t-2))<1.5;},target);
    await page.evaluate(()=>document.getElementById('video').pause());
  }
  try{
    await page.goto(url);await page.waitForFunction(()=>document.getElementById('save-status').textContent.includes('已连接远程'));
    for(const id of ['16121','18949']){
      await page.selectOption('#match',id);await ready();
      await page.selectOption('#set','2');assert(await page.locator('.rally').count()>0);
      assert((await page.locator('.rally').allTextContents()).every(t=>t.includes('第 2 局')));
      await page.selectOption('#set','');await page.selectOption('#anchor','test');assert.equal(await page.locator('.rally').count(),id==='16121'?4:3);
      await page.selectOption('#anchor','');
      await page.locator('.rally').first().click();await ready();
      await page.fill('#lead','0');
      const start=id==='16121'?621.4:667.4;
      await page.evaluate(t=>{const v=document.getElementById('video');v.currentTime=t;},start);
      await page.waitForFunction(()=>!document.getElementById('video').seeking);
      await page.evaluate(()=>document.getElementById('video').play());
      await page.waitForFunction(t=>document.getElementById('video').currentTime>t+.7,start);
      await page.evaluate(()=>document.getElementById('video').pause());
      assert((await page.locator('#live').textContent()).includes('回合 1'));
      assert(await page.locator('.rally.current').count()===1);
      await page.fill('#lead','2');await checkJump('#detail .actions [data-seek]');
      await checkJump('#detail .axes [data-seek]');await checkJump('#plot [data-seek]');
      await page.selectOption('#plot-mode','offset');assert.equal(await page.locator('#plot polyline').count(),id==='16121'?8:6);
      await page.selectOption('#plot-mode','residual');
      let pictures=0,pages=0;
      do{
        await page.evaluate(()=>document.querySelectorAll('#gallery img').forEach(x=>x.loading='eager'));
        await page.waitForFunction(()=>[...document.querySelectorAll('#gallery img')].every(x=>x.complete&&x.naturalWidth>0));
        pictures+=await page.locator('#gallery img').count();pages++;
        if(await page.locator('#gallery-next').isDisabled())break;
        await page.click('#gallery-next');
      }while(pages<20);
      await page.selectOption('#gallery-kind','serve');await checkJump('#gallery [data-seek]');
      await page.selectOption('#gallery-kind','all');
      results.push({match:id,pictures,pages,video:await page.evaluate(()=>({width:document.getElementById('video').videoWidth,time:document.getElementById('video').currentTime}))});
    }
    await page.selectOption('#match','16121');await ready();
    await page.selectOption('#decision','needs_work');await page.fill('#note','隔离浏览器测试：不代表人工验收');
    await page.fill('#item-note','测试修订，原实验标签不变');
    await page.route('**/api/*/approval',route=>route.request().method()==='POST'?route.abort():route.continue());
    await page.click('#save');await page.waitForFunction(()=>document.getElementById('save-status').textContent.includes('保存失败'));
    assert.equal(await page.inputValue('#note'),'隔离浏览器测试：不代表人工验收');
    await page.unroute('**/api/*/approval');await page.click('#save');
    await page.waitForFunction(()=>document.getElementById('save-status').textContent.includes('已保存到远程'));
    await page.reload();await page.waitForFunction(()=>document.getElementById('save-status').textContent.includes('已连接远程'));
    assert.equal(await page.inputValue('#decision'),'needs_work');assert.equal(await page.inputValue('#note'),'隔离浏览器测试：不代表人工验收');
    assert.equal(await page.inputValue('#item-note'),'测试修订，原实验标签不变');
    await page.evaluate(()=>window.scrollTo(0,0));
    await page.screenshot({path:path.join(run,'browser-check.png'),fullPage:false});
    await page.setViewportSize({width:390,height:844});
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1));
    await page.screenshot({path:path.join(run,'mobile-check.png'),fullPage:false});
    assert.deepEqual(errors,[]);
    fs.writeFileSync(path.join(run,'browser-results.json'),JSON.stringify({results,savedAndReloaded:true,failedSaveRetainsEdits:true,mobileNoOverflow:true,errors},null,2));
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
