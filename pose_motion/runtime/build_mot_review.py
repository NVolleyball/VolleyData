"""MOT 前端对照的 SSH 逐帧审阅与远程审批。"""
import html
import json
import shutil
from pathlib import Path
from build_wham_review import ROOT, STYLE, register
from vnl_wham import dump


def build(root):
    plan = json.loads((root / 'plan.json').read_text()); baseline = Path(plan['baseline'])
    observations_path = root / 'assistant-observations.json'
    observations = json.loads(observations_path.read_text())['clips'] if observations_path.exists() else {}
    cards = []
    for c in plan['clips']:
        cid = c['id']; folder = root / cid; review = folder / 'review'; review.mkdir(exist_ok=True)
        report_id = 'wham-mot-' + cid
        for name, target in [('baseline.mp4', baseline / cid / 'output-review.mp4'),
                             ('input.mp4', baseline / c['input'])]:
            if not (folder / name).exists(): (folder / name).symlink_to(target)
        for src, dst in [('client.js','review-client.js'), ('video-review.js','video-review.js')]:
            shutil.copyfile(ROOT / 'review_tools' / src, review / dst)
        if not (review / 'approval.json').exists():
            dump(review / 'approval.json', {'status':'pending', 'quality_approved':False, 'note':'',
                                          'scope':'身份连续性、场上球员覆盖、遮挡重现与场边干扰；不评三维精度'})
        d = json.loads((folder / 'diagnostics.json').read_text())
        rows = ''.join(f'<tr><td>D{p["mot_id"]}</td><td>{p["mot_observations"]}</td><td>{p["baseline_associated_frames"]}</td><td>{p["output_frames"]}</td><td>{p["segments"]}</td><td>{html.escape(str(p["missing_source_frames"]))}</td></tr>' for p in d['players'])
        jumps = ''.join(f'<p>{html.escape(j["label"])}：原关联 {j["baseline_associated_frames"]}/{j["expected_frames"]}；新输出 {j["output_frames"]}/{j["expected_frames"]}。'+''.join(f'<button onclick="locate({f-c["start_frame"]})">{label} {f}</button>' for label, f in [('起',j['takeoff']),('落',j['landing'])]+[('原缺失',f) for f in j['baseline_missing_source_frames']])+'</p>' for j in d['jumps'])
        photos = ''.join(f'<a href="../evidence/{p.name}"><img loading="lazy" src="../evidence/{p.name}" style="width:47%;margin:1%" alt="{p.stem}"></a>' for p in sorted((folder / 'evidence').glob('*.jpg')))
        observation = observations.get(cid)
        observed = ''
        if observation:
            shutil.copyfile(root / observation['evidence'], folder / 'assistant-evidence.jpg')
            observed = '<section><h2>助手抽查 · 待人工复核</h2><p>'+html.escape(observation['note'])+'</p>'
            observed += ''.join(f'<button onclick="locate({f-c["start_frame"]})">疑点 {f}</button>' for f in observation['frames'])
            observed += '<p><a href="../assistant-evidence.jpg">查看原片与目标二维关节证据</a></p></section>'
        page = f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{c['title']} · 身份前端对照</title><style>{STYLE}td,th{{padding:8px;text-align:left}}td{{overflow-wrap:anywhere}}</style>
<a href="/r/wham-mot/review/index.html">← 对照总览</a><h1>{c['title']} · 身份前端对照</h1>
<p>原片帧 {c['start_frame']}–{c['end_frame']}；本页帧号加 {c['start_frame']} 得原片帧。D 为输入 MOT ID，S 为连续推理段。相同 D 跨缺帧可出现多个 S；没有填补遮挡动作或拼接不同 D。</p>
<div class="grid"><section><h2>原 WHAM 前端</h2><video id="src" controls preload="metadata" src="../baseline.mp4"></video></section><section><h2>MOT 驱动前端</h2><video id="out" controls preload="metadata" src="../labeled.mp4"></video></section></div>
<section><button id="play">同步播放 / 暂停</button><button id="previous">上一帧</button><button id="next">下一帧</button><input id="seek" type="range" min="0" max="{c['frames']-1}" value="0" data-fps="{c['fps']}"> 帧 <span id="frame">0</span><p id="media-status">视频按需加载。</p>{jumps}</section>
<section><h2>原片</h2><video id="diagnostic" controls preload="metadata" src="../input.mp4"></video></section>
<section><h2>覆盖与缺失</h2><p>固定 MOT 观测 {d['mot_observations']}；基线事后关联 {d['baseline_associated_observations']}；新输出 {d['output_observations']}，连续段 {d['segments']}。</p><p><strong>两列口径不同：基线依赖几何匹配，新输出直接绑定输入身份。不能将覆盖差解释为身份准确率提升。</strong>球员集合是助手候选，未经人类确认；同队重叠时模型仍可能落到邻人，需要看原片验证。</p>
<div style="overflow-x:auto"><table><tr><th>身份</th><th>MOT观测</th><th>原关联</th><th>新输出</th><th>段数</th><th>未输出的原片帧</th></tr>{rows}</table></div></section>
{observed}<section><h2>人工效果审阅 · <span id="approval-state">待审阅</span></h2><p>请记录模型换人、应有模型却缺失、遮挡后接回和场边人员残留的原片帧号。运行完成不代表质量通过。</p><select id="decision" disabled><option value="pending">待审阅</option><option value="approved">人工通过</option><option value="rejected">需改进</option></select><p><textarea id="reason" disabled></textarea></p><button id="remote-save" disabled>保存到远程</button><button id="export" disabled>导出备份</button><p id="save-status">正在读取远程记录…</p></section>
<section><h2>保留的关键帧</h2>{photos}</section><p><a href="../frontend.json">身份与连续段映射</a> · <a href="../diagnostics.json">覆盖与缺失</a> · <a href="../run.json">运行完整性</a></p>
<script src="review-client.js"></script><script src="video-review.js"></script><script>
const diagnostic=document.getElementById('diagnostic');
source.addEventListener('seeking',()=>{{diagnostic.currentTime=source.currentTime;}});
source.addEventListener('play',()=>{{diagnostic.currentTime=source.currentTime;diagnostic.play().catch(e=>mediaStatus.textContent=e.message);}});
source.addEventListener('pause',()=>diagnostic.pause());
source.addEventListener('timeupdate',()=>{{if(!source.paused&&Math.abs(diagnostic.currentTime-source.currentTime)>.12)diagnostic.currentTime=source.currentTime;}});
</script></html>'''
        (review / 'index.html').write_text(page)
        register(report_id, folder, c['title'] + ' · MOT前端对照', True)
        cards.append(f'<section><h2><a href="/r/{report_id}/review/index.html">{c["title"]} →</a></h2><p>{c["frames"]}帧；新输出 {d["output_observations"]}/{d["mot_observations"]} 个MOT观测。质量待审阅。</p></section>')
    review = root / 'review'; review.mkdir(exist_ok=True)
    (review / 'index.html').write_text(f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>WHAM · MOT前端对照</title><style>{STYLE}</style><h1>WHAM · MOT前端对照</h1><p>沿用男女排两片407帧，比较模型跟人与遮挡覆盖。新前端接收Deep-EIoU身份和框，缺帧拆段；球员集合由助手提出，仍待人工核实。</p><p>本轮同时调整裁剪、平滑与短段门槛，属于组合前端验证；未进行三维精度评测。旧结果和失败现场均保留。</p>{''.join(cards)}<p><a href="../plan.json">冻结配置</a> · <a href="../results.json">本协议唯一结果</a></p></html>''')
    register('wham-mot', root, 'WHAM · MOT前端对照')
