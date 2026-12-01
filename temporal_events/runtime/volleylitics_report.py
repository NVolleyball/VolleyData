"""生成 Volleylitics 基础试跑审阅页；人工结论通过共用服务保存。"""

import argparse
import html
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment", type=Path, required=True)
    args = parser.parse_args()
    exp = args.experiment.resolve()
    review = exp / "review"
    review.mkdir(exist_ok=True)
    audio = json.loads((exp / "audio-results.json").read_text())
    match = exp / "pipeline/match27-smoke"
    state = json.loads((match / "pipeline_state.json").read_text())
    if state["phase"] != "complete":
        raise ValueError(f'管线尚未完成：{state["phase"]}')
    rallies = json.loads((match / "rallies_with_clips.json").read_text())
    hitl = json.loads((match / "hitl.json").read_text())
    reference = json.loads((exp / "author-reference.json").read_text())
    rows = []
    for row in audio["samples"]:
        rows.append(f'<tr><td>{html.escape(row["description"])}</td>'
                    f'<td><audio controls preload="none" src="audio/{row["file"]}"></audio></td>'
                    f'<td>{len(row["dsp_accepted"])}</td>'
                    f'<td>{row["whistle_probability"]:.8f}</td>'
                    f'<td>{"保留" if row["cnn_accepts_snippet"] else "排除"}</td></tr>')
    summary = {
        "pipeline_phase": state["phase"], "rallies": len(rallies),
        "uncertain_intervals": len(hitl), "audio_samples": len(audio["samples"]),
        "quality_approved": False, "upstream_modified": False,
        "scope": "作者 match27 的 240–420 秒；跳过落点热图，验证回合检测与切片",
    }
    (exp / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    payload = json.dumps({"rallies": rallies, "reference": reference, "hitl": hitl}, ensure_ascii=False).replace("<", "\\u003c")
    template = '''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Volleylitics 基础试跑</title>
<style>
body{font:16px/1.65 system-ui,sans-serif;max-width:1180px;margin:32px auto;padding:0 24px;color:#20303f;background:#f4f6f7}
h1{font-size:30px}section{background:white;border:1px solid #d6dee3;border-radius:10px;padding:22px;margin:20px 0}
video{max-width:100%;width:900px;background:#111}table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:10px;border-bottom:1px solid #dde4e8}audio{width:250px}
button,select,textarea{font:inherit;padding:8px;margin:4px}button{cursor:pointer}textarea{width:95%;min-height:90px}
.notice{border-left:4px solid #b47900;padding-left:14px}.error{color:#a32222}#choices{display:flex;flex-wrap:wrap;gap:6px}
.track{position:relative;height:36px;background:#e8edf0;margin:6px 0}.bar{position:absolute;height:22px;top:3px;background:#20786c;border:0;border-radius:3px;margin:0;padding:0;min-width:2px}.ref{background:#5b68ab}
</style>
<h1>Volleylitics：作者示例基础试跑</h1>
<p>源码 <code>9d19566408a4</code> · 作者真实权重 · <strong>运行完成，质量尚未人工验收</strong></p>
<section><h2>运行范围</h2>
<p>作者站点 match27 的原比赛 04:00–07:00（局部三分钟，720p）。执行原版哨声 DSP、哨声 CNN、回合 CNN、球检测辅助判断及视频切片；按 temporal_events 范围跳过落点热图。球场线由助手根据帧图手工标定。</p>
<p>@@SUMMARY@@</p>
<p><a href="../summary.json">运行摘要</a> · <a href="../pipeline/match27-smoke/rallies.json">原始回合 JSON</a> · <a href="../pipeline/match27-smoke/hitl.json">不确定区间</a> · <a href="../pipeline.log">首次运行日志（含切片失败）</a> · <a href="../pipeline-resume.log">恢复完成日志</a> · <a href="../calibration.json">标定</a></p>
<p class="notice">作者历史结果仅作定位参照，未按本次输入与配置重新生成，不是人工真值或正式评测。截取范围、分辨率、标定及上下文都会影响结果。此页不报告准确率。</p></section>
<section><h2>视频与回合</h2><video id="video" controls preload="metadata" src="../input.mp4"></video>
<p id="playback">点击回合跳转；请检查发球准备、回合结束及误检片段。</p>
<p>本次预测</p><div id="predtrack" class="track"></div><p>作者站点历史结果（裁到本次范围）</p><div id="reftrack" class="track"></div>
<div id="choices"></div><p id="clips">实际切片：</p><details><summary>不确定区间原始输出</summary><pre id="hitl"></pre></details></section>
<section><h2>作者公开的四段音频</h2><p>使用已训练哨声模型直接判断每段完整一秒音频，原版阈值为 0.08；同时独立运行 DSP 候选提取。候选数并非最终哨声数。</p>
<table><thead><tr><th>样本</th><th>播放</th><th>DSP 候选</th><th>哨声概率</th><th>CNN 判断</th></tr></thead><tbody>@@AUDIO@@</tbody></table>
<p class="notice">原始鞋声被排除，但带通后的鞋声被误判为哨声。四段为作者演示素材，不可用来推算整体准确率。</p></section>
<section><h2>人工审阅记录</h2><p>保存回远程实验目录；助手不代替人类批准。</p>
<select id="decision"><option value="pending">待审阅</option><option value="accepted_for_exploration">可继续探索</option><option value="needs_followup">需要进一步排查</option><option value="rejected">不继续当前方案</option></select>
<textarea id="notes" placeholder="记录看到的问题、具体时间段及后续判断"></textarea><br><button id="save" disabled>保存到远程</button><span id="status">正在加载远程记录…</span></section>
<script src="review-client.js"></script><script>
const data=@@PAYLOAD@@, video=document.querySelector('#video');let dirty=false;
video.addEventListener('error',()=>{document.querySelector('#playback').textContent='视频加载失败，请检查 SSH 隧道及服务';});
function seek(s){video.currentTime=Math.max(0,s);video.play().catch(e=>{document.querySelector('#playback').textContent=e.message;});}
function bar(track,start,end,reference=false){let b=document.createElement('button');b.className='bar'+(reference?' ref':'');b.style.left=(100*start/180)+'%';b.style.width=(100*(end-start)/180)+'%';b.title=start.toFixed(2)+'–'+end.toFixed(2)+' 秒';b.onclick=()=>seek(start);document.querySelector(track).append(b);}
data.rallies.forEach((r,i)=>{bar('#predtrack',r.start,r.end);let b=document.createElement('button');b.textContent=`回合 ${i+1}：${r.start.toFixed(2)}–${r.end.toFixed(2)} 秒`;b.onclick=()=>seek(r.start);document.querySelector('#choices').append(b);});
data.rallies.forEach((r,i)=>{let a=document.createElement('a');a.textContent=`切片 ${i+1} `;a.href='../pipeline/match27-smoke/'+r.clip_path;a.style.marginRight='12px';document.querySelector('#clips').append(a);});
data.reference.forEach(r=>bar('#reftrack',Math.max(0,r.start-240),Math.min(180,r.end-240),true));
document.querySelector('#hitl').textContent=JSON.stringify(data.hitl,null,2);
const status=document.querySelector('#status'),decision=document.querySelector('#decision'),notes=document.querySelector('#notes');
[decision,notes].forEach(el=>el.addEventListener('input',()=>{dirty=true;status.textContent='有未保存修改';}));
window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue='';}});
VolleyReview.load().then(a=>{decision.value=a.status;notes.value=a.notes||'';document.querySelector('#save').disabled=false;status.textContent='已读取远程记录';}).catch(e=>{status.textContent='加载失败：'+e.message;status.className='error';});
document.querySelector('#save').onclick=async()=>{try{await VolleyReview.save({status:decision.value,notes:notes.value,updated_at:new Date().toISOString(),reviewer:'human'});dirty=false;status.textContent='已保存到远程';status.className='';}catch(e){status.textContent='保存失败，修改仍保留：'+e.message;status.className='error';}};
</script></html>'''
    text = template.replace('@@SUMMARY@@', f'管线状态：{html.escape(state["phase"])}；输出 {len(rallies)} 个回合、{len(hitl)} 个待复核区间。')
    text = text.replace('@@AUDIO@@', ''.join(rows)).replace('@@PAYLOAD@@', payload)
    (review / 'index.html').write_text(text)
    shutil.copyfile(ROOT / 'review_tools/client.js', review / 'review-client.js')
    approval = review / 'approval.json'
    if not approval.exists():
        approval.write_text(json.dumps({'status': 'pending', 'notes': '', 'reviewer': None}, ensure_ascii=False, indent=2) + '\n')


if __name__ == '__main__':
    main()
