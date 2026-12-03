"""对进入同一比较的观测提取 L1 接地身份门控所需的原版 OSNet 特征。"""
import argparse
from collections import defaultdict
import os
from pathlib import Path
import sys

import cv2
import numpy as np

from net_ab_experiment import read
from rally_occlusion_features import crop_box, unit


def extract(source, cid):
    import torch
    upstream = Path(__file__).with_name('_upstream')/'Deep-EIoU'
    sys.path[:0] = [str(upstream), str(upstream/'reid')]
    from torchreid.utils import FeatureExtractor
    torch.set_num_threads(3)
    weights = Path(os.environ['VOLLEY_DATA_ROOT'])/'shared_assets/volley3d/models/deep_eiou_sports_osnet.pth.tar-60'
    model = FeatureExtractor(model_name='osnet_x1_0', model_path=str(weights), device='cuda')
    obs = read(source/'inputs'/f'{cid}.json')['observations']
    by_frame = defaultdict(list)
    for i, row in enumerate(obs):
        by_frame[row['frame']].append((i, row))
    cap = cv2.VideoCapture(str(source/'clips'/cid/'input.mp4'))
    emb = np.zeros((len(obs), 512), np.float32)
    crops, ids = [], []
    def flush():
        if crops:
            emb[ids] = unit(model(crops).cpu().numpy())
            crops.clear()
            ids.clear()
    frame = 0
    with torch.inference_mode():
        while frame <= max(by_frame):
            ok, image = cap.read()
            if not ok:
                raise IOError((cid, frame))
            scale = np.tile([image.shape[1]/960, image.shape[0]/540], 2)
            for i, row in by_frame.get(frame, []):
                crop, _ = crop_box(image, np.array(row['bbox'])*scale)
                if not crop.size:
                    raise ValueError((cid, frame, row['mot_id']))
                crops.append(cv2.cvtColor(crop, cv2.COLOR_BGR2RGB))
                ids.append(i)
                if len(ids) == 64:
                    flush()
            frame += 1
        flush()
    cap.release()
    if not np.allclose(np.linalg.norm(emb, axis=1), 1, atol=1e-5):
        raise ValueError('外观观测缺失')
    np.savez_compressed(source/'features'/f'{cid}.npz',
                        keys=[[r['frame'], r['mot_id']] for r in obs], global_reid=emb)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source', type=Path)
    p.add_argument('cid')
    args = p.parse_args()
    extract(args.source, args.cid)
