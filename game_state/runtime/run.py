"""用登记的 SportsMOT 权重执行短片球员追踪；不是正式评测。"""
import argparse
import json
import sys
import time
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path(__file__).parent / '_upstream/Deep-EIoU'


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--video', type=Path, required=True)
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--frames', type=int, default=120)
    ap.add_argument('--device', default='cuda')
    ap.add_argument('--detector', type=Path)
    ap.add_argument('--reid', type=Path)
    args = ap.parse_args()
    if args.detector is None or args.reid is None:
        if not os.environ.get('VOLLEY_DATA_ROOT'):
            ap.error('请先加载 paths.local.sh，或同时指定 --detector 和 --reid')
        assets = Path(os.environ['VOLLEY_DATA_ROOT']) / 'shared_assets/volley3d/models'
        if args.detector is None:
            args.detector = assets / 'deep_eiou_yolox_best_ckpt.pth.tar'
        if args.reid is None:
            args.reid = assets / 'deep_eiou_sports_osnet.pth.tar-60'
    args.output = args.output.resolve()
    args.output.relative_to(ROOT / 'experiments')
    args.output.mkdir(parents=True, exist_ok=True)
    for checkpoint in [args.detector, args.reid]:
        if not checkpoint.is_file():
            raise FileNotFoundError(f'权重尚未下载完成：{checkpoint}')
    sys.path[:0] = [str(SOURCE), str(SOURCE / 'reid')]
    import cv2
    import numpy as np
    import torch
    from yolox.exp import get_exp
    from yolox.data.data_augment import preproc
    from yolox.utils import postprocess
    from tracker.Deep_EIoU import Deep_EIoU
    from torchreid.utils import FeatureExtractor
    from tools.demo import make_parser

    torch.set_num_threads(4)
    exp = get_exp(str(SOURCE / 'yolox/yolox_x_ch_sportsmot.py'), None)
    model = exp.get_model().to(args.device).eval()
    checkpoint = torch.load(args.detector, map_location='cpu', weights_only=False)
    model.load_state_dict(checkpoint['model'], strict=True)
    del checkpoint
    extractor = FeatureExtractor(model_name='osnet_x1_0', model_path=str(args.reid), device=args.device)
    cap = cv2.VideoCapture(str(args.video))
    if not cap.isOpened():
        raise ValueError('无法打开输入视频')
    fps = cap.get(cv2.CAP_PROP_FPS)
    width, height = int(cap.get(3)), int(cap.get(4))
    tracker = Deep_EIoU(make_parser().parse_args([]), frame_rate=round(fps))
    video_path = args.output / 'overlay.mp4'
    writer = cv2.VideoWriter(str(video_path), cv2.VideoWriter_fourcc(*'mp4v'), fps, (width, height))
    if not writer.isOpened():
        raise RuntimeError('无法写出叠加视频')
    rows, unique_ids, counts = [], set(), []
    start = time.monotonic()
    try:
        with torch.inference_mode():
            for frame_index in range(args.frames):
                ok, frame = cap.read()
                if not ok:
                    break
                image, ratio = preproc(frame, exp.test_size, (0.485, 0.456, 0.406), (0.229, 0.224, 0.225))
                tensor = torch.from_numpy(image).unsqueeze(0).float().to(args.device)
                output = postprocess(model(tensor), exp.num_classes, exp.test_conf, exp.nmsthre)[0]
                det = output.cpu().numpy() if output is not None else np.empty((0, 7), np.float32)
                det[:, :4] /= ratio
                det[:, [0, 2]] = det[:, [0, 2]].clip(0, width)
                det[:, [1, 3]] = det[:, [1, 3]].clip(0, height)
                det = det[(det[:, 2].astype(int) > det[:, 0].astype(int)) &
                          (det[:, 3].astype(int) > det[:, 1].astype(int))]
                if len(det):
                    crops = [cv2.cvtColor(frame[int(y1):int(y2), int(x1):int(x2)], cv2.COLOR_BGR2RGB)
                             for x1, y1, x2, y2 in det[:, :4]]
                    features = extractor(crops).cpu().numpy()
                else:
                    features = np.empty((0, 512), np.float32)
                tracks = tracker.update(det, features)
                counts.append(len(tracks))
                for track in tracks:
                    x, y, w, h = map(float, track.last_tlwh)
                    if w * h <= 10:
                        continue
                    ident = int(track.track_id)
                    unique_ids.add(ident)
                    rows.append([frame_index + 1, ident, x, y, w, h, float(track.score)])
                    color = ((ident * 71) % 200 + 55, (ident * 37) % 200 + 55, (ident * 113) % 200 + 55)
                    cv2.rectangle(frame, (int(x), int(y)), (int(x+w), int(y+h)), color, 2)
                    cv2.putText(frame, str(ident), (int(x), max(20, int(y)-4)), cv2.FONT_HERSHEY_SIMPLEX, .7, color, 2)
                writer.write(frame)
                if frame_index in (0, 30, 60, 90):
                    cv2.imwrite(str(args.output / f'frame-{frame_index:04d}.jpg'), frame)
    finally:
        cap.release()
        writer.release()
    if not counts or not rows:
        raise RuntimeError('未处理到有效视频帧或没有产生轨迹，不能标记跑通')
    with (args.output / 'tracks.txt').open('w') as f:
        for row in rows:
            f.write(','.join(map(str, row)) + ',-1,-1,-1\n')
    result = {'status': 'runtime_passed', 'quality_approved': False,
              'source_commit': '2fc7d270eec8290fda075b976b5e06683c788e1e',
              'video': str(args.video.resolve()), 'frames': len(counts), 'fps': fps,
              'track_rows': len(rows), 'unique_ids': sorted(unique_ids),
              'tracks_per_frame': counts, 'elapsed_seconds': time.monotonic() - start,
              'device': args.device, 'torch': torch.__version__, 'numpy': np.__version__,
              'detector_checkpoint': str(args.detector), 'reid_checkpoint': str(args.reid),
              'test_size': exp.test_size, 'detector_confidence': exp.test_conf,
              'note': '短片工程运行检查；ID 不是实名身份，未验证准确率、ID 切换或场地坐标。'}
    (args.output / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps({k: result[k] for k in ['status', 'frames', 'track_rows', 'elapsed_seconds']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
