"""生成比赛状态盲审样本、诊断结果和可离线打开的审阅页。"""
import argparse
import bisect
import json
import shutil
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def prepare(root):
    if (root/'samples.json').exists():
        raise ValueError('抽样清单已存在；请使用新实验目录，避免覆盖已标样本')
    plan = json.loads((root/'plan.json').read_text())
    review = root/'review'
    review.mkdir(exist_ok=True)
    font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 16)
    samples = []
    # 在查看模型结果前固定取样：密集比赛起段 + 全场均匀分布/片头片尾。
    base = [0,120,300,600] + list(range(660, 788, 8)) + [840,900,1000,1500,2000,2500,3000,3500,4000,4500,5000,5500,6000,6400]
    for name, path in plan['videos'].items():
        cap = cv2.VideoCapture(path, cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 2])
        fps = 30000/1001 if name == 'women' else 25
        times = base + ([7000,7600,8000] if name == 'women' else [6700,6850])
        cards = []
        for i, sec in enumerate(times):
            start = int(sec * fps) // 30 * 30
            sid = f'{name}-{i:02d}'
            card = Image.new('RGB', (1280,208), '#101721')
            draw = ImageDraw.Draw(card)
            draw.text((8,4),f'{sid}  t={start/fps:.3f}s  frame={start}  [BLIND: no model output]',font=font,fill='white')
            for col, off in enumerate([0,10,20,29]):
                cap.set(cv2.CAP_PROP_POS_FRAMES, start + off)
                ok, frame = cap.read()
                if not ok:
                    raise RuntimeError(f'抽帧失败：{sid} {off}')
                image = Image.fromarray(cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)).resize((320,180))
                card.paste(image,(320*col,28))
            card.save(review/f'{sid}.jpg',quality=87)
            cards.append(card)
            samples.append(dict(id=sid,match=name,start_frame=start,start_seconds=start/fps,
                                image=f'{sid}.jpg',label=None,scene=None,note='',annotator='pending'))
        cap.release()
        for page in range(0,len(cards),8):
            sheet = Image.new('RGB',(1280,208*len(cards[page:page+8])), '#101721')
            for i, card in enumerate(cards[page:page+8]):
                sheet.paste(card,(0,i*208))
            sheet.save(review/f'blind-{name}-{page//8:02d}.jpg',quality=90)
    dump(root/'samples.json',samples)
    dump(root/'protocol.json',dict(version='broadcast-status-diagnostic-v1',
        selection='预先固定：两场片头片尾/分散时点，以及660–788秒每8秒一个窗口；不依据预测挑选',
        window_frames=30,inputs='plan.json',samples='samples.json',
        labels={'SERVICE':'真实比赛发球准备/发球动作，尚未进入接发后的争球',
                'PLAY':'真实比赛中的接发后连续争球',
                'NO_PLAY':'死球、特写、休息、图表、观众、回放；回放不算实时比赛',
                'UNCERTAIN':'混合边界、仅凭抽帧不能确定直播/回放或动作阶段'},
        reference='助手盲看4帧的初筛标签，不是人类真值；人类可用视频复核并导出审批',
        metrics='仅非UNCERTAIN样本的混淆矩阵和一致率；所有不确定样本/失败都保留；唯一结果 results.json',
        quality_approved=False))


def build(root):
    plan=json.loads((root/'plan.json').read_text())
    samples=json.loads((root/'samples.json').read_text())
    series={}
    summaries={}
    for name,path in plan['videos'].items():
        series[name]=[json.loads(line) for line in (root/name/'windows.jsonl').read_text().splitlines()]
        summaries[name]=json.loads((root/name/'summary.json').read_text())
        link=root/'review'/f'{name}.mp4'
        if not link.exists():
            link.symlink_to(path)
    classes=['NO_PLAY','PLAY','SERVICE']
    confusion=np.zeros((3,3),int)
    per_match={}
    for sample in samples:
        rows=series[sample['match']]
        index=bisect.bisect_left([r['start_frame'] for r in rows],sample['start_frame'])
        row=rows[index]
        if row['start_frame']!=sample['start_frame']:
            raise ValueError('样本未匹配整场窗口')
        sample['prediction']=row['state']
        sample['confidence']=row['confidence']
        sample['start_seconds']=row['start_seconds']
        sample['end_seconds']=row['end_seconds']
        sample['probabilities']={k:row[k] for k in ['p_no_play','p_play','p_service']}
        if sample['label'] in classes:
            confusion[classes.index(sample['label']),classes.index(row['state'])]+=1
            counts=per_match.setdefault(sample['match'],dict(scored=0,consistent=0))
            counts['scored']+=1
            counts['consistent']+=int(sample['label']==row['state'])
    scored=int(confusion.sum())
    results=dict(protocol='broadcast-status-diagnostic-v1',reference='助手盲审初筛，未获人类确认',
                 total_samples=len(samples),scored_samples=scored,uncertain_or_pending=len(samples)-scored,
                 label_order=classes,confusion_rows_reference_columns_model=confusion.tolist(),
                 consistency=float(confusion.trace()/scored) if scored else None,
                 per_match=per_match,quality_approved=False,samples=samples)
    dump(root/'results.json',results)
    approval=root/'review/approval.json'
    if not approval.exists():
        dump(approval,dict(status='pending',quality_approved=False,decision=None,
                           note='助手初筛不代表人类验收；页面导出的文件需放回本目录。'))
    data=dict(plan=plan,samples=samples,series=series,summaries=summaries,results=results)
    shutil.copyfile(Path(__file__).resolve().parents[2] / 'review_tools/client.js', root/'review/review-client.js')
    template=Path(__file__).with_name('status_review.html').read_text()
    (root/'review/index.html').write_text(template.replace('__DATA__',json.dumps(data,ensure_ascii=False).replace('</','<\\/')))
    print(json.dumps({k:v for k,v in results.items() if k!='samples'},ensure_ascii=False,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['prepare','build'])
    p.add_argument('--experiment',type=Path,required=True)
    a=p.parse_args()
    (prepare if a.command=='prepare' else build)(a.experiment)
