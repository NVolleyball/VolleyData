'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const [modulePath, executablePath, url, out, profile, expectedList] = process.argv.slice(2);
const {chromium} = require(modulePath);
const slug = new URL(url).pathname.split('/')[2];
assert(slug.endsWith('-test'));

(async () => {
  const browser = await chromium.launchPersistentContext(profile, {
    executablePath, headless: true, args:['--no-sandbox','--disable-dev-shm-usage'],
    viewport:{width:1440,height:960}
  });
  const page = await browser.newPage();
  const result = {clips:[], checks:{}, errors:[]};
  const pass = (name, count=1) => {result.checks[name]=(result.checks[name] || 0)+count;};
  page.on('pageerror', e => result.errors.push(String(e)));
  page.on('dialog', d => d.accept());
  const ready = () => page.waitForFunction(() => c && video.readyState>=2 && !video.seeking && !$('media').textContent);
  const waitFrame = f => page.waitForFunction(f => !video.seeking && frame===f &&
    $('mask').dataset.frame===String(f) && $('court').dataset.frame===String(f), f);
  try {
    await page.goto(url);
    await page.waitForFunction(()=>!$('save').disabled);
    await ready();
    const ids = await page.locator('#clip option').evaluateAll(options=>options.map(o=>o.value));
    assert.deepEqual(ids,expectedList.split(','));
    assert.equal(await page.locator('#triage tr').count(),ids.length);
    pass('overview_rows',ids.length);
    for (const [i,cid] of ids.entries()) {
      const row = page.locator('#triage tr').nth(i);
      await row.getByRole('button',{name:cid,exact:true}).click();
      await page.waitForFunction(cid=>c.id===cid,cid);
      await ready();
      const shot=await page.evaluate(()=>c.main_shot);
      await waitFrame(shot[0]);
      const focus = await page.evaluate(async cid=>(await (await fetch('index.json')).json()).clips.find(c=>c.id===cid).focus,cid);
      for (const target of focus) {
        await row.getByRole('button',{name:target.label,exact:true}).click();
        await waitFrame(target.frame);
        assert.equal(await page.evaluate(()=>method),target.method);
        pass('triage_shortcuts');
      }
      for (const m of ['L1','B','AB']) {
        await ready(); const time=await page.evaluate(()=>video.currentTime);
        await page.click('[data-method="'+m+'"]');
        assert.equal(await page.evaluate(()=>method),m);
        assert.equal(await page.evaluate(()=>video.currentTime),time);
        assert.equal(await page.locator('#stats tr').count(),3);
        pass('method_switches');
        const roster=await page.locator('#roster button').all();
        assert.equal(roster.length,12);
        for (const b of roster) {
          const slot=(await b.getAttribute('id')).slice(2);
          await b.click();
          assert.equal(await page.evaluate(()=>selected),slot);
          assert.match(await b.getAttribute('class'),/active/);
          pass('slot_highlights');
        }
        const u=await page.locator('#unassigned option').evaluateAll(ns=>ns.map(n=>n.value).filter(Boolean));
        if (u.length) {
          await page.selectOption('#unassigned',u[0]);
          assert.equal(await page.evaluate(()=>selected),u[0]);
          await ready(); pass('unknown_highlights');
        }
        await page.click('#main'); await waitFrame(shot[0]);
        await page.click('#next'); await waitFrame(shot[0]+1);
        await page.click('#prev'); await waitFrame(shot[0]);
        await page.click('#tail'); await waitFrame(shot[1]);
        pass('frame_controls',4);
      }
      for (const probe of await page.locator('#occluded-events button').all()) {
        const f=Number(await probe.getAttribute('data-peak'));
        await probe.click(); await waitFrame(f);
        pass('occluded_jump_seeks');
      }
      const wins=await page.evaluate(()=>c.windows);
      for (const [wi,w] of wins.entries()) {
        await page.selectOption('#window',String(wi));
        for (const [control,f] of [['before',w.before[0]??w.start],
                                   ['peak',Math.round((w.start+w.end)/2)],['after',w.after.at(-1)??w.end]]) {
          await page.click('#'+control); await waitFrame(f);
          pass('window_seeks');
        }
      }
      const maskF=await page.evaluate(()=>Number(Object.keys(c.mask_frames)[0]));
      if (Number.isFinite(maskF)) {
        await page.locator('#boxes').uncheck();
        await page.evaluate(f=>seek(f),maskF); await waitFrame(maskF);
        await page.waitForFunction(()=>$('mask').dataset.atlas===c.mask_frames[frame].atlas);
        const changed=await page.evaluate(()=>{
          const can=document.createElement('canvas');can.width=960;can.height=540;
          const ctx=can.getContext('2d');ctx.drawImage(video,0,0,960,540);
          const a=ctx.getImageData(0,0,960,540).data;
          const b=$('mask').getContext('2d').getImageData(0,0,960,540).data;
          let n=0;
          for(let k=0;k<a.length;k+=4) if (Math.abs(a[k]-b[k])+Math.abs(a[k+1]-b[k+1])+Math.abs(a[k+2]-b[k+2])>40) n++;
          return n;
        });
        assert(changed>25,'实际掩码像素不足 '+cid+' '+maskF);
        pass('pixel_overlay');
        await page.locator('#boxes').check();
      }
      for (const view of ['raw','sam','both']) {
        await page.selectOption('#mode',view);
        assert.equal(await page.locator('#raw-view').isVisible(),view!=='sam');
        assert.equal(await page.locator('#mask-view').isVisible(),view!=='raw');
        pass('media_modes');
      }
      await page.click('#main');await waitFrame(shot[0]);await page.click('#play');
      await page.waitForFunction(f=>frame>f+4 && $('court').dataset.frame===String(frame) &&
        $('mask').dataset.frame===String(frame),shot[0]);
      await page.click('#play');pass('synced_playback');
      result.clips.push({id:cid,windows:wins.length});
    }
    await page.screenshot({path:path.join(out,'desktop.png'),fullPage:true});
    await page.selectOption('#decision','needs_changes');
    await page.fill('#notes','隔离十回合写入');
    await page.click('#save');
    await page.waitForFunction(()=>$('save-state').textContent==='已保存到远程');
    await page.reload();await page.waitForFunction(()=>!$('save').disabled);
    await page.selectOption('#clip',ids.at(-1));await page.waitForFunction(id=>c.id===id,ids.at(-1));
    await ready();await page.click('[data-method="AB"]');
    assert.equal(await page.inputValue('#notes'),'隔离十回合写入');pass('approval_save_reload');
    await page.click('[data-method="B"]');assert.equal(await page.inputValue('#notes'),'');pass('approval_method_isolation');
    await page.setViewportSize({width:390,height:844});
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'窄屏溢出');
    await page.screenshot({path:path.join(out,'mobile.png'),fullPage:true});pass('mobile_layout');
    assert.deepEqual(result.errors,[]);
    result.total=Object.values(result.checks).reduce((a,b)=>a+b,0);
    fs.writeFileSync(path.join(out,'validation.json'),JSON.stringify(result,null,2));
    console.log(JSON.stringify(result));
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exit(1);});
