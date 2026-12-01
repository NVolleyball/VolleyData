"""使用 WASB 官方排球权重执行短片推理；保留候选点供人工审阅。"""
import argparse
import csv
import json
import sys
import time
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'external-data/volley3d/repos/WASB-SBDT/src'


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--video', type=Path, required=True)
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--frames', type=int, default=120)
    ap.add_argument('--device', default='cuda')
    ap.add_argument('--checkpoint', type=Path)
    args = ap.parse_args()
    if args.checkpoint is None:
        if not os.environ.get('VOLLEY_DATA_ROOT'):
            ap.error('请先加载 paths.local.sh，或指定 --checkpoint')
        args.checkpoint = Path(os.environ['VOLLEY_DATA_ROOT']) / 'shared_assets/volley3d/models/wasb_volleyball_best.pth.tar'
    args.output = args.output.resolve()
    args.output.relative_to(ROOT / 'experiments')
    args.output.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(SOURCE))
    import cv2
    import numpy as np
    import torch
    from omegaconf import OmegaConf
    from models import build_model
    from detectors.postprocessor import TracknetV2Postprocessor
    from utils.image import get_affine_transform

    torch.set_num_threads(4)
    cfg = {key: OmegaConf.load(SOURCE / f'configs/{key}/{name}.yaml')
           for key, name in [('model', 'wasb'), ('detector', 'tracknetv2'), ('dataloader', 'default')]}
    model = build_model(cfg)
    checkpoint = torch.load(args.checkpoint, map_location='cpu', weights_only=False)
    model.load_state_dict(checkpoint['model_state_dict'], strict=True)
    model.to(args.device).eval()
    processor = TracknetV2Postprocessor(cfg)
    cap = cv2.VideoCapture(str(args.video))
    if not cap.isOpened():
        raise ValueError('无法打开输入视频')
    width, height, fps = int(cap.get(3)), int(cap.get(4)), cap.get(cv2.CAP_PROP_FPS)
    trans = get_affine_transform(np.array([width/2, height/2], np.float32), max(width, height), 0, [512, 288])
    inverse = get_affine_transform(np.array([width/2, height/2], np.float32), max(width, height), 0, [512, 288], inv=1)
    affine_mats = {0: torch.from_numpy(inverse).unsqueeze(0)}
    mean = np.array([.485, .456, .406], np.float32)
    std = np.array([.229, .224, .225], np.float32)
    writer = cv2.VideoWriter(str(args.output / 'overlay.mp4'), cv2.VideoWriter_fourcc(*'mp4v'), fps, (width, height))
    if not writer.isOpened():
        raise RuntimeError('无法写出叠加视频')
    records = []
    started = time.monotonic()
    try:
        with torch.inference_mode():
            while len(records) < args.frames:
                frames = []
                for _ in range(min(3, args.frames - len(records))):
                    ok, frame = cap.read()
                    if not ok:
                        break
                    frames.append(frame)
                if not frames:
                    break
                # 尾部不足三帧只用于补足网络输入，不增加输出帧数。
                padded = frames + [frames[-1]] * (3 - len(frames))
                images = [cv2.warpAffine(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB), trans, (512, 288)) for frame in padded]
                images = [((img.astype(np.float32)/255 - mean)/std).transpose(2, 0, 1) for img in images]
                tensor = torch.from_numpy(np.concatenate(images, axis=0)).unsqueeze(0).to(args.device)
                predictions = model(tensor)
                if not all(torch.isfinite(p).all() for p in predictions.values()):
                    raise RuntimeError('模型输出包含非有限数值')
                output = processor.run(predictions, affine_mats)
                for j, frame in enumerate(frames):
                    entry = output[0][j][0]
                    candidates = [{'x': float(xy[0]), 'y': float(xy[1]), 'score': float(score)}
                                  for xy, score in zip(entry['xys'], entry['scores'])]
                    # 与上游 IntraFramePeakTracker 相同：每帧取热图连通区域分数最高的候选。
                    best = max(candidates, key=lambda p: p['score']) if candidates else None
                    index = len(records)
                    records.append({'frame': index, 'visible': best is not None, 'best': best, 'candidates': candidates})
                    for point in candidates:
                        cv2.circle(frame, (round(point['x']), round(point['y'])), 6, (255, 160, 0), 1)
                    if best:
                        cv2.circle(frame, (round(best['x']), round(best['y'])), 12, (0, 255, 255), 2)
                    cv2.putText(frame, f'WASB frame={index} candidates={len(candidates)}', (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 255), 2)
                    writer.write(frame)
                    if index in (0, 30, 60, 90):
                        cv2.imwrite(str(args.output / f'frame-{index:04d}.jpg'), frame)
    finally:
        cap.release()
        writer.release()
    if not records:
        raise RuntimeError('没有处理到视频帧')
    (args.output / 'candidates.json').write_text(json.dumps(records, ensure_ascii=False, indent=2))
    with (args.output / 'predictions.csv').open('w') as f:
        writer = csv.writer(f)
        writer.writerow(['frame', 'visible', 'x', 'y', 'blob_score'])
        for record in records:
            point = record['best'] or {}
            writer.writerow([record['frame'], int(record['visible']), point.get('x', ''), point.get('y', ''), point.get('score', '')])
    result = {'status': 'runtime_passed', 'quality_approved': False,
              'source_commit': '923462cacdeb3353b84ddebdedb3f4b7a8553b0f',
              'checkpoint': str(args.checkpoint), 'video': str(args.video.resolve()),
              'frames': len(records), 'frames_with_detection': sum(r['visible'] for r in records),
              'elapsed_seconds': time.monotonic() - started, 'device': args.device,
              'torch': torch.__version__, 'numpy': np.__version__,
              'input_wh': [512, 288], 'heatmap_threshold': .5, 'window_stride': 3,
              'note': '官方排球权重真实推理；无真值精度评价；分数为热图区域和，不是概率。'}
    (args.output / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
