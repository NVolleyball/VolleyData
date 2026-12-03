"""WHAM-MOT 全片增量运行，复用官方特征、双向翻转评估、相机网格和 MOT 前端。"""
import argparse
import json
import os
import sys
import time
from argparse import Namespace
from collections import defaultdict
from pathlib import Path

import cv2
import joblib
import numpy as np
import torch

from net_gen_inputs import ROOT, probe, write

UPSTREAM = ROOT / 'external-data/volley3d/runtime/WHAM'


def encode(video, poses, cfg):
    """相同帧的裁人图像组成小批次；首帧初始化仍逐人调用官方实现。"""
    from lib.models.preproc.extractor import FeatureExtractor, process_image, flip_bbox, flip_kp
    extractor = FeatureExtractor(cfg.DEVICE.lower(),cfg.FLIP_EVAL)
    by_frame = defaultdict(list)
    for sid, val in poses.items():
        for i, frame in enumerate(val['frame_id']):
            by_frame[int(frame)].append((sid,i))
    cap = cv2.VideoCapture(str(video))
    width,height = int(cap.get(3)),int(cap.get(4))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    for f in range(total):
        ok, image = cap.read()
        if not ok:
            raise OSError(f'解码失败 {f}')
        rows = by_frame[f]
        for offset in range(0,len(rows),8):
            group = rows[offset:offset+8]
            crops = []
            for sid,i in group:
                val = poses[sid]
                box = val['bbox'][i]
                crop,_ = process_image(image[...,::-1],box[:2],box[2],256,256)
                crops.append(crop)
                val['flipped_bbox'].append(flip_bbox(box,width,height))
                val['flipped_keypoints'].append(flip_kp(val['keypoints'][i],width))
            normal = torch.as_tensor(np.stack(crops),device=cfg.DEVICE)
            mirrored = normal.flip((3,))
            both = extractor.model(torch.cat([normal,mirrored]),encode=True).cpu()
            for j,(sid,i) in enumerate(group):
                poses[sid]['features'].append(both[j:j+1])
                poses[sid]['flipped_features'].append(both[len(group)+j:len(group)+j+1])
                if i == 0:
                    extractor.predict_init(normal[j:j+1],poses,sid,flip_eval=False)
                    extractor.predict_init(mirrored[j:j+1],poses,sid,flip_eval=True)
        if f%100==0:
            print(f'HMR2 {f}/{total}',flush=True)
    cap.release()
    return extractor.process(poses)


def compute(video, out, mot):
    cid = out.name
    out.mkdir(parents=True,exist_ok=True)
    dst = out/cid
    dst.mkdir(exist_ok=True)
    record = dict(video=str(video),mot_input=str(mot),**probe(video),mode='local',flip_eval=True,
                  smplify=False,quality_approved=False,started_unix=time.time(),status='running')
    write(out/'run.json',record)
    sys.path[:0] = [str(UPSTREAM),str(UPSTREAM/'third-party/ViTPose'),str(ROOT/'pose_motion/runtime')]
    os.chdir(UPSTREAM)
    from configs.config import get_cfg_defaults
    from mot_frontend import make_detector
    from lib.models import build_network, build_body_model
    import demo
    cfg = get_cfg_defaults()
    cfg.merge_from_file('configs/yamls/demo.yaml')
    torch.set_num_threads(3)
    cv2.setNumThreads(1)
    try:
        if not (dst/'tracking_results.pth').exists():
            cache = out/'pose-segments.pkl'
            with torch.no_grad():
                if cache.is_file():
                    poses = joblib.load(cache)
                else:
                    cap = cv2.VideoCapture(str(video))
                    detector = make_detector(mot,out/'frontend.json',record['frames'])(cfg.DEVICE.lower())
                    for f in range(record['frames']):
                        ok,im = cap.read()
                        if not ok:
                            raise OSError(f'解码失败 {f}')
                        detector.track(im,record['fps'],record['frames'])
                        if f%100==0:
                            print(f'ViTPose {f}/{record["frames"]}',flush=True)
                    cap.release()
                    poses = detector.process(record['fps'])
                    # 官方前端使用函数局部定义的 lambda 默认工厂，转为可复用的顶层工厂。
                    poses = {sid:defaultdict(list, val) for sid,val in poses.items()}
                    joblib.dump(poses,cache.with_suffix('.partial'))
                    cache.with_suffix('.partial').replace(cache)
                    del detector
                    torch.cuda.empty_cache()
                tracks = encode(video,poses,cfg)
                slam = np.zeros((record['frames'],7))
                slam[:,3] = 1
                joblib.dump(slam,dst/'slam_results.pth')
                joblib.dump(tracks,dst/'tracking_results.partial')
                (dst/'tracking_results.partial').replace(dst/'tracking_results.pth')
                del poses,tracks
                torch.cuda.empty_cache()
        if not (dst/'wham_output.pkl').exists():
            model = build_network(cfg,build_body_model(cfg.DEVICE,cfg.TRAIN.BATCH_SIZE*cfg.DATASET.SEQLEN))
            model.eval()
            demo.args = Namespace(run_smplify=False)
            demo.run(cfg,str(video),str(dst),model,run_global=False,save_pkl=True,visualize=False)
            del model
        values = joblib.load(dst/'wham_output.pkl')
        expected = {s['segment_id']:s['frames'] for s in json.loads((out/'frontend.json').read_text())['segments']}
        if set(values)!=set(expected):
            raise ValueError(f'{cid} 的 WHAM 段不完整')
        regressor = np.load(UPSTREAM/'dataset/body_models/J_regressor_wham.npy')
        covered = set()
        for sid, val in values.items():
            ids = val['frame_ids']
            if not np.array_equal(ids,expected[sid]) or not all(np.isfinite(v).all() for v in val.values()):
                raise ValueError(f'{cid}/{sid} 帧或网格无效')
            joints = np.einsum('jv,fvc->fjc',regressor,val['verts'],optimize=True)
            np.savez_compressed(dst/f'joints-camera-{sid}.npz',joints=joints,frame_ids=ids,
                                wrists=joints[:,[9,10]],ankles=joints[:,[15,16]])
            covered.update(ids.tolist())
        record.update(status='completed',segments=len(values),covered_frames=len(covered),
                      result_dir=str(dst),all_values_finite=True)
    except BaseException as e:
        record.update(status='failed',error=repr(e))
        raise
    finally:
        record.update(finished_unix=time.time(),elapsed_seconds=time.time()-record['started_unix'])
        write(out/'run.json',record)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for name in ['video','output','mot-input']:
        p.add_argument('--'+name,required=True,type=Path)
    a = p.parse_args()
    compute(a.video.resolve(),a.output.resolve(),a.mot_input.resolve())
