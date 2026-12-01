"""两个候选项目的离线最小入口；结果只证明运行，不代表质量验收。"""
import argparse
import json
from pathlib import Path
import sys
import time

import cv2
import numpy as np
import torch

HERE = Path(__file__).resolve().parent


def read_frames(path, limit):
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise ValueError(f'无法读取视频：{path}')
    fps = cap.get(cv2.CAP_PROP_FPS)
    frames = []
    while len(frames) < limit:
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(frame)
    cap.release()
    if not frames or fps <= 0:
        raise ValueError('视频无可解码帧或帧率无效')
    return frames, fps


def spot(args):
    sys.path.insert(0, str(HERE / '_upstream/spot'))
    from train_e2e_spatial import E2EModel
    from torchvision.transforms import v2

    if args.smoke:
        cfg = dict(classes=['block', 'receive', 'score', 'serve', 'set', 'spike'],
                   feature_arch='rny008_gsm', temporal_arch='deeper_gru', clip_len=16)
    else:
        if not args.checkpoint or not args.config:
            raise ValueError('真实推理必须显式提供 --checkpoint 和 --config，不能猜测类别顺序')
        cfg = json.loads(args.config.read_text())
    classes = cfg['classes']
    model = E2EModel(len(classes) + 1, cfg['feature_arch'], cfg['temporal_arch'],
                     cfg['clip_len'], 'rgb', device=args.device,
                     predict_location=True, backbone_pretrained=False)
    if args.checkpoint:
        model.load(torch.load(args.checkpoint, map_location=args.device, weights_only=True))
    if args.video:
        frames, fps = read_frames(args.video, args.max_frames)
    elif args.smoke:
        frames = [np.zeros((224, 398, 3), np.uint8) for _ in range(cfg['clip_len'])]
        fps = 25
    else:
        raise ValueError('真实推理必须提供 --video')
    transform = v2.Compose([v2.Resize((224, 398)), v2.ToDtype(torch.float32, scale=True),
                            v2.Normalize(mean=[.485, .456, .406], std=[.229, .224, .225])])
    predictions = []
    for start in range(0, len(frames), cfg['clip_len']):
        window = frames[start:start + cfg['clip_len']]
        valid = len(window)
        window += [window[-1]] * (cfg['clip_len'] - valid)
        seq = torch.stack([torch.from_numpy(cv2.cvtColor(f, cv2.COLOR_BGR2RGB)).permute(2, 0, 1)
                           for f in window])
        seq = transform(seq).unsqueeze(0)
        _, scores, coords = model.predict(seq)
        if not np.isfinite(scores).all() or not np.isfinite(coords).all():
            raise ValueError('模型输出包含非有限值')
        if not np.allclose(scores.sum(-1), 1, atol=1e-4):
            raise ValueError('分类概率未归一化')
        if np.any(coords < 0) or np.any(coords > 1):
            raise ValueError('坐标超出归一化范围')
        for i in range(valid):
            predictions.append(dict(frame=start+i, time_seconds=(start+i)/fps,
                                    probabilities=scores[0, i].tolist(), xy=coords[0, i].tolist()))
    backward = None
    if args.smoke:
        # 使用真实网络验证反向传播；此一步不是训练结果或模型权重交付。
        model._model.train()
        output = model._model(seq.to(args.device))
        labels = torch.zeros((1, cfg['clip_len']), device=args.device, dtype=torch.long)
        loss = torch.nn.functional.cross_entropy(output['im_feat'].transpose(1, 2), labels)
        loss = loss + output['loc_feat'].square().mean()
        loss.backward()
        gradients = [p.grad for p in model._model.parameters() if p.grad is not None]
        if not gradients or not all(torch.isfinite(g).all() for g in gradients):
            raise ValueError('反向传播梯度无效')
        backward = dict(loss=float(loss.detach()), parameters_with_grad=len(gradients))
    return dict(mode='random_weights_smoke' if args.smoke else 'checkpoint_inference',
                config=cfg, classes=['background'] + classes, fps=fps,
                preprocessing='resize_224x398_imagenet_normalize',
                window_policy='nonoverlap_repeat_last_padding_no_event_nms',
                frames_read=len(frames), predictions=predictions, backward_check=backward)


def analytics(args):
    sys.path.insert(0, str(HERE / '_upstream'))
    from ml_manager.models.GameStatusClassifierModule import GameStatusClassifierModule
    from transformers import VideoMAEConfig, VideoMAEForVideoClassification, VideoMAEImageProcessor

    if not args.model_dir:
        if not args.smoke:
            raise ValueError('真实推理必须提供 --model-dir')
        # 小型随机模型仅检查上游预处理与推理接口，不替代作者训练模型。
        model_dir = args.output.parent / 'synthetic-videomae'
        cfg = VideoMAEConfig(image_size=224, num_frames=16, hidden_size=96,
                             num_hidden_layers=1, num_attention_heads=4, intermediate_size=192,
                             num_labels=3, id2label={0:'no-play', 1:'play', 2:'service'},
                             label2id={'no-play':0, 'play':1, 'service':2})
        VideoMAEForVideoClassification(cfg).save_pretrained(model_dir)
        VideoMAEImageProcessor().save_pretrained(model_dir)
    else:
        model_dir = args.model_dir
    model = GameStatusClassifierModule(str(model_dir), device=args.device)
    if args.video:
        frames, fps = read_frames(args.video, args.max_frames)
    elif args.smoke:
        frames = [np.zeros((224, 398, 3), np.uint8) for _ in range(16)]
        fps = 25
    else:
        raise ValueError('真实推理必须提供 --video')
    predictions = []
    for start in range(0, len(frames), model.num_frames):
        window = frames[start:start+model.num_frames]
        valid = len(window)
        window += [window[-1]] * (model.num_frames - valid)
        # 直接调用会抛错的内部步骤，避免 classify() 将运行异常吞成 UNKNOWN。
        inputs = model._preprocess(window)
        state, confidence = model._infer(inputs)
        if state.name == 'UNKNOWN' or not np.isfinite(confidence):
            raise ValueError(f'分类失败：{state}, {confidence}')
        predictions.append(dict(start_frame=start, end_frame_exclusive=start+valid,
                                start_seconds=start/fps, end_seconds=(start+valid)/fps,
                                state=state.name, confidence=confidence))
    return dict(mode='random_weights_smoke' if args.smoke else 'checkpoint_inference',
                model_dir=str(model_dir), classes=model.model.config.id2label,
                window_policy='nonoverlap_16_frames_repeat_last_padding',
                frames_read=len(frames), fps=fps, predictions=predictions)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('project', choices=['spot', 'analytics'])
    p.add_argument('--smoke', action='store_true', help='显式使用随机权重做运行检查')
    p.add_argument('--video', type=Path)
    p.add_argument('--checkpoint', type=Path)
    p.add_argument('--config', type=Path)
    p.add_argument('--model-dir', type=Path)
    p.add_argument('--device', choices=['cuda', 'cpu'], default='cuda')
    p.add_argument('--max-frames', type=int, default=64)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    if args.max_frames <= 0:
        p.error('--max-frames 必须大于 0')
    if args.smoke and (args.checkpoint or args.model_dir):
        p.error('--smoke 不可与训练权重一起使用')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    torch.manual_seed(0)
    np.random.seed(0)
    torch.set_num_threads(4)
    start = time.perf_counter()
    result = (spot if args.project == 'spot' else analytics)(args)
    if args.device == 'cuda':
        torch.cuda.synchronize()
    result.update(project=args.project, device=args.device, torch_version=torch.__version__,
                  elapsed_seconds=time.perf_counter()-start, quality_approved=False,
                  video=str(args.video) if args.video else None,
                  checkpoint=str(args.checkpoint) if args.checkpoint else None)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False)+'\n')
    print(f'运行检查完成：{args.output}；mode={result["mode"]}，不代表质量验收通过。')


if __name__ == '__main__':
    main()
