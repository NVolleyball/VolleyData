const cameraLabels = {cut_to_main_cam:'切入主镜头',already_main_cam:'全窗主镜头',uncertain_camera:'镜头不确定'};

function whistlePlot(name, stats) {
  const edges=stats.bin_edges, bins=stats.counts, peak=Math.max(1,...bins);
  const x=i=>36+i*550/bins.length;
  const bars=bins.map((n,i)=>{
    const h=82*n/peak;
    return '<rect x="'+x(i)+'" y="'+(98-h)+'" width="'+(550/bins.length-1)+'" height="'+h+'" fill="#008477"><title>'+edges[i]+' 至 '+edges[i+1]+' 秒 · '+n+' 次</title></rect>';
  }).join('');
  const axis=[0,10,20,26].map(i=>'<text x="'+x(i)+'" y="115" text-anchor="middle">'+edges[i]+'</text>').join('');
  return '<article><strong>'+name+'</strong>　有候选 '+stats.with_candidates+'/'+stats.total+' 回合 · 最高箱中心 '+stats.peak_centers.map(fmt).join(' / ')+' 秒 · 峰噪比 '+fmt(stats.peak_noise)
    +'<div class="scroll"><svg viewBox="0 0 610 135" role="img" aria-label="'+name+'哨声偏移直方图"><text x="0" y="18">'+peak+'</text>'+bars+axis+'<text x="310" y="133" text-anchor="middle">哨声相对旧预测的偏移（秒）</text></svg></div></article>';
}

function renderStartReview(m){
  el('start-review').hidden=!m.start_metrics;
  if(!m.start_metrics)return;
  const v=m.start_metrics;
  el('noise-summary').textContent='原复核 '+v.old_queue+' 条，现有 '+v.queue+' 条，另存短暂动画 '+v.transients+' 条。';
  el('mode-counts').textContent=Object.entries(v.camera_modes).map(([k,n])=>cameraLabels[k]+' '+n+' / '+v.total+'（'+(100*n/v.total).toFixed(1)+'%）').join('，');
  el('model').src=m.template;
  el('model-meta').textContent='模板聚类 '+m.model.members+' / '+m.model.training_frames+' 帧。各局主镜头帧占比 '+Object.entries(m.model.sets).map(([s,r])=>'第 '+s+' 局 '+(100*r.main_fraction).toFixed(0)+'%').join('，')+'。';
  el('examples').innerHTML=m.examples.map(q=>'<article><strong>#'+q.rally+' · '+cameraLabels[q.mode]+'</strong>　'+q.reason+'<div class="gallery">'+q.frames.map(e=>'<figure><button data-pts="'+e.pts+'"><img loading="lazy" src="'+e.scene+'" alt="'+e.label+'"><span>'+e.label+' · '+fmt(e.pts)+' 秒</span></button></figure>').join('')+'</div></article>').join('');
  el('transients').innerHTML=m.transient.map(q=>'<article>#'+q.rally+' · '+fmt(q.lo)+'–'+fmt(q.hi)+' 秒 · '+q.frames+' 帧<div class="gallery">'+q.evidence.map(e=>'<figure><button data-pts="'+e.pts+'"><img loading="lazy" src="'+e.scene+'" alt="转播全景"><img loading="lazy" src="'+e.crop+'" alt="比分牌"><span>'+fmt(e.pts)+' 秒</span></button></figure>').join('')+'</div></article>').join('') || '本场无短暂动画。';
  el('whistles').innerHTML=(m.pred_late?'<p>视觉锚点实测旧预测偏晚中位 '+fmt(m.pred_late.median)+' 秒。</p>':'')
    +Object.entries(m.whistles).map(([name,v])=>whistlePlot(name==='stft'?'窄窗 STFT':'归档哨声',v)).join('');
}
