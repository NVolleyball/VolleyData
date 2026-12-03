// 使用既有 Playwright 和 Chrome，可写审批严格指向隔离注册表。
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const [modulePath,executablePath,url,out,profile]=process.argv.slice(2);
const {chromium}=require(modulePath),id=new URL(url).pathname.split('/')[2];
assert(id.endsWith('-test'));
(async()=>{
  const browser=await chromium.launchPersistentContext(profile,{executablePath,headless:true,
    args:['--no-sandbox','--disable-dev-shm-usage'],viewport:{width:1540,height:1000}});
  const page=await browser.newPage(),errors=[],combinations=[];
  page.on('pageerror',e=>errors.push(String(e)));page.on('dialog',d=>d.accept());
  const ready=()=>page.waitForFunction(()=>c&&video.readyState>=2&&!video.seeking&&$('media').textContent==='');
  const current=()=>page.evaluate(()=>frame);
  async function waitFrame(f){await ready();await page.waitForFunction(f=>frame===f&&$('court').dataset.frame===String(f)&&$('mask').dataset.frame===String(f),f);}
  async function go(f){await page.evaluate(f=>seek(f),f);await waitFrame(f);}
  try{
    await page.goto(url);await page.waitForFunction(()=>!$('save').disabled);await ready();
    const ids=await page.locator('#clip option').evaluateAll(ns=>ns.map(n=>n.value));assert.equal(ids.length,2);
    assert.equal(await page.locator('#audit a').count(),6);
    for(const cid of ids){
      await page.selectOption('#clip',cid);await page.waitForFunction(cid=>c.id===cid,cid);await ready();
      for(const m of ['L1','A','B','AB']){
        const t=await page.evaluate(()=>video.currentTime);
        await page.click('[data-method="'+m+'"]');assert.equal(await page.evaluate(()=>method),m);
        assert.equal(await page.evaluate(()=>video.currentTime),t);
        assert.equal(await page.locator('#stats tr').count(),4);
        await page.click('#main');const shot=await page.evaluate(()=>c.main_shot);await waitFrame(shot[0]);
        await page.click('#next');await waitFrame(shot[0]+1);await page.click('#prev');await waitFrame(shot[0]);
        for(const target of await page.evaluate(()=>c.checks)){await page.getByRole('button',{name:'f'+target,exact:true}).click();await waitFrame(target);}
        for(const b of await page.locator('#roster button').all()){
          const slot=(await b.getAttribute('id')).slice(2);await b.click();
          assert.equal(await page.evaluate(()=>selected),slot);assert.match(await b.getAttribute('class'),/active/);await b.click();
        }
        const u=await page.locator('#unassigned option').evaluateAll(ns=>ns.map(n=>n.value).filter(Boolean));
        if(u.length){await page.selectOption('#unassigned',u[0]);assert.equal(await page.evaluate(()=>selected),u[0]);await page.selectOption('#unassigned','');}
        else assert(await page.locator('#unassigned').isDisabled());
        await page.click('#tail');await waitFrame(shot[1]);
        combinations.push({clip:cid,method:m,slots:12,unassignedChoices:u.length,frameButtons:await page.locator('#checks button').count()});
      }
      const wins=await page.evaluate(()=>c.windows);for(let i=0;i<wins.length;i++){
        const w=wins[i];await page.selectOption('#window',String(i));await page.click('#peak');await waitFrame(Math.round((w.start+w.end)/2));
        await page.click('#before');await waitFrame(w.before[0]??w.start);await page.click('#after');await waitFrame(w.after.at(-1)??w.end);
      }
      for(const [m,k,word] of [['A','partial_mapping','逐人认证'],['AB','locked_by_a','A 锁定']]){
        await page.click('[data-method="'+m+'"]');
        const checks=await page.evaluate(k=>c.windows.filter(w=>Object.keys(v.decisions[w.id]?.[k]||{}).length).map(w=>[w.start,v.decisions[w.id][k]]),k);
        for(const [f,mapping] of checks){
          await go(f);const note=await page.locator('#window-note').innerText();assert(note.includes(word));
          for(const [src,dst] of Object.entries(mapping))assert(note.includes('D'+src+'→D'+dst));
        }
      }
      const maskF=await page.evaluate(()=>Number(Object.keys(c.mask_frames)[0]));
      await go(maskF);await page.locator('#boxes').uncheck();
      await page.waitForFunction(()=>$('mask').dataset.atlas===c.mask_frames[frame].atlas);
      const different=await page.evaluate(()=>{
        const raw=document.createElement('canvas');raw.width=960;raw.height=540;const ctx=raw.getContext('2d');ctx.drawImage(video,0,0,960,540);
        const a=ctx.getImageData(0,0,960,540).data,b=$('mask').getContext('2d').getImageData(0,0,960,540).data;
        let n=0;for(let i=0;i<a.length;i+=4)if(Math.abs(a[i]-b[i])+Math.abs(a[i+1]-b[i+1])+Math.abs(a[i+2]-b[i+2])>40)n++;
        return n;
      });assert(different>50,'已加载掩码像素未实际叠加');
      for(const mode of ['raw','sam','both']){await page.selectOption('#mode',mode);assert.equal(await current(),maskF);
        assert.equal(await page.locator('#raw-view').isVisible(),mode!=='sam');assert.equal(await page.locator('#mask-view').isVisible(),mode!=='raw');}
      await page.locator('#boxes').check();await page.selectOption('#mode','sam');await page.click('#play');
      await page.waitForFunction(f=>frame>f+5&&$('court').dataset.frame===String(frame)&&$('mask').dataset.frame===String(frame),maskF);
      await page.click('#play');await page.selectOption('#mode','both');await go(0);assert((await page.locator('#frame').innerText()).includes('非主镜头'));
      await go(await page.evaluate(()=>c.frames-1));await go(cid===ids[0]?168:180);
      await page.screenshot({path:path.join(out,cid+'.png'),fullPage:true});
    }
    await page.selectOption('#decision','needs_changes');await page.fill('#notes','隔离测试意见');await page.click('#save');
    await page.waitForFunction(()=>$('save-state').textContent==='已保存到远程');await page.reload();await page.waitForFunction(()=>!$('save').disabled);
    await page.selectOption('#clip',ids[1]);await page.waitForFunction(cid=>c.id===cid,ids[1]);await ready();
    await page.click('[data-method="AB"]');assert.equal(await page.inputValue('#notes'),'隔离测试意见');
    await page.click('[data-method="B"]');assert.equal(await page.inputValue('#notes'),'');await page.click('[data-method="AB"]');
    await page.evaluate(async id=>{const endpoint='/api/'+id+'/approval',r=await fetch(endpoint).then(r=>r.json());r.document.test='隔离的并发编辑';
      const reply=await fetch(endpoint,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(r)});if(!reply.ok)throw Error('并发测试写入失败');},id);
    await page.fill('#notes','保留冲突草稿');await page.click('#save');await page.waitForFunction(()=>$('save-state').textContent.includes('保存失败'));
    assert.equal(await page.inputValue('#notes'),'保留冲突草稿');
    await page.route('**/api/'+id+'/approval',r=>r.request().method()==='POST'?r.fulfill({status:503,contentType:'application/json',body:JSON.stringify({error:'隔离断线'})}):r.continue());
    await page.fill('#notes','保留断线草稿');await page.click('#save');await page.waitForFunction(()=>$('save-state').textContent.includes('隔离断线'));
    assert.equal(await page.inputValue('#notes'),'保留断线草稿');
    await page.setViewportSize({width:390,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),JSON.stringify(await page.evaluate(()=>[...document.querySelectorAll('body *')].filter(e=>e.getBoundingClientRect().right>innerWidth+1).slice(0,20).map(e=>[e.tagName,e.id,e.className,e.getBoundingClientRect().right]))));
    await page.screenshot({path:path.join(out,'mobile.png'),fullPage:true});assert.deepEqual(errors,[]);
    const result={combinations,maskPixels:true,sameFrameAcrossViews:true,allConflictWindowJumps:true,isolatedApproveReload:true,
      revisionConflictPreservesDraft:true,offlinePreservesDraft:true,mobileNoOverflow:true,errors};
    fs.writeFileSync(path.join(out,'validation.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
