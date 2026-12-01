"""作者示例诊断：准备盲审图、按作者模块推理并生成可远程保存的审阅页。"""
import argparse
from functools import lru_cache
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


@lru_cache(maxsize=8)
def frame_times(path):
    result = json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0',
        '-show_frames','-show_entries','frame=best_effort_timestamp_time','-of','json',str(path)]))
    return [float(r['best_effort_timestamp_time']) for r in result['frames']]


def windows(path):
    """原始解码帧；不经展示视频二次编码。"""
    if path.suffix == '.gif':
        with Image.open(path) as im:
            frames, times, t = [], [], 0.0
            for i in range(im.n_frames):
                im.seek(i)
                frames.append(cv2.cvtColor(np.array(im.convert('RGB')), cv2.COLOR_RGB2BGR))
                times.append(t)
                t += im.info['duration'] / 1000
                if len(frames) == 30:
                    yield i + 1 - len(frames), times[0], t, frames
                    frames, times = [], []
            if frames:
                yield im.n_frames - len(frames), times[0], t, frames
    else:
        cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 2])
        if not cap.isOpened():
            raise ValueError(f'无法解码 {path}')
        fps = cap.get(cv2.CAP_PROP_FPS)
        pts = frame_times(path)
        i, frames = 0, []
        try:
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                frames.append(frame)
                i += 1
                if len(frames) == 30:
                    yield i - len(frames), pts[i-len(frames)], pts[i] if i<len(pts) else pts[-1]+1/fps, frames
                    frames = []
            if frames:
                yield i-len(frames), pts[i-len(frames)], pts[-1]+1/fps, frames
            if i != len(pts):
                raise ValueError(f'解码帧数不完整：{path} {i}')
        finally:
            cap.release()


def prepare(exp):
    cv2.setNumThreads(1)
    review = exp / 'review'
    review.mkdir(exist_ok=True)
    upstream = ROOT / 'external-data/temporal_events/repos/volleyball_analytics'
    sources = [dict(id='poland_iran', title='作者原视频：波兰—伊朗',
                    path=str(Path(os.environ['VOLLEY_DATA_ROOT']) / 'shared_assets/temporal_events/volleyball_analytics/author_examples/tokyo2020-poland-vs-iran.mp4'),
                    overlays=False)]
    for sid, name, title in [('france_poland', '11_f1.gif', '法国—波兰'),
                             ('usa_canada', '20_2_demo.gif', '美国—加拿大'),
                             ('usa_poland', '22_2_DEMO.gif', '美国—波兰')]:
        sources.append(dict(id=sid, title='作者展示 GIF：'+title,
                            path=str(upstream/'assets/readme'/name), overlays=True))
    rows = []
    for source in sources:
        path = Path(source['path'])
        media = review / (source['id'] + '.mp4')
        if media.exists() and media.stat().st_size == 0:
            media.rename(media.with_suffix('.interrupted.mp4'))
        if not media.exists():
            if path.suffix == '.gif':
                subprocess.run(['ffmpeg', '-v', 'error', '-filter_threads', '1', '-i', str(path), '-an', '-c:v',
                                'libx264', '-threads', '2', '-crf', '18', '-pix_fmt',
                                'yuv420p', '-movflags', '+faststart', str(media)], check=True)
            else:
                media.symlink_to(path)
        source['media'] = media.name
        sheets = []
        for start, t0, t1, frames in windows(path):
            sid = f"{source['id']}-{start:05d}"
            panel = Image.new('RGB', (960, 190), 'white')
            ImageDraw.Draw(panel).text((5, 3), f'{sid} | {t0:.2f}-{t1:.2f}s | {len(frames)} frames', fill='black')
            indices = np.rint(np.linspace(0, len(frames)-1, 4)).astype(int)
            for n, index in enumerate(indices):
                img = Image.fromarray(cv2.cvtColor(frames[index], cv2.COLOR_BGR2RGB))
                img.thumbnail((240, 160))
                panel.paste(img, (n*240, 25))
            panel.save(review/(sid+'.jpg'), quality=90)
            sheets.append(panel)
            rows.append(dict(id=sid, source=source['id'], start_frame=start,
                             start_seconds=t0, end_seconds=t1, frames=len(frames),
                             full_window=len(frames)==30, image=sid+'.jpg'))
        for i in range(0, len(sheets), 8):
            page = Image.new('RGB', (960, 190*len(sheets[i:i+8])), 'white')
            for j, panel in enumerate(sheets[i:i+8]):
                page.paste(panel, (0, j*190))
            page.save(review/f"sheet-{source['id']}-{i//8}.jpg", quality=92)
    write(exp/'inputs.json', sources)
    write(exp/'samples.json', rows)
    write(exp/'source-versions.json', {
        'repository': subprocess.check_output(['git','-C',str(upstream),'rev-parse','HEAD'],text=True).strip(),
        'module': subprocess.check_output(['git','-C',str(upstream/'src/ml_manager'),'rev-parse','HEAD'],text=True).strip(),
        'runtime_patch': str(HERE/'patches/analytics.patch'),
        'gif_inference': '直接解码GIF帧；MP4只用于浏览器展示',
    })
    print(f'准备完成：{len(rows)} 窗口；请先冻结 blind-labels.json 再推理。')


def infer(exp, variants=None):
    import torch
    from transformers import VideoMAEForVideoClassification
    from torchvision.transforms import Resize
    from stream_analytics import iter_windows
    assert (exp/'blind-labels.json').is_file(), '必须先冻结助手盲审标签'
    os.environ.setdefault('YOLO_CONFIG_DIR', str(ROOT/'external-data/temporal_events/cache/ultralytics'))
    os.environ.setdefault('MPLCONFIGDIR', str(ROOT/'external-data/temporal_events/cache/matplotlib'))
    sys.path.insert(0, str(HERE/'_upstream'))
    from ml_manager.models.GameStatusClassifierModule import GameStatusClassifierModule
    from loguru import logger
    logger.remove()
    torch.set_num_threads(4)
    cv2.setNumThreads(1)
    plan = json.loads((exp/'plan.json').read_text())
    inputs = json.loads((exp/'inputs.json').read_text())
    outputs = json.loads((exp/'predictions.json').read_text()) if (exp/'predictions.json').exists() else []
    checks = json.loads((exp/'implementation-checks.json').read_text()) if (exp/'implementation-checks.json').exists() else []
    for variant, dtype, attention in [('fp32_eager',torch.float32,'eager'),
                                      ('fp16_sdpa',torch.float16,'sdpa'),
                                      ('historical_bgr_fp32',torch.float32,'eager'),
                                      ('historical_bgr_aa_false',torch.float32,'eager')]:
        if variants and variant not in variants:
            continue
        if any(o['variant']==variant for o in outputs):
            raise ValueError(f'{variant} 已有结果；禁止静默覆盖')
        print(f'开始 {variant}', flush=True)
        module = GameStatusClassifierModule(plan['model_dir'], device='cuda')
        del module.model
        module.model, loading = VideoMAEForVideoClassification.from_pretrained(
            plan['model_dir'], torch_dtype=dtype, attn_implementation=attention,
            local_files_only=True, output_loading_info=True)
        module.model.to('cuda').eval()
        checks.append(dict(variant=variant, loading=loading,
                           classifier_bias=module.model.classifier.bias.detach().float().cpu().tolist(),
                           classifier_weight_absmax=module.model.classifier.weight.abs().max().item()))
        for source in inputs:
            for start,t0,t1,frames in windows(Path(source['path'])):
                count = len(frames)
                if count < 16:
                    frames += [frames[-1]] * (16-count)
                if variant.startswith('historical_bgr'):
                    # 82bfd03 的 GameStateDetector：BGR、UniformTemporalSubsample
                    # 的向下取整索引、归一化后 torchvision Resize；无 processor 二次处理。
                    indices = torch.linspace(0, len(frames)-1, 16).long().tolist()
                    tensor = torch.from_numpy(np.stack([frames[i] for i in indices])).permute(0,3,1,2).float()/255
                    mean = torch.tensor(module.processor.image_mean)[None,:,None,None]
                    std = torch.tensor(module.processor.image_std)[None,:,None,None]
                    tensor = Resize((224,224), antialias=variant!='historical_bgr_aa_false')((tensor-mean)/std)
                    pixels = {'pixel_values':tensor.unsqueeze(0).to('cuda')}
                else:
                    pixels = module._preprocess(frames)
                with torch.inference_mode():
                    logits = module.model(**pixels).logits.float()[0]
                probs = logits.softmax(-1)
                state = module.model.config.id2label[int(probs.argmax())].upper().replace('-', '_')
                outputs.append(dict(id=f"{source['id']}-{start:05d}", variant=variant,
                                    state=state, logits=logits.cpu().tolist(), probabilities=probs.cpu().tolist()))
                if variant == 'fp32_eager' and source['id'] == 'poland_iran':
                    _, selected = next(iter_windows(Path(source['path']), start, start+count,30))
                    streamed = module.processor(selected, return_tensors='pt')['pixel_values'].to('cuda')
                    checks.append(dict(id=f"{source['id']}-{start:05d}",
                                       streaming_preprocess_absmax=(streamed-pixels['pixel_values']).abs().max().item()))
            print(f"完成 {variant}: {source['id']}", flush=True)
        del module
        torch.cuda.empty_cache()
    write(exp/'predictions.json', outputs)
    write(exp/'implementation-checks.json', checks)
    print(f'推理完成：{len(outputs)} 条；原始权重未修改。')


def report(exp):
    inputs = json.loads((exp/'inputs.json').read_text())
    rows = json.loads((exp/'samples.json').read_text())
    labels = json.loads((exp/'blind-labels.json').read_text())
    outputs = json.loads((exp/'predictions.json').read_text())
    lookup = {(o['id'],o['variant']):o for o in outputs}
    stats = {}
    for s in inputs:
        selected = [r for r in rows if r['source']==s['id'] and r['full_window'] and labels[r['id']]['state']!='UNCERTAIN']
        stats[s['id']] = dict(evaluable=len(selected),
            matches=sum(lookup[r['id'],'fp32_eager']['state']==labels[r['id']]['state'] for r in selected),
            fp16_matches=sum(lookup[r['id'],'fp16_sdpa']['state']==labels[r['id']]['state'] for r in selected),
            historical_matches=sum(lookup[r['id'],'historical_bgr_aa_false']['state']==labels[r['id']]['state'] for r in selected),
            total_full_windows=sum(r['source']==s['id'] and r['full_window'] for r in rows))
    controls = json.loads((exp/'broadcast-controls.json').read_text()) if (exp/'broadcast-controls.json').exists() else []
    result = dict(protocol='author-examples-diagnostic-v1', quality_approved=False,
                  label_author='助手视觉初筛，未经人工确认；GIF展示字样可见，不是独立真值',
                  stats=stats, controls=controls,
                  variant_disagreements=sum(lookup[r['id'],'fp32_eager']['state']!=lookup[r['id'],'fp16_sdpa']['state'] for r in rows))
    write(exp/'results.json',result)
    for r in rows:
        r.update(label=labels[r['id']], predictions=[lookup[r['id'],v] for v in ['fp32_eager','fp16_sdpa','historical_bgr_fp32','historical_bgr_aa_false']])
    review = exp/'review'
    shutil.copy2(ROOT/'review_tools/client.js', review/'review-client.js')
    if not (review/'approval.json').exists():
        write(review/'approval.json',dict(status='pending',quality_approved=False,human_labels={},notes=''))
    template=(HERE/'author_examples_review.html').read_text()
    payload=json.dumps(dict(inputs=inputs,rows=rows,result=result),ensure_ascii=False).replace('</','<\\/')
    (review/'index.html').write_text(template.replace('__PAYLOAD__',payload))
    print(json.dumps(result,ensure_ascii=False,indent=2))


def controls(exp):
    """复核此前固定六个转播失败窗；不另造整场权威分数。"""
    import torch
    from torchvision.transforms import Resize
    from transformers import VideoMAEForVideoClassification
    os.environ.setdefault('YOLO_CONFIG_DIR',str(ROOT/'external-data/temporal_events/cache/ultralytics'))
    os.environ.setdefault('MPLCONFIGDIR',str(ROOT/'external-data/temporal_events/cache/matplotlib'))
    sys.path.insert(0,str(HERE/'_upstream'))
    from ml_manager.models.GameStatusClassifierModule import GameStatusClassifierModule
    torch.set_num_threads(4)
    cv2.setNumThreads(1)
    archive=Path(os.environ['VOLLEY_DATA_ROOT']) / 'Archived/eval/20261201_temporal_events_broadcast_status'
    original=json.loads((archive/'plan.json').read_text())
    samples=json.loads((archive/'samples.json').read_text())
    selected={'women-00','women-04','women-07','men-00','men-05','men-08'}
    module=GameStatusClassifierModule(original['model_dir'],device='cuda')
    del module.model
    module.model=VideoMAEForVideoClassification.from_pretrained(original['model_dir'],torch_dtype=torch.float32,
                      attn_implementation='eager',local_files_only=True).to('cuda').eval()
    rows=[]
    for sample in samples:
        if sample['id'] not in selected:
            continue
        cap=cv2.VideoCapture(original['videos'][sample['match']],cv2.CAP_FFMPEG,[cv2.CAP_PROP_N_THREADS,2])
        cap.set(cv2.CAP_PROP_POS_FRAMES,sample['start_frame'])
        frames=[]
        for _ in range(30):
            ok,f=cap.read()
            if not ok: raise ValueError(sample['id'])
            frames.append(f)
        cap.release()
        row=dict(id=sample['id'],label=sample['label'],scene=sample['note'],predictions={})
        for variant in ['fp32_eager','historical_bgr_aa_false']:
            if variant=='fp32_eager':pixels=module._preprocess(frames)
            else:
                indices=torch.linspace(0,29,16).long().tolist()
                tensor=torch.from_numpy(np.stack([frames[i] for i in indices])).permute(0,3,1,2).float()/255
                mean=torch.tensor(module.processor.image_mean)[None,:,None,None]
                std=torch.tensor(module.processor.image_std)[None,:,None,None]
                tensor=Resize((224,224),antialias=False)((tensor-mean)/std)
                pixels={'pixel_values':tensor.unsqueeze(0).to('cuda')}
            with torch.inference_mode():logits=module.model(**pixels).logits.float()[0]
            row['predictions'][variant]=dict(state=module.model.config.id2label[int(logits.argmax())].upper().replace('-','_'),logits=logits.cpu().tolist())
        rows.append(row)
    write(exp/'broadcast-controls.json',rows)
    print(json.dumps(rows,ensure_ascii=False,indent=2))


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage',choices=['prepare','infer','controls','report'])
    parser.add_argument('--experiment',type=Path,required=True)
    parser.add_argument('--variant', action='append', help='只运行指定变体；已有结果不会覆盖')
    args=parser.parse_args()
    if args.stage == 'infer':
        infer(args.experiment.resolve(), args.variant)
    else:
        globals()[args.stage](args.experiment.resolve())
