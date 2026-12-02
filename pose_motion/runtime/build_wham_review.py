"""为已完成 WHAM 运行生成 SSH 审阅页面并注册到共用服务。"""
import argparse
import html
import json
import shutil
import subprocess
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
STYLE='''body{font-family:system-ui,sans-serif;background:#f4f3ee;color:#192e35;margin:0;padding:28px;max-width:1450px;margin:auto}h1{font-size:30px}h2{font-size:20px}p{line-height:1.7}.muted{color:#566a70}.grid{display:grid;grid-template-columns:1fr 1fr;gap:20px}video{width:100%;max-height:70vh;background:#17272d}section,.card{background:white;border:1px solid #d5dedc;border-radius:12px;padding:20px;margin:20px 0}button,select{padding:9px 16px;margin:4px;border:1px solid #8a9e9d;border-radius:6px;background:#fff;font-size:15px}button{cursor:pointer}textarea{width:95%;min-height:80px;padding:10px;font-size:15px}input[type=range]{width:70%}a{color:#006f75}code{overflow-wrap:anywhere}#save-status,#media-status{min-height:24px}@media(max-width:850px){.grid{grid-template-columns:1fr}body{padding:14px}}'''

def register(report_id,root,title,approval=False):
    cmd=['python3',str(ROOT/'review_tools/serve.py'),'--registry',str(ROOT/'review_tools/.runtime/reports.json'),
         'register',report_id,'--root',str(root),'--title',title]
    if approval:cmd+=['--approval','review/approval.json']
    subprocess.run(cmd,check=True)

def build(experiment):
    plan=json.loads((experiment/'plan.json').read_text())
    is_vnl=plan.get('protocol')=='vnl_wham_pose_diagnostic_v1'
    overview_id='wham-vnl' if is_vnl else 'wham-official'
    overview_title='WHAM · VNL 真实比赛诊断' if is_vnl else 'WHAM + SMPL · 官方示例'
    intro=('沿用已标定的男女排两段连续主镜头，原生帧率，共407帧。检查网口遮挡、起落阶段和手腕位置；相机坐标尚未融合到球场。'
           if is_vnl else '输入来自 WHAM 官方示例包；选择 README 指定的普通视频和带相机标定的无人机视频。')
    cards=[]
    for state in sorted(experiment.glob('*/run.json')):
        run=json.loads(state.read_text())
        folder=state.parent
        if run['status']!='completed':
            cards.append(f'<section><h2>{html.escape(folder.name)}</h2><p>运行尚未完成：{html.escape(run["status"])}</p></section>')
            continue
        review=folder/'review';review.mkdir(exist_ok=True)
        source=Path(run['video']);result=Path(run['result_dir'])/'output.mp4'
        # 统一审阅编码：按 OpenCV 与推理相同的旋转、解码和帧次序转为 H.264。
        preview=folder/'input-review.mp4'
        if not preview.exists():
            import cv2
            import imageio.v2 as imageio
            cap=cv2.VideoCapture(str(source));count=0
            writer=imageio.get_writer(str(preview),fps=run['fps'],codec='libx264',pixelformat='yuv420p',macro_block_size=1,
                                     ffmpeg_params=['-crf','20','-movflags','+faststart'])
            while True:
                ok,frame=cap.read()
                if not ok:break
                writer.append_data(frame[...,::-1]);count+=1
            writer.close();cap.release()
            assert count==run['frames']
        output_link=folder/'output-review.mp4'
        if not output_link.exists():output_link.symlink_to(result)
        approval=review/'approval.json'
        if not approval.exists():
            approval.write_text(json.dumps({'status':'pending','quality_approved':False,'run':folder.name,'note':''},ensure_ascii=False,indent=2),encoding='utf-8')
        for src,dst in [('client.js','review-client.js'),('video-review.js','video-review.js')]:
            shutil.copyfile(ROOT/'review_tools'/src,review/dst)
        title=f'{source.stem} · '+('相机坐标' if run['mode']=='local' else '世界坐标（DPVO）')
        description=('未估计相机运动；不能将推算的全局字段解释为实测世界轨迹。' if run['mode']=='local' else
                     '输出左半为图像叠加，右半为最长轨迹的官方世界坐标视图（随动相机）；单目估计，不等于球场标定或三维真值。')
        subjects='；'.join(f'轨迹 {s["id"]}：{s["frames"]} 帧' for s in run['subjects'])
        extra=''
        if is_vnl:
            clip=next(c for c in plan['clips'] if c['id']==folder.name)
            metrics=json.loads((folder/'diagnostics.json').read_text())
            jump_rows=''
            for j in metrics['jumps']:
                buttons=''.join(f'<button onclick="locate({f-clip["start_frame"]})">{label} {f}</button>' for label,f in [('起',j['takeoff']),('中',(j['takeoff']+j['landing'])//2),('落',j['landing'])])
                jump_rows+=f'<tr><td>{html.escape(j["label"])}</td><td>{buttons}</td><td>{j["matched_frames"]}/{j["expected_frames"]}</td><td>{html.escape(str(j["wham_ids"]))}</td></tr>'
            photos=''.join(f'<a href="../evidence/{p.name}"><img loading="lazy" src="../evidence/{p.name}" style="width:47%;margin:1%" alt="原片帧 {p.stem}"></a>' for p in sorted((folder/'evidence').glob('*.jpg')))
            mixed='；'.join(f'W{t["wham_id"]}：'+', '.join(f'D{k} ({v}帧)' for k,v in t['matched_frames_by_mot'].items()) for t in metrics['tracks'] if len(t['matched_frames_by_mot'])>1)
            extra=f'''<section><h2>原片对齐与手脚诊断</h2><p>{html.escape(clip['title'])}；原短片帧 {clip['start_frame']}–{clip['end_frame']}（包含端点）。本页帧号 + {clip['start_frame']} = 原短片帧号。原比赛时间约为 {clip['source_start_seconds']} + 原短片帧号 / {clip['fps']:.5g} 秒。</p>
<p>WHAM有效轨迹 {metrics['wham_tracks']} 条；人体观测 {metrics['pose_observations']} 个；接受的逐帧轨迹关联 {metrics['accepted_associations']} 个。<strong>数量不是准确率：观众、裁判及身份切换可能形成额外轨迹。</strong></p>
<p><strong>同一 WHAM 轨迹对应多个 MOT ID 的候选：</strong>{html.escape(mixed) or '无'}。这可能来自身份切换、遮挡框偏移或关联错误，需结合原片复核，不自动拼接。</p>
<p>下面的视频标注 W=WHAM ID、D=Deep-EIoU ID；绿点表示关联成功的二维手腕/脚踝，橙点表示未关联；白色十字是三维关节重投影。关联仅为候选，不是身份真值。</p>
<video id="diagnostic" controls preload="metadata" src="../association.mp4"></video>
<p>可信二维手腕与三维重投影差异（960宽）：中位数 {metrics['wrist_projection_disagreement_px_960']['median']:.1f} px，P90 {metrics['wrist_projection_disagreement_px_960']['p90']:.1f} px。只描述前后端一致性，不表示三维准确。</p>
<div style="overflow-x:auto"><table><tr><th>既有起落标签</th><th>跳转到原片帧</th><th>关联覆盖</th><th>WHAM ID</th></tr>{jump_rows}</table></div>
<p>这些起落标签由助手视觉标注，尚未经人工逐项确认；漏关联可能来自阈值、遮挡或检测缺失，不能直接视为人体恢复失败。</p>{photos}
<p><a href="../diagnostics.json">诊断汇总</a> · <a href="../associations.json">逐帧ID与相机坐标手腕</a></p></section>'''
        page=f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title><style>{STYLE}</style>
<a href="/r/{overview_id}/review/index.html">← {overview_title}</a><h1>{title}</h1>
<p>{run['frames']} 帧 · {run['fps']:.5g} fps · {run['width']}×{run['height']} · {subjects}</p>
<p class="muted">{description} 工程完整性检查通过，质量待人工审阅。SMPL neutral；官方 flip evaluation；未运行 Temporal SMPLify。</p>
<div class="grid"><section><h2>输入视频</h2><video id="src" controls preload="metadata" src="../input-review.mp4"></video></section>
<section><h2>WHAM + SMPL 输出</h2><video id="out" controls preload="metadata" src="../output-review.mp4"></video></section></div>
<section><button id="play">同步播放 / 暂停</button><button id="previous">上一帧</button><button id="next">下一帧</button>
<input id="seek" type="range" min="0" max="{run['frames']-1}" value="0" data-fps="{run['fps']}"> 帧 <span id="frame">0</span><p id="media-status">视频按需加载。</p></section>
<section><h2>人工效果审阅 · <span id="approval-state">待审阅</span></h2><p>请检查四肢与原视频的贴合、动作连续性、脚部滑动，以及世界坐标运动是否合理；没有三维真值，本页不提供精度分数。</p>
<select id="decision" disabled><option value="pending">待审阅</option><option value="approved">人工通过</option><option value="rejected">需改进</option></select>
<p><textarea id="reason" disabled placeholder="记录帧号、可见问题和下一步意见"></textarea></p><button id="remote-save" disabled>保存到远程</button><button id="export" disabled>导出备份</button><p id="save-status">正在读取远程审阅记录…</p></section>
<p><a href="../run.json">运行与完整性记录</a> · <a href="../{source.stem}/wham_output.pkl">SMPL 参数与网格</a></p>
{extra}
<script src="review-client.js"></script><script src="video-review.js"></script>
<script>
const diagnostic=document.getElementById('diagnostic');
if(diagnostic){{
 source.addEventListener('seeking',()=>{{diagnostic.currentTime=source.currentTime;}});
 source.addEventListener('play',()=>{{diagnostic.currentTime=source.currentTime;diagnostic.play().catch(e=>{{mediaStatus.textContent='诊断视频播放失败：'+e.message;}});}});
 source.addEventListener('pause',()=>diagnostic.pause());
 source.addEventListener('timeupdate',()=>{{if(!source.paused&&Math.abs(diagnostic.currentTime-source.currentTime)>.12)diagnostic.currentTime=source.currentTime;}});
 diagnostic.addEventListener('error',()=>{{mediaStatus.textContent='诊断视频加载失败，请检查连接。';}});
}}
</script></html>'''
        (review/'index.html').write_text(page,encoding='utf-8')
        report_id=('wham-vnl-' if is_vnl else 'wham-')+folder.name
        register(report_id,folder,title,True)
        cards.append(f'<section><h2><a href="/r/{report_id}/review/index.html">{title} →</a></h2><p>{run["frames"]} 帧；覆盖 {run["covered_frames"]} 帧；{subjects}</p><p>{description}</p></section>')
    review=experiment/'review';review.mkdir(exist_ok=True)
    (review/'index.html').write_text(f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{overview_title}</title><style>{STYLE}</style><h1>{overview_title}</h1><p>{intro} 点击进入可同步播放、逐帧对照，并保存人工意见。</p><p class="muted">运行成功与质量验收分开记录。当前没有三维真值，不报告姿态精度。</p>{''.join(cards)}<p><a href="../inputs.json">输入元数据</a> · <a href="../plan.json">实验配置</a></p></html>''',encoding='utf-8')
    register(overview_id,experiment,overview_title)

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--experiment',type=Path,required=True)
    build(ap.parse_args().experiment.resolve())
