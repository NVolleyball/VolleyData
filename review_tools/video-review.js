/* 双视频审阅页控制器；复制到报告，与 review-client.js 一同归档。 */
const byId = id => document.getElementById(id);
const source = byId('src'), output = byId('out'), seek = byId('seek');
const fps = Number(seek.dataset.fps);
const mediaStatus = byId('media-status'), saveStatus = byId('save-status');
const decision = byId('decision'), note = byId('reason'), save = byId('remote-save');
let approval = {}, loaded = false, dirty = false, saving = false;
const labels = {pending: '待审阅', approved: '人工通过', rejected: '需改进'};

function pause() { source.pause(); output.pause(); }
function locate(frame) {
  pause();
  frame = Math.max(0, Math.min(Number(seek.max), frame));
  source.currentTime = output.currentTime = frame / fps;
  seek.value = frame;
  byId('frame').textContent = frame;
}
byId('play').onclick = async () => {
  if (!source.paused || !output.paused) { pause(); return; }
  if (source.ended) locate(0);
  output.currentTime = source.currentTime;
  try { await Promise.all([source.play(), output.play()]); }
  catch (error) { pause(); mediaStatus.textContent = `播放失败：${error.message}`; }
};
seek.oninput = () => locate(Number(seek.value));
byId('previous').onclick = () => locate(Number(seek.value) - 1);
byId('next').onclick = () => locate(Number(seek.value) + 1);
source.addEventListener('timeupdate', () => {
  // 浏览器会将 seek 时间量化到微秒；30/29.97 fps 的整帧时间可能略小于整数。
  const frame = Math.min(Number(seek.max), Math.floor(source.currentTime * fps + 1e-3));
  seek.value = frame;
  byId('frame').textContent = frame;
  if (!source.paused && Math.abs(source.currentTime - output.currentTime) > 0.12)
    output.currentTime = source.currentTime;
});
for (const video of [source, output]) {
  video.addEventListener('error', () => {
    pause(); mediaStatus.textContent = '视频加载失败，请检查 SSH 隧道与服务，再刷新页面。';
  });
  video.addEventListener('ended', pause);
  video.addEventListener('loadeddata', () => {
    if (source.readyState >= 2 && output.readyState >= 2)
      mediaStatus.textContent = '两路视频已加载；使用同步播放或逐帧按钮对照。';
  });
}
function edited() {
  dirty = true;
  saveStatus.textContent = '有未保存修改；请点击“保存到远程”。';
}
decision.onchange = edited;
note.oninput = edited;
window.addEventListener('beforeunload', event => {
  if (dirty) { event.preventDefault(); event.returnValue = ''; }
});
function documentFromForm() {
  return {...approval, status: decision.value, quality_approved: decision.value === 'approved',
    reviewer: 'human', reviewed_at: new Date().toISOString(), note: note.value};
}
save.onclick = async () => {
  if (!loaded || saving) return;
  saving = true;
  save.disabled = decision.disabled = note.disabled = true;
  saveStatus.textContent = '正在保存到远程…';
  const document = documentFromForm();
  try {
    await VolleyReview.save(document);
    approval = document; dirty = false;
    byId('approval-state').textContent = labels[document.status];
    saveStatus.textContent = '已保存到远程 approval.json；刷新页面可重新读取。';
  } catch (error) {
    saveStatus.textContent = `保存失败：${error.message}。修改仍保留，可先导出备份；版本冲突时请备份后刷新核对。`;
  } finally {
    saving = false;
    save.disabled = decision.disabled = note.disabled = false;
  }
};
byId('export').onclick = () => {
  const url = URL.createObjectURL(new Blob([JSON.stringify(documentFromForm(), null, 2)], {type: 'application/json'}));
  const link = document.createElement('a');
  link.href = url; link.download = 'approval-backup.json'; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};
(async () => {
  try {
    approval = (VolleyReview.enabled ? await VolleyReview.load() :
      await fetch('approval.json').then(response => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
      })) || {};
    decision.value = approval.status || 'pending';
    note.value = approval.note || '';
    byId('approval-state').textContent = labels[approval.status] || '待审阅';
    loaded = VolleyReview.enabled;
    save.disabled = !loaded;
    decision.disabled = note.disabled = byId('export').disabled = false;
    saveStatus.textContent = loaded ? '已连接远程；人工决定尚未修改。' : '离线模式：仅可导出备份，不能保存到远程。';
  } catch (error) {
    saveStatus.textContent = `加载审阅记录失败：${error.message}。请恢复连接后刷新。`;
  }
})();
