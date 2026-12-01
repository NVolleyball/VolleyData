'use strict';
const $ = id => document.getElementById(id);
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt = value => Number.isFinite(value) ? value.toFixed(3) : '—';
const mid = a => (a.lo + a.hi) / 2;
const labels = {score_gap_recovered:'比分缺口已补读',score_bracket_wide:'计分区间过宽',no_v1_score_transition:'无原 v1 计分区间',visible_score_correction:'画面改分',lineup_warning:'阵容告警',contact_uncertain:'触球/对应不确定'};
const skillName = {Serve:'发球',Reception:'一传',Set:'传球',Spike:'进攻',Block:'拦网',Dig:'防守'};
let data, match, selected, galleryPage=0, doc={status:'pending',note:'',items:{}}, dirty=false, loaded=false;
let currentKey='', liveRally=null;
function option(value,text){return `<option value="${esc(value)}">${esc(text)}</option>`;}
function options(id,values){$(id).innerHTML=option('','全部')+values.map(x=>option(x,x)).join('');}
function jumpButton(t,text,key=''){return `<button data-seek="${t}" data-key="${esc(key)}">${esc(text)}</button>`;}
function markDirty(){dirty=true;$('save-status').textContent='有未保存修改；请显式保存到远程。';}
function selectItem(key){currentKey=key;$('item-id').value=key;$('item-note').value=doc.items[key]||'';}
async function seek(t,key=''){
  if(key)selectItem(key);
  const v=$('video');
  if(v.readyState===0){$('video-error').textContent='视频元数据尚未就绪，请稍后重试。';return;}
  v.currentTime=Math.min(v.duration,Math.max(0,t-Math.max(0,Number($('lead').value)||0)));
  $('workspace').scrollIntoView({block:'start'});
  try{await v.play();$('video-error').textContent='';}catch(e){$('video-error').textContent='跳转已定位，请点击视频播放：'+e.message;}
}
window.seek=seek;
function renderDetail(r){
  selected=r; const a=r.official_action_timeline, rt=r.official_rally_timeline, v=r.video_pts;
  $('detail').innerHTML=`<h3>第 ${r.set} 局 · 回合 ${r.rally}　${match.teams.join(' / ')} ${r.score_before.join(':')} → ${r.score_after.join(':')}</h3>
  <div class="axes"><p><b>视频 PTS 观察</b>　发球 ${v.serve?jumpButton(mid(v.serve),`${fmt(v.serve.lo)}–${fmt(v.serve.hi)} 秒`,`${match.id}/serve/${r.rally}`):'未标注'}　${v.score_changes.map(t=>jumpButton(mid(t),`计分 ${fmt(t.lo)}–${fmt(t.hi)}`,`${match.id}/score/${r.rally}`)).join(' ')}</p>
  <p><b>官方 Rally 映射</b>　原始 ${fmt(rt.start_seconds)}–${fmt(rt.end_seconds)} → ${jumpButton(rt.mapped_start_seconds,fmt(rt.mapped_start_seconds))}–${jumpButton(rt.mapped_end_seconds,fmt(rt.mapped_end_seconds))} 秒；起止不等于物理触球边界</p>
  <p><b>官方 Action 映射</b>　${esc(a.model)}；动作预测与视觉区间分列</p></div>
  <p class="warn">${r.anomalies.map(t=>labels[t]||t).join('；')||'未列特定异常；不代表逐帧已验收'}</p>
  <div class="table-scroll"><table class="actions"><thead><tr><th>动作 / 球员</th><th>官方秒</th><th>映射秒</th><th>视觉区间 / 状态</th></tr></thead><tbody>${a.actions.map(x=>`<tr data-ordinal="${x.ordinal}"><td>${x.ordinal}. ${esc(skillName[x.skill]||x.skill)} ${esc(x.team)} #${esc(x.shirt)} ${esc(x.name)}${x.raw.Note?' [评价 '+esc(x.raw.Note)+']':''}</td><td>${fmt(x.official_action_seconds)}</td><td>${jumpButton(x.mapped_video_seconds,fmt(x.mapped_video_seconds),`${match.id}/action/${r.rally}/${x.ordinal}`)}</td><td>${x.visual_pts?jumpButton(mid(x.visual_pts),`${fmt(x.visual_pts.lo)}–${fmt(x.visual_pts.hi)}`,`${match.id}/contact/${r.rally}/${x.ordinal}`)+' '+esc(x.visual_pts.status):'未观测（推断）'}</td></tr>`).join('')}</tbody></table></div>
  <details><summary>官方阵容、其他事件与原始字段</summary><pre>${esc(JSON.stringify({lineups:r.lineups,other_events:r.other_events,raw:r.raw},null,2))}</pre></details>`;
  document.querySelectorAll('.rally').forEach(el=>el.classList.toggle('selected',Number(el.dataset.rally)===r.rally));
}
function filterRallies(){
  const set=$('set').value, player=$('player').value, skill=$('skill').value, rating=$('rating').value, anchor=$('anchor').value, anomaly=$('anomaly').value;
  const rows=match.rallies.filter(r=>(!set||r.set===Number(set))&&(!anomaly||r.anomalies.includes(anomaly))&&
    (!anchor||(anchor==='serve'&&r.video_pts.serve)||(anchor==='test'&&r.video_pts.serve?.split==='test')||(anchor==='contacts'&&r.video_pts.contacts))&&
    r.official_action_timeline.actions.some(a=>(!player||`${a.team} #${a.shirt} ${a.name}`===player)&&(!skill||a.skill===skill)&&(!rating||(a.raw.Note||'无评价')===rating)));
  $('count').textContent=`当前 ${rows.length} / ${match.rallies.length} 回合；筛选只影响列表，播放联动仍使用全场。`;
  $('rallies').innerHTML=rows.map(r=>`<button class="rally${selected?.rally===r.rally?' selected':''}" data-rally="${r.rally}">第 ${r.set} 局　#${r.rally}　${r.score_before.join(':')} → ${r.score_after.join(':')}${r.video_pts.serve?'<span class="badge">发球 '+r.video_pts.serve.split+'</span>':''}<small>${r.anomalies.map(t=>labels[t]||t).join(' / ')||'官方记录映射'}　${fmt(r.official_action_timeline.actions[0].mapped_video_seconds)} 秒</small></button>`).join('');
}
function updateLive(){
  const t=$('video').currentTime;
  // 只在候选动作窗口至计分边界内称为当前回合，局间不沿用前一回合。
  const r=match.rallies.find(r=>t>=r.official_action_timeline.actions[0].mapped_video_seconds-1 && t<=Math.max(r.official_rally_timeline.mapped_end_seconds,r.official_action_timeline.actions.at(-1).mapped_video_seconds)+2);
  const prev=[...match.rallies].reverse().find(r=>r.official_rally_timeline.mapped_end_seconds<t);
  let text=`视频 PTS ${fmt(t)} 秒　`;
  if(r){
    const change=r.video_pts.score_changes[0];
    let score=change?(t<change.lo?r.score_before:t>change.hi?r.score_after:null):(t<r.official_rally_timeline.mapped_end_seconds?r.score_before:r.score_after);
    text+=`第 ${r.set} 局 / 回合 ${r.rally}　${match.teams.join(' / ')} ${score?score.join(':'):'计分变化区间内，前后比分待定'}${change?'（视觉区间辅助）':'（模型推断）'}`;
    if($('follow').checked && selected?.rally!==r.rally)renderDetail(r);
  }else{text+='候选回合窗口之外（准备、局间或回放）'+(prev?`；上一官方终分：第 ${prev.set} 局 ${prev.score_after.join(':')}`:'');}
  if(match.id==='18949'&&t>=3241&&t<=3274)text+='　⚠ 画面临时 13:10，随后更正为官方 12:11';
  $('live').textContent=text;liveRally=r?.rally??null;
  document.querySelectorAll('.rally').forEach(el=>el.classList.toggle('current',Number(el.dataset.rally)===liveRally));
  if(selected){
    const actions=selected.official_action_timeline.actions;
    const nearest=actions.reduce((a,b)=>Math.abs(b.mapped_video_seconds-t)<Math.abs(a.mapped_video_seconds-t)?b:a);
    document.querySelectorAll('[data-ordinal]').forEach(el=>el.classList.toggle('active',Number(el.dataset.ordinal)===nearest.ordinal&&Math.abs(nearest.mapped_video_seconds-t)<1.5));
  }
}
function metricTable(result,title){return `<h3>${esc(title)}</h3><div class="table-scroll"><table class="metrics"><thead><tr><th>时钟 / 模型</th><th>训练 / 留出 n</th><th>留出区间 MAE (s)</th><th>中点绝对误差 median / p90 (s)</th><th>区间命中率</th></tr></thead><tbody>${Object.entries(result.models).map(([key,x])=>`<tr class="${key==='first_action/'+result.selected_model?'chosen':''}"><td>${esc(key)}${key==='first_action/'+result.selected_model?'（训练规则选择）':''}</td><td>${x.train.n} / ${x.test.n}</td><td>${fmt(x.test.interval_distance_mae)}</td><td>${fmt(x.test.midpoint_abs_median)} / ${fmt(x.test.midpoint_abs_p90)}</td><td>${(100*x.test.interval_hit_rate).toFixed(1)}%</td></tr>`).join('')}</tbody></table></div>`;}
function renderMetrics(){
  const cov=match.coverage;
  const breaks=match.rallies.filter((r,i)=>i&&r.set!==match.rallies[i-1].set).map(r=>{
    const previous=match.rallies[r.rally-2],end=previous.video_pts.score_changes.at(-1),start=r.video_pts.serve;
    return end&&start?`${previous.set}→${r.set} 局：${jumpButton(end.hi+10,'查看局间')}（末次计分观测 ${fmt(end.hi)} 秒 / 下一局发球 ${fmt(mid(start))} 秒）`:'';
  }).join('；');
  $('coverage').innerHTML=`<p><b>同场核验</b> ${match.id==='16121'?'2023 女排八强 USA–JPN，3:1；各局 25:23 / 25:21 / 18:25 / 25:18':'2024 男排八强 JPN–CAN，3:0；各局 26:24 / 25:18 / 26:24'}。先导的完整赛果板与官方对应，两场共 5 个局间保留休息及转播内容；不能据抽样排除微剪辑。</p><p>${breaks}</p><p><b>比分覆盖</b> 原 v1：${cov.baseline}/${cov.total}；补读并集：${cov.audit_union}/${cov.total}。找回回合：${cov.recovered.join('、')}。${esc(cov.note)}。</p><p><a href="../mapping/${match.id}_aligned_rallies.json">下载完整三时间轴映射 JSON</a>　<a href="../mapping/gap_audit.json">缺口核查清单</a></p>`;
  $('metrics').innerHTML=metricTable(data.baseline.find(x=>x.match===match.id),'vis_mapping_v1：画面计分变化（冻结）')+metricTable(data.serves.find(x=>x.match===match.id),'serve_anchor_v1：发球触球夹帧（每局首末拟合，中间留出）');
  const diag=data.diagnostics.find(x=>x.match===match.id);
  $('clock-summary').innerHTML=`<h3>分局偏移分布：p10 / 中位数 / p90（秒）</h3><div class="table-scroll"><table class="metrics"><tr><th>局</th><th>n</th><th>rally_end 偏移</th><th>last_action 偏移</th><th>官方 RallyEnd − lastAction</th></tr>${diag.sets.map(s=>`<tr><td>${s.set}</td><td>${s.stats.rally_offset.n}</td>${['rally_offset','action_offset','official_clock_gap'].map(k=>`<td>${['p10','median','p90'].map(q=>fmt(s.stats[k][q])).join(' / ')}</td>`).join('')}</tr>`).join('')}</table></div><p>${match.id==='18949'?'第 2→3 局 last_action 偏移中位数约增加 3.75 秒，rally_end 约变化 −0.33 秒；官方两时钟内部差也增大。支持优先解释为官方时钟/记录语义变化，不能仅凭这一现象判定录像剪辑。':'各局 rally_end 偏移整体接近；局间休息与转播内容已在先导中确认保留。'}</p><p>多触球诊断：两场合计 ${data.contact_results.rallies} 回合、${data.contact_results.total_actions} 条官方动作。${data.contact_results.clear_nonserve.n} 个清晰非发球样本，官方减视觉相对时间 median=${fmt(data.contact_results.clear_nonserve.median)} 秒；其余不确定项单列，不能外推全场。</p><details><summary>局内每 10 个有效计分区间的局部中位数与局间变化</summary><pre>${esc(JSON.stringify({sets:diag.sets.map(s=>({set:s.set,blocks:s.blocks})),shifts:diag.set_median_shifts},null,2))}</pre></details>`;
  $('protocols').textContent=JSON.stringify(data.protocols,null,2);plot();
}
function plot(){
  const d=data.diagnostics.find(x=>x.match===match.id),mode=$('plot-mode').value,svg=$('plot');
  let html='';const colors=['#086b9b','#b74a20'];
  ['rally','action'].forEach((clock,ci)=>{
    const key=clock+'_'+mode,ys=d.points.map(q=>q[key]);
    const min=Math.floor(Math.min(...ys))-1,max=Math.ceil(Math.max(...ys))+1,top=30+ci*205,h=145;
    const X=r=>65+(r-1)/(match.rallies.length-1)*1000,Y=y=>top+h-(y-min)/(max-min)*h;
    html+=`<text x="65" y="${top-10}">${ci?'last_action':'rally_end'} ${mode==='residual'?'残差':'偏移'}（秒）</text>`;
    for(let i=0;i<5;i++){const value=min+(max-min)*i/4,y=Y(value);html+=`<line x1="65" x2="1065" y1="${y}" y2="${y}" stroke="#d7e1e8"/><text x="4" y="${y+4}">${value.toFixed(1)}</text>`;}
    for(const r of match.rallies.filter((r,i)=>!i||r.set!==match.rallies[i-1].set)){html+=`<line x1="${X(r.rally)}" x2="${X(r.rally)}" y1="${top}" y2="${top+h}" stroke="#8aa3b7" stroke-dasharray="4 4"/><text x="${X(r.rally)+3}" y="${top+12}">第${r.set}局</text>`;}
    for(const s of d.sets){const pts=d.points.filter(q=>q.set===s.set&&q.usable);html+=`<polyline fill="none" stroke="${colors[ci]}" stroke-opacity=".45" points="${pts.map(q=>`${X(q.rally)},${Y(q[key])}`).join(' ')}"/>`;}
    for(const q of d.points){const x=X(q.rally),y=Y(q[key]),r=match.rallies[q.rally-1],title=`回合 ${q.rally} / 局 ${q.set} / ${q.split} / ${fmt(q[key])}秒 / 区间 ${fmt(q.lo)}–${fmt(q.hi)}`;
      html+=`<g class="point" tabindex="0" role="button" aria-label="${esc(title)}" data-seek="${q.video_midpoint}" data-key="${match.id}/score/${q.rally}"><title>${esc(title)}</title><circle cx="${x}" cy="${y}" r="7" fill="transparent"/>${q.usable?`<circle cx="${x}" cy="${y}" r="${q.split==='test'?4:2.5}" fill="${q.split==='test'?'white':colors[ci]}" stroke="${colors[ci]}"/>`:`<path d="M${x-3},${y-3}l6,6m-6,0l6,-6" stroke="#777"/>`}${r.anomalies.length?`<circle cx="${x}" cy="${y}" r="6" fill="none" stroke="#b93932"/>`:''}</g>`;}
    [1,Math.round(match.rallies.length/2),match.rallies.length].forEach(n=>html+=`<text x="${X(n)}" y="${top+h+20}">${n}</text>`);
  });svg.innerHTML=html;
}
function galleryItems(){
  let items=[];const add=(kind,key,rally,lo,hi,images,title,note)=>items.push({kind,key,rally,lo,hi,images,title,note});
  for(const a of data.anchors.filter(x=>x.match===match.id))add('serve',`${match.id}/serve/${a.rally}`,a.rally,a.lo,a.hi,a.images,`发球 #${a.rally} · 第 ${a.set} 局 · ${a.split}`,a.note);
  for(const c of data.contacts.filter(x=>x.match===match.id))for(const a of c.actions)add('contact',`${match.id}/contact/${c.rally}/${a.ordinal}`,c.rally,a.lo,a.hi,a.images,`回合 ${c.rally} / ${a.ordinal} ${skillName[a.skill]||a.skill}`,`${a.status}：${a.note}。官方−视觉相对时间 ${fmt(a.official_minus_visual_relative_midpoint)} 秒${a.metric_included?'（计入诊断）':'（不计入非发球误差）'}`);
  for(const g of data.gaps.filter(x=>x.match===match.id))add('gap',`${match.id}/gap/${g.rally}`,g.rally,g.lo,g.hi,g.images,`比分缺口 #${g.rally}`,`${g.visual_teams.join('/')} ${g.visual_before.join(':')} → ${g.visual_after.join(':')}；${g.category}。${g.limitation}`);
  for(const [i,r] of data.anomalies.rejected_frames.entries())if(r.match===match.id)add('rejected',`${match.id}/rejected/${i}`,null,r.video_seconds,r.video_seconds,[r.image],`原拒帧 ${r.frame}`,`${r.original_reason} → ${r.audit_category}；视觉 ${r.visual_teams.join('/')} ${r.visual_points.join(':')}；允许比分关联：${r.association_allowed}。${r.note}`);
  if(match.id==='18949'){
    add('exception','18949/exception/73',73,3241,3274,['review/evidence/correction_18949/00008.jpg','review/evidence/correction_18949/00019.jpg'],'回合 73：13:10 → 12:11','真实画面判分更正；两张单调序列拒帧不能当作普通 OCR 错误；回放/裁判后更正，具体判罚类型未确定。');
    add('exception','18949/exception/35',35,1676.4,1676.8,['review/evidence/contact_18949_35/00018.jpg','review/evidence/contact_18949_35/00020.jpg'],'回合 35：一传 Yamauchi #6 阵容告警','源告警在动作 2：一传记为 Yamauchi #6，但不在六人 lineup。画面为白衣自由人接发，具体号码待人工确认。动作 4 是 Miyaura #4，属于阵容，不能混淆。');
    add('exception','18949/exception/serve1',1,665.72,667.52,['review/evidence/serve_18949_1_fine/00006.jpg','review/evidence/serve_18949_1_corrected/00006.jpg'],'首回合旧发球锚点已纠正','旧窗是发球准备；真正击球在 667.28–667.52 秒。旧标签与旧评测保留于 mapping/*superseded_pre_contact_audit.json，不与现态混拼。');
  }
  return items;
}
function renderGallery(){
  const kind=$('gallery-kind').value,items=galleryItems().filter(x=>kind==='all'||x.kind===kind),size=18,pages=Math.max(1,Math.ceil(items.length/size));galleryPage=Math.min(galleryPage,pages-1);
  $('gallery-count').textContent=`${items.length} 项 · 第 ${galleryPage+1}/${pages} 页（当前比赛）`;
  $('gallery-prev').disabled=galleryPage===0;$('gallery-next').disabled=galleryPage>=pages-1;
  $('gallery').innerHTML=items.slice(galleryPage*size,(galleryPage+1)*size).map(x=>`<article class="evidence"><h3>${esc(x.title)}</h3>${jumpButton(mid(x),`${fmt(x.lo)}–${fmt(x.hi)} 秒`,x.key)} <button data-review-key="${esc(x.key)}">记录意见</button><p class="evidence-note">${esc(x.note)}</p><div class="images ${x.images.length===1?'single':''}">${x.images.map(src=>`<a href="../${esc(src)}" target="_blank" rel="noopener"><img src="../${esc(src)}" loading="lazy" alt="${esc(x.title)}的视觉证据"></a>`).join('')}</div></article>`).join('');
}
function changeMatch(){
  match=data.matches.find(m=>m.id===$('match').value);selected=null;galleryPage=0;
  $('video').src=match.video;$('video').playbackRate=Number($('speed').value);$('video-error').textContent='';
  const acts=match.rallies.flatMap(r=>r.official_action_timeline.actions);
  options('set',[...new Set(match.rallies.map(r=>r.set))]);options('player',[...new Set(acts.map(a=>`${a.team} #${a.shirt} ${a.name}`))].sort());options('skill',[...new Set(acts.map(a=>a.skill))]);options('rating',[...new Set(acts.map(a=>a.raw.Note||'无评价'))].sort());
  $('anomaly').innerHTML=option('','全部')+[...new Set(match.rallies.flatMap(r=>r.anomalies))].map(k=>option(k,labels[k]||k)).join('');
  $('anchor').value='';filterRallies();renderDetail(match.rallies[0]);renderMetrics();renderGallery();updateLive();
  if(loaded)selectItem(`${match.id}/rally/1`);
}
document.addEventListener('click',e=>{
  const seekEl=e.target.closest('[data-seek]');if(seekEl){seek(Number(seekEl.dataset.seek),seekEl.dataset.key);return;}
  const row=e.target.closest('[data-rally]');if(row){const r=match.rallies[Number(row.dataset.rally)-1];renderDetail(r);seek(r.video_pts.serve?mid(r.video_pts.serve):r.official_action_timeline.actions[0].mapped_video_seconds,`${match.id}/rally/${r.rally}`);return;}
  const review=e.target.closest('[data-review-key]');if(review){selectItem(review.dataset.reviewKey);$('approval').scrollIntoView();}
});
document.addEventListener('keydown',e=>{if((e.key==='Enter'||e.key===' ')&&e.target.matches('g[data-seek]')){e.preventDefault();seek(Number(e.target.dataset.seek),e.target.dataset.key);}});
['set','player','skill','rating','anchor','anomaly'].forEach(id=>$(id).addEventListener('change',filterRallies));
$('match').onchange=changeMatch;$('plot-mode').onchange=plot;
$('gallery-kind').onchange=()=>{galleryPage=0;renderGallery();};$('gallery-prev').onclick=()=>{galleryPage--;renderGallery();};$('gallery-next').onclick=()=>{galleryPage++;renderGallery();};
$('video').ontimeupdate=()=>{if(match)updateLive();};$('video').onerror=()=>{$('video-error').textContent='视频加载失败：请检查 SSH 隧道、服务或浏览器编解码支持。';};
$('speed').onchange=()=>{$('video').playbackRate=Number($('speed').value);};
for(const [id,delta] of [['back',-.1],['forward',.1]])$(id).onclick=()=>{const v=$('video');v.pause();v.currentTime=Math.max(0,Math.min(v.duration,v.currentTime+delta));};
$('stamp').onclick=()=>{if(!currentKey)selectItem(`${match.id}/video`);$('item-note').value+=`\n视频 PTS ${fmt($('video').currentTime)} 秒：`;doc.items[currentKey]=$('item-note').value;markDirty();};
$('decision').onchange=()=>{doc.status=$('decision').value;doc.human_approved=doc.status==='approved';markDirty();};$('note').oninput=()=>{doc.note=$('note').value;markDirty();};$('item-note').oninput=()=>{if(!currentKey){currentKey=`${match.id}/video`;$('item-id').value=currentKey;}doc.items[currentKey]=$('item-note').value;markDirty();};
$('save').onclick=async()=>{if(!loaded)return;$('save').disabled=true;const snapshot=JSON.parse(JSON.stringify(doc));try{await VolleyReview.save(snapshot);dirty=JSON.stringify(doc)!==JSON.stringify(snapshot);$('save-status').textContent=dirty?'保存期间又有修改，请再次保存。':'已保存到远程；刷新后可重读。';}catch(e){$('save-status').textContent='保存失败，修改仍保留：'+e.message+'。可导出备份；版本冲突时请另开页面比对。';}finally{$('save').disabled=false;}};
$('backup').onclick=()=>{const url=URL.createObjectURL(new Blob([JSON.stringify(doc,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='vis-mapping-review-backup.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
window.onbeforeunload=e=>{if(dirty){e.preventDefault();e.returnValue='';}};
(async()=>{try{const response=await fetch('data.json');if(!response.ok)throw new Error(`HTTP ${response.status}`);data=await response.json();$('match').innerHTML=data.matches.map(m=>option(m.id,m.title)).join('');changeMatch();}catch(e){$('load-error').textContent='报告数据加载失败：'+e.message+'；请通过 HTTP 审阅服务访问。';return;}
  try{doc=await VolleyReview.load();doc.items=doc.items||{};$('decision').value=doc.status||'pending';$('note').value=doc.note||'';loaded=true;$('save').disabled=false;$('save-status').textContent='已连接远程；当前记录：'+doc.status;selectItem(`${match.id}/rally/1`);}catch(e){$('save-status').textContent='审批加载失败：'+e.message+'；保存已禁用，编辑可先导出本地备份。';}
})();
