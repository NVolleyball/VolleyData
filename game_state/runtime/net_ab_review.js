'use strict';
const $ = id => document.getElementById(id);
const video = $('video');
const methods = document.body.dataset.methods?.split(' ') || ['L1','A','B','AB'];
const labels = {
  L1:'v2.1 已验收基线 · 原 MOT 名额与接地门控。',
  A:'SAM 2.1 在局部冲突窗口传播多目标掩码，出窗后按空间覆盖回接。',
  B:'可见部位外观与球场可达性共同匹配同侧局部冲突成员。',
  AB:'优先使用 A 的掩码过桥，遇到拒绝后转交 B 排重。'
};
const names = {observed:'观测',interpolated:'插值',offscreen_estimate:'画外估计',missing:'缺失',
               ground_rejected:'接地拒绝',occlusion_untrusted:'重叠拒绝',outside_main_shot:'非主镜头'};
let c, v, method='L1', frame=0, selected=null, approval, dirty=false, request=0;
const clips=new Map(), atlases=new Map();
const finite = xy => xy && xy[0]!=null && xy[1]!=null;
const slotColor = p => p.id.startsWith('U')?'#e4a8f3':p.side==='L'?'#ffbf6a':'#77d6ec';
const option=(text,value)=>new Option(text,value);
function button(text,click){const b=document.createElement('button');b.textContent=text;b.onclick=click;return b;}
function key(){return c.id+'/'+method;}
function saveDraft(){if(approval&&c)approval.items[key()]={decision:$('decision').value,notes:$('notes').value};}
function form(){const a=approval?.items?.[key()]||{};$('decision').value=a.decision||'pending';$('notes').value=a.notes||'';}
function members(){return [...v.players,...($('unknown').checked?v.unassigned:[])];}
function seek(f){
  video.pause();
  const target=Math.max(0,Math.min(c.frames-1,Math.round(Number(f))));
  video.currentTime=(target+.08)/c.fps;
}
function status(s){return names[s?.status] || s?.status || '缺失';}
function drawBoxes(ctx){
  if(!$('boxes').checked)return;
  ctx.font='bold 14px sans-serif';ctx.textBaseline='top';
  const lines=[];
  for(const p of members()){
    const s=p.states[frame];if(!s?.bbox)continue;
    ctx.globalAlpha=selected && p.id!==selected ? .22 : 1;
    ctx.strokeStyle=slotColor(p);ctx.lineWidth=p.id===selected?3:1.6;
    if(s.status==='occlusion_untrusted')ctx.setLineDash([5,2]);
    ctx.strokeRect(...s.bbox);ctx.setLineDash([]);
    const [x,y]=s.bbox;lines.push({p,s,x,y,color:ctx.strokeStyle,alpha:ctx.globalAlpha});
  }
  const occupied=[];
  for(const {p,s,x,y,color,alpha} of lines.sort((a,b)=>a.y-b.y)){
    ctx.globalAlpha=alpha;const title=(s.roster_rejection?'场边误框 ':p.id+'/')+'D'+s.mot_id;
    const w=ctx.measureText(title).width+4, xx=Math.max(1,Math.min(959-w,x));
    let yy=Math.max(1,y-17);
    for(let i=0;i<8&&occupied.some(o=>xx<o.x+o.w&&xx+w>o.x&&yy<o.y+15&&yy+15>o.y);i++) yy=Math.max(1,yy-16);
    ctx.strokeStyle=color;ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(xx+3,yy+14);ctx.stroke();
    ctx.fillStyle='#13222b';ctx.fillRect(xx,yy,w,16);ctx.fillStyle=color;ctx.fillText(title,xx+2,yy+1);
    occupied.push({x:xx,y:yy,w});
  }
  ctx.globalAlpha=1;
}
function loadAtlas(path){
  if(!atlases.has(path)){
    if(atlases.size>=5)atlases.delete(atlases.keys().next().value);
    const img=new Image();atlases.set(path,img);
    img.onload=()=>{if(c?.mask_frames?.[frame]?.atlas===path)drawViews();};
    img.onerror=()=>{$('media').textContent='掩码图集读取失败 '+path;};
    img.src=path;
  }
  return atlases.get(path);
}
function drawViews(){
  if(!c||!v)return;
  const raw=$('boxes-view').getContext('2d');raw.clearRect(0,0,960,540);drawBoxes(raw);
  if($('mode').value!=='raw'){
    const ctx=$('mask').getContext('2d');ctx.clearRect(0,0,960,540);
    if(video.readyState>=2)ctx.drawImage(video,0,0,960,540);
    const rec=c.mask_frames[frame];
    if(rec){
      const img=loadAtlas(rec.atlas);
      if(img.complete&&img.naturalWidth){
        ctx.drawImage(img,rec.x,rec.y,rec.w,rec.h,rec.left,rec.top,rec.w,rec.h);
        $('mask').dataset.atlas=rec.atlas;
      }else delete $('mask').dataset.atlas;
    }else delete $('mask').dataset.atlas;
    // 掩码颜色对应入窗 D，矩形文字对应当前方案的出帧检测归属。
    drawBoxes(ctx);
    $('mask-note').textContent=rec?rec.note:'此帧没有传播掩码';
  }else $('mask-note').textContent='';
  $('mask').dataset.frame=String(frame);drawCourt();
}
function drawCourt(){
  const ctx=$('court').getContext('2d');ctx.fillStyle='#102228';ctx.fillRect(0,0,480,270);
  const pos=xy=>[29+(xy[0]+1.5)*20.1,237-(xy[1]+1)*20.1];
  function line(a,b){ctx.beginPath();ctx.moveTo(...a);ctx.lineTo(...b);ctx.stroke();}
  ctx.strokeStyle='#a1b6bb';ctx.lineWidth=1.2;
  for(const y of [0,9])line(pos([0,y]),pos([18,y]));
  for(const x of [0,6,9,12,18])line(pos([x,0]),pos([x,9]));
  ctx.font='12px sans-serif';
  for(const p of members()){
    const s=p.states[frame];ctx.globalAlpha=selected && selected!==p.id ? .16 : 1;
    ctx.strokeStyle=ctx.fillStyle=slotColor(p);ctx.lineWidth=p.id===selected?2.5:1.2;
    for(let i=Math.max(c.main_shot[0],frame-Math.round(c.fps));i<frame;i++){
      const a=p.states[i],b=p.states[i+1];if(!a?.roster_rejection&&!b?.roster_rejection&&finite(a?.xy)&&finite(b?.xy))line(pos(a.xy),pos(b.xy));
    }
    if(!s?.roster_rejection&&finite(s?.xy)){const [x,y]=pos(s.xy);ctx.beginPath();ctx.arc(x,y,p.id===selected?6:3.5,0,Math.PI*2);
      if(s.status==='observed')ctx.fill();else ctx.stroke();ctx.fillText(p.id,x+5,y-3);}
  }
  ctx.globalAlpha=1;$('court').dataset.frame=String(frame);
}
function draw(time=video.currentTime){
  if(!c||!v||!Number.isFinite(time))return;
  frame=Math.max(0,Math.min(c.frames-1,Math.floor(time*c.fps+.001)));$('seek').value=frame;
  const main=frame>=c.main_shot[0]&&frame<=c.main_shot[1];$('frame').textContent=method+' · f'+frame+' / '+(c.frames-1)+' · '+(main?'主镜头':'非主镜头');
  if($('frame-rejections'))$('frame-rejections').textContent=(c.roster_rejections?.[frame]||[]).map(r=>'D'+r.mot_id+' · 场边裁判误框，已解除场上名额。原检测仅供核查。').join(' / ');
  const p=members().find(p=>p.id===selected),s=p?.states[frame];$('selected-note').textContent=p?p.id+' · '+status(s)+(s?.mot_id!=null?' · D'+s.mot_id:''):'';
  for(const p of v.players){const b=$('p-'+p.id),s=p.states[frame];b.classList.toggle('active',p.id===selected);b.lastChild.textContent=(s?.mot_id!=null?' D'+s.mot_id:' —')+' · '+status(s);}
  const active=c.windows.filter(w=>frame>=(w.before[0]??w.start)&&frame<=(w.after.at(-1)??w.end));
  $('window-note').textContent=active.map(w=>{
    const d=v.decisions[w.id];
    if(!d)return w.id+' · 基线沿用原 MOT 所属名额';
    const edges=map=>Object.entries(map||{}).map(([src,dst])=>'D'+src+'→D'+dst).join('、');
    const info=[w.id,d.accepted?'全窗接受':'全窗拒绝',d.route,d.reason].filter(Boolean);
    if(edges(d.mapping))info.push('匹配 '+edges(d.mapping));
    if(edges(d.partial_mapping))info.push('逐人认证 '+edges(d.partial_mapping));
    if(edges(d.locked_by_a))info.push('A 锁定 '+edges(d.locked_by_a));
    return info.join(' · ');
  }).join(' / ');
  drawViews();
}
function readyPanel(){
  const buttons=v.players.map(p=>{
    const b=button('',()=>{selected=selected===p.id?null:p.id;$('unassigned').value='';draw();});
    b.id='p-'+p.id;const strong=document.createElement('strong');strong.textContent=p.id;b.append(strong,document.createElement('span'));return b;
  });$('roster').replaceChildren(...buttons);
  $('unassigned').replaceChildren(option(v.unassigned.length?'选择 U 链':'本方案无 U 链',''),...v.unassigned.map(p=>option(p.id+' · D'+p.aliases.join('/D'),p.id)));
  $('unassigned').disabled=!v.unassigned.length;
  const stats=$('stats');stats.replaceChildren();
  for(const m of methods){const s=c.variants[m].summary;const tr=stats.insertRow();if(m===method)tr.className='current';
    for(const text of [m,s.position_player_frames+'/'+s.expected_player_frames,s.all_12_observed_frames,s.unassigned_chains,s.corrected_events+'/'+s.events])tr.insertCell().textContent=text;}
  $('events').replaceChildren();
  for(const p of [...v.players,...v.unassigned])for(const e of p.events){
    const tr=$('events').insertRow();tr.insertCell().textContent=p.id;tr.insertCell().append(button('f'+e.takeoff+'–'+e.landing,()=>seek(e.takeoff)));
    tr.insertCell().textContent=e.status==='corrected'?'通过':(e.rejection_reasons||[e.status]).join(' / ');}
  if(window.renderOccludedJumps)window.renderOccludedJumps(c,v);
}
function switchMethod(m){
  if(!c)return;saveDraft();method=m;v=c.variants[m];selected=null;for(const b of $('methods').children)b.classList.toggle('active',b.dataset.method===m);
  $('method-note').textContent=labels[m];readyPanel();form();draw();
}
async function selectClip(id,initialFrame){
  const n=++request;saveDraft();video.pause();$('media').textContent='正在读取该片结果';
  if(!clips.has(id)){const r=await fetch('data/'+id+'.json');if(!r.ok)throw Error('片段结果 HTTP '+r.status);const data=await r.json();if(clips.size>=2)clips.delete(clips.keys().next().value);clips.set(id,data);}
  if(n!==request)return;
  // 旧片的草稿已经保存。等待新视频元信息后才依照新片帧率初始化。
  c=clips.get(id);v=c.variants[method];selected=null;$('clip').value=id;$('seek').max=c.frames-1;form();readyPanel();
  $('window').replaceChildren(...c.windows.map((w,i)=>option(w.id+' · f'+w.start+'–'+w.end+' · '+w.side+' '+w.members.map(m=>'D'+m).join('/'),i)));
  $('checks').replaceChildren(...c.checks.map(f=>button('f'+f,()=>seek(f))));
  video.onloadedmetadata=()=>{if(n===request)seek(initialFrame??c.main_shot[0]);};
  video.src='../clips/'+id+'/input.mp4';video.load();$('media').textContent='';
}
$('clip').onchange=()=>selectClip($('clip').value).catch(e=>$('error').textContent=e.message);
$('mode').onchange=()=>{const mode=$('mode').value;$('raw-view').hidden=mode==='sam';$('mask-view').hidden=mode==='raw';$('views').classList.toggle('single',mode!=='both');draw();};
$('unknown').onchange=()=>{if(!$('unknown').checked&&selected?.startsWith('U')){selected=null;$('unassigned').value='';}draw();};
$('unassigned').onchange=()=>{selected=$('unassigned').value||null;if(selected){$('unknown').checked=true;const chain=v.unassigned.find(p=>p.id===selected);
  if(!chain.states[frame]?.bbox){const first=chain.states.findIndex(s=>s?.bbox);if(first>=0)seek(first);}}draw();};
$('boxes').onchange=()=>draw();$('rate').onchange=()=>video.playbackRate=Number($('rate').value);
$('seek').oninput=e=>seek(e.target.value);$('prev').onclick=()=>seek(frame-1);$('next').onclick=()=>seek(frame+1);
$('main').onclick=()=>seek(c.main_shot[0]);$('tail').onclick=()=>seek(c.main_shot[1]);
function winFrame(which){const w=c.windows[Number($('window').value)];if(w)seek(which==='before'?(w.before[0]??w.start):which==='after'?(w.after.at(-1)??w.end):Math.round((w.start+w.end)/2));}
for(const id of ['before','peak','after'])$(id).onclick=()=>winFrame(id);$('window').onchange=()=>winFrame('peak');
$('play').onclick=()=>video.paused?video.play().catch(e=>$('media').textContent=e.message):video.pause();
video.onplay=()=>$('play').textContent='暂停';video.onpause=()=>$('play').textContent='播放';video.onseeked=()=>draw();
video.onerror=()=>$('media').textContent='视频加载失败，请检查 HTTP 连接';
if(video.requestVideoFrameCallback){function presented(_,meta){if(!video.seeking)draw(meta.mediaTime);video.requestVideoFrameCallback(presented);}video.requestVideoFrameCallback(presented);}
else video.ontimeupdate=()=>draw();
for(const id of ['decision','notes'])$(id).oninput=()=>{dirty=true;saveDraft();$('save-state').textContent='有未保存修改';};
$('save').onclick=async()=>{
  saveDraft();$('save').disabled=true;try{approval.status='in_review';approval.quality_approved=false;approval.updated_at=new Date().toISOString();
    approval=await VolleyReview.save(approval);dirty=false;$('save-state').textContent='已保存到远程';}
  catch(e){$('save-state').textContent='保存失败 '+e.message+'，草稿已保留';}
  finally{$('save').disabled=false;}
};
window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue='';}});
(async()=>{
  const r=await fetch('index.json');if(!r.ok)throw Error('索引 HTTP '+r.status);const idx=await r.json(),q=new URLSearchParams(location.search);
  method=methods.includes(q.get('method'))?q.get('method'):'L1';
  $('clip').replaceChildren(...idx.clips.map(i=>option(i.title+' · '+i.id,i.id)));
  for(const m of methods){const b=button(m,()=>switchMethod(m));b.dataset.method=m;b.classList.toggle('active',m===method);$('methods').append(b);}
  if(window.renderTriage)window.renderTriage(idx);
  for(const item of idx.audit){const a=document.createElement('a');a.textContent=item.title;a.href='visual_audit/'+item.file;$('audit').append(a);}
  $('method-note').textContent=labels[method];await selectClip(idx.clips.find(i=>i.id===q.get('clip'))?.id||idx.clips[0].id,q.has('frame')?Number(q.get('frame')):undefined);
  approval=await VolleyReview.load();approval.items??={};form();for(const id of ['decision','notes','save'])$(id).disabled=false;$('save-state').textContent='已加载远程记录';
})().catch(e=>$('error').textContent=e.stack);
