'use strict';
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt = t => {if(t==null)return '无';const h=Math.floor(t/3600),m=Math.floor(t%3600/60),s=(t%60).toFixed(1).padStart(4,'0');return `${h?`${h}:`:''}${String(m).padStart(2,'0')}:${s}`;};
const colors={predictions:'#316bc3',uncertain:'#d89230',official:'#19876c'};
const names={predictions:'模型接受',uncertain:'不确定',official:'官方'};
let data,match,selected,approval={status:'pending',note:'',items:{}},dirty=false,localStart=0,localEnd=90,lastPlot=-100;
function error(e){$('error').textContent=String(e.message||e);}
function markDirty(){dirty=true;$('status').textContent='有未保存的修改';}
function key(kind,id){return `${match.id}/${kind}/${id}`;}
function setFor(row,kind){return kind==='official'?row.set:match.official.find(r=>row.overlap_official.includes(r.id))?.set;}
function rowLabel(r,kind){return kind==='official'?`第 ${r.set} 局 · 小分 #${r.id} · ${r.before.join(':')} → ${r.after.join(':')}`:`${names[kind]} #${r.id+1} · ${r.label||'待人工复核'}`;}
function seek(t,play=false,lead=true){
  $('video').currentTime=Math.max(0,Math.min(match.duration-.1,t-(lead?Math.max(0,Number($('lead').value)||0):0)));
  if(play)$('video').play().catch(error);
  lastPlot=-100;
}
function renderRows(){
  const kind=$('kind').value,st=$('set').value,filter=$('filter').value;
  const rows=match[kind].filter(r=>(!st||String(setFor(r,kind))===st)&&(!filter||(filter==='anchor'?kind==='official'&&r.visual_serve:filter==='long'?r.end-r.start>35:(kind==='official'?r.overlap_predictions:r.overlap_official).length===0)));
  $('count').textContent=`显示 ${rows.length} / ${match[kind].length} 条；比分顺序：${match.id==='16121'?'美国 : 日本':'日本 : 加拿大'}（与画面左右可能不同）`;
  $('rows').innerHTML=rows.map(r=>`<button class="row ${selected?.kind===kind&&selected?.id===r.id?'selected':''}" data-id="${r.id}">${esc(rowLabel(r,kind))}<small>${fmt(r.start)} — ${fmt(r.end)} · ${(r.end-r.start).toFixed(1)} 秒</small><small>${kind==='official'?`${r.overlap_predictions.length} 个模型区间重叠${r.visual_serve?' · 视觉发球锚点':''}`:`官方重叠：${r.overlap_official.map(x=>'#'+x).join('、')||'无'}`}</small></button>`).join('');
  $('rows').querySelectorAll('button').forEach(b=>b.onclick=()=>select(kind,Number(b.dataset.id),true));
}
function jumpButton(t,label){return t==null?'':`<button data-time="${t}">${esc(label)} ${fmt(t)}</button>`;}
function select(kind,id,play=false){
  const r=match[kind].find(x=>x.id===id);if(!r)return;
  selected={kind,id};$('item').value=key(kind,id);$('item-note').value=approval.items[$('item').value]||'';
  let html=`<h3>${esc(rowLabel(r,kind))}</h3>`;
  html+=jumpButton(r.start,kind==='official'?'官方起点':'预测起点')+jumpButton(r.end,kind==='official'?'官方终点':'预测终点');
  if(kind==='official'){
    html+=jumpButton(r.serve,'发球映射');
    if(r.visual_serve){const a=r.visual_serve;html+=jumpButton((a.lo+a.hi)/2,'视觉发球')+`<p>视觉夹帧 ${fmt(a.lo)} — ${fmt(a.hi)}；来源：助手观察，整批对齐已通过人类审阅。</p>`;}
    html+=`<p class="official">官方起止 ${fmt(r.start)} — ${fmt(r.end)}；发球参考另列，不替换原始起点。</p>`;
    html+=`<p>与本小分正重叠的模型区间：${r.overlap_predictions.length?'':'无'}</p>`;
    for(const i of r.overlap_predictions){const p=match.predictions[i];html+=`<button data-kind="predictions" data-id="${i}">模型 #${i+1} · ${fmt(p.start)} — ${fmt(p.end)}</button>`;}
    if(r.anomalies.length)html+=`<p>原始对齐提示：${esc(r.anomalies.join('、'))}</p>`;
  }else{
    html+=`<p>时长 ${(r.end-r.start).toFixed(1)} 秒${r.merged_intervals?` · 合并 ${r.merged_intervals} 段`:''}；相交的官方小分：${r.overlap_official.length?'':'无'}</p>`;
    for(const id of r.overlap_official)html+=`<button data-kind="official" data-id="${id}">官方小分 #${id}</button>`;
    if(kind==='uncertain')html+=`<p>上游回合状态占比 ${(r.ratio*100).toFixed(1)}%；球活动占比 ${(r.ball_ratio*100).toFixed(1)}%。保留为不确定，未自动转为正式回合。</p>`;
  }
  $('detail').innerHTML=html;
  $('detail').querySelectorAll('[data-time]').forEach(b=>b.onclick=()=>seek(Number(b.dataset.time),true));
  $('detail').querySelectorAll('[data-kind]').forEach(b=>b.onclick=()=>select(b.dataset.kind,Number(b.dataset.id),true));
  renderRows();if(play)seek(r.start,true);
}
function timeline(id,start,end,detail){
  const width=1000,left=65,plotWidth=925,x=t=>left+(t-start)/(end-start)*plotWidth;
  let svg='';
  ['predictions','uncertain','official'].forEach((kind,lane)=>{
    const y=12+lane*28;
    svg+=`<text x="3" y="${y+13}">${names[kind]}</text><line x1="65" x2="990" y1="${y+21}" y2="${y+21}" stroke="#eef1ee"/>`;
    for(const r of match[kind])if(r.end>start&&r.start<end){
      const a=x(Math.max(start,r.start)),b=x(Math.min(end,r.end));
      svg+=`<rect x="${a}" y="${y}" width="${Math.max(.8,b-a)}" height="18" fill="${colors[kind]}" opacity=".8" data-kind="${kind}" data-id="${r.id}"><title>${esc(rowLabel(r,kind))} ${fmt(r.start)}—${fmt(r.end)}</title></rect>`;
      if(detail&&kind==='official'&&b-a>30)svg+=`<text x="${a+2}" y="${y+13}" style="fill:white;pointer-events:none">#${r.id}</text>`;
    }
  });
  for(const r of match.official)if(r.serve>=start&&r.serve<=end)svg+=`<line x1="${x(r.serve)}" x2="${x(r.serve)}" y1="62" y2="88" stroke="#b7495b" stroke-width="${detail?2:1}"/>`;
  for(let i=0;i<=5;i++){const t=start+(end-start)*i/5;svg+=`<text x="${x(t)}" y="110" text-anchor="${i===5?'end':i===0?'start':'middle'}">${fmt(t)}</text>`;}
  if(detail){
    const points=match.curve.filter(p=>p[0]>=start&&p[0]<=end).map(p=>`${x(p[0])},${163-p[1]*40}`).join(' ');
    svg+=`<text x="3" y="142">回合概率</text><line x1="65" x2="990" y1="163" y2="163" stroke="#ccc"/><polyline points="${points}" fill="none" stroke="#316bc3" stroke-width="1.7"/>`;
  }
  svg+=`<line class="cursor" x1="${x($('video').currentTime)}" x2="${x($('video').currentTime)}" y1="0" y2="${detail?175:95}" stroke="#18362a" stroke-width="2" pointer-events="none"/>`;
  $(id).innerHTML=svg;
  $(id).onclick=e=>{
    const target=e.target.closest('[data-kind]');
    if(detail&&target){select(target.dataset.kind,Number(target.dataset.id),true);return;}
    const box=$(id).getBoundingClientRect();const px=(e.clientX-box.left)/box.width*width;
    if(px>=left)seek(start+(px-left)/plotWidth*(end-start),false,false);
  };
}
function updateTime(){
  if(!match)return;const t=$('video').currentTime;
  const refs=match.official.filter(r=>r.start<=t&&r.end>=t),pred=match.predictions.filter(r=>r.start<=t&&r.end>=t),unc=match.uncertain.filter(r=>r.start<=t&&r.end>=t);
  $('live').textContent=`${fmt(t)} · 官方：${refs.map(r=>`第${r.set}局 #${r.id}`).join(' / ')||'区间外'} · 模型：${pred.map(r=>'#'+(r.id+1)).join(' / ')||'未接受'}${unc.length?' · 不确定区间':''}`;
  const cursor=$('overview').querySelector('.cursor');if(cursor){const x=65+t/match.duration*925;cursor.setAttribute('x1',x);cursor.setAttribute('x2',x);}
  if(Math.abs(t-lastPlot)>=1){localStart=Math.max(0,Math.min(match.duration-90,t-30));localEnd=Math.min(match.duration,localStart+90);timeline('local',localStart,localEnd,true);lastPlot=t;}
}
function chooseMatch(){
  $('video').pause();match=data.matches.find(m=>m.id===$('match').value);selected=null;
  const s=match.summary;
  $('stats').innerHTML=[[match.official.length,'官方小分'],[s.rallies,'模型接受区间'],[s.uncertain,'模型不确定区间'],[`${(s.stage_total_seconds/60).toFixed(1)} 分钟`,`推理阶段累计 / ${(match.duration/s.stage_total_seconds).toFixed(1)}× 实时`]].map(([v,label])=>`<div class="stat"><strong>${v}</strong><span>${label}</span></div>`).join('');
  $('set').innerHTML='<option value="">全部</option>'+[...new Set(match.official.map(r=>r.set))].map(s=>`<option value="${s}">第 ${s} 局</option>`).join('');
  $('kind').value='official';$('filter').value='';
  $('video').src=`../videos/${match.id}.mp4`;
  $('video').onloadedmetadata=()=>{ $('video').playbackRate=Number($('speed').value);seek(match.official[0].start,false);updateTime();};
  timeline('overview',0,match.duration,false);select('official',match.official[0].id);lastPlot=-100;updateTime();
}
async function main(){
  const response=await fetch('data.json');if(!response.ok)throw Error(`数据读取失败 ${response.status}`);data=await response.json();
  try{approval=await VolleyReview.load();approval.items||={};$('decision').value=approval.status;$('note').value=approval.note||'';$('save').disabled=false;$('status').textContent='已读取远程记录';}catch(e){$('status').textContent=`远程记录读取失败：${e.message}`;}
  $('match').innerHTML=data.matches.map(m=>`<option value="${m.id}">${esc(m.title)} · ${fmt(m.duration)}</option>`).join('');
  $('match').onchange=chooseMatch;['kind','set','filter'].forEach(id=>$(id).onchange=renderRows);
  $('speed').onchange=()=>{$('video').playbackRate=Number($('speed').value);};
  $('video').ontimeupdate=updateTime;$('video').onerror=()=>error('视频读取失败，请检查 SSH 隧道与审阅服务');
  $('back').onclick=()=>seek($('video').currentTime-1,false,false);$('forward').onclick=()=>seek($('video').currentTime+1,false,false);
  $('decision').onchange=()=>{approval.status=$('decision').value;approval.human_approved=approval.status==='approved';markDirty();};
  $('note').oninput=()=>{approval.note=$('note').value;markDirty();};
  $('item-note').oninput=()=>{if(selected){approval.items[$('item').value]=$('item-note').value;markDirty();}};
  $('stamp').onclick=()=>{if(!selected)return;$('item-note').value+=`${$('item-note').value?'\n':''}${match.title} ${fmt($('video').currentTime)}：`;$('item-note').oninput();};
  $('save').onclick=async()=>{try{await VolleyReview.save(approval);dirty=false;$('status').textContent='已保存到远程';}catch(e){$('status').textContent=`保存失败：${e.message}`;}};
  window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue='';}});
  chooseMatch();
}
main().catch(error);
