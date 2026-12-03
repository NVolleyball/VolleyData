"""只补自动冲突窗端点缺失的 ViTPose 正负提示。输出与归档同坐标，原缓存只读。"""
import argparse
import os
import sys
from pathlib import Path

import cv2
import numpy as np

from net_ab_experiment import read, save


def supplement(root):
    root = root.resolve()
    plan = read(root/'plan.json')
    v21 = Path(plan['v21'])
    wham = Path(__file__).resolve().parents[2]/'external-data/volley3d/runtime/WHAM'
    vit = wham/'third-party/ViTPose'
    sys.path.insert(0,str(vit))
    from mmpose.apis import init_pose_model, inference_top_down_pose_model
    cfg = vit/'configs/body/2d_kpt_sview_rgb_img/topdown_heatmap/coco/ViTPose_huge_coco_256x192.py'
    weights = wham/'checkpoints/vitpose-h-multi-coco.pth'
    settings = read(Path(plan['paths']['wham'])/'plan.json')['configuration']
    windows = read(root/'windows.json')['clips']
    out = root/'supplemental_pose'
    out.mkdir(exist_ok=True)
    model = None
    stats = {'model':'ViTPose-H COCO 256x192','weights':str(weights.resolve()),'clips':{}}
    for cid, ws in windows.items():
        cached = set(map(tuple,np.load(v21/'inputs'/f'{cid}-keypoints.npz')['keys']))
        endpoints = {f for w in ws for f in w['before']+w['after']}
        groups = {}
        for o in read(v21/'inputs'/f'{cid}.json')['observations']:
            if o['frame'] in endpoints and (o['frame'],o['mot_id']) not in cached:
                groups.setdefault(o['frame'],[]).append(o)
        cap = cv2.VideoCapture(str(root/'clips'/cid/'input.mp4'))
        scale = np.array([cap.get(cv2.CAP_PROP_FRAME_WIDTH)/960,cap.get(cv2.CAP_PROP_FRAME_HEIGHT)/540])
        keys, poses, rejected = [],[],[]
        for f, rows in sorted(groups.items()):
            if model is None:
                model = init_pose_model(str(cfg),str(weights),device='cuda:0')
            cap.set(cv2.CAP_PROP_POS_FRAMES,f)
            ok, image = cap.read()
            if not ok:
                raise IOError((cid,f))
            people = []
            for o in rows:
                x,y,w,h = o['bbox']
                people.append({'bbox': (np.array([x,y,x+w,y+h])*np.tile(scale,2)).astype(np.float32)})
            detections,_ = inference_top_down_pose_model(model,image,person_results=people,format='xyxy',
                                                        return_heatmap=False,outputs=None)
            assert len(detections)==len(rows)
            for o,p in zip(rows,detections):
                kp = p['keypoints']
                key = (f,o['mot_id'])
                if np.isfinite(kp).all() and (kp[:,2]>settings['visibility_threshold']).sum()>=settings['minimum_joints']:
                    keys.append(key)
                    poses.append(kp)
                else:
                    rejected.append(key)
        cap.release()
        assert not set(keys)&cached
        np.savez_compressed(out/f'{cid}.npz',keys=np.asarray(keys,dtype=int).reshape(-1,2),
                            keypoints=np.asarray(poses,dtype=np.float32).reshape(-1,17,3))
        stats['clips'][cid] = {'frames':sorted(groups),'new_prompts':len(keys),'rejected':rejected}
        print(cid,stats['clips'][cid],flush=True)
    save(out/'manifest.json',stats)


if __name__ == '__main__':
    os.environ['TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD']='1'
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--experiment',type=Path,required=True)
    supplement(p.parse_args().experiment)
