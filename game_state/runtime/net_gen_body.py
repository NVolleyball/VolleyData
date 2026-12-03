"""将各回合的 WHAM 局部帧转为完整原片帧，沿用原实验的足点、接触及起落协议。"""
from collections import defaultdict
from pathlib import Path

import joblib
import numpy as np
from scipy.ndimage import median_filter

from auto_grounding import detect, finite_runs, support_points
from court_jump import project
from net_ab_experiment import read, save
from pose_linkage import project_camera


def cache_indices(asset, observations):
    cid = asset['id']
    source = Path(asset['wham'])
    segments = read(source / 'frontend.json')['segments']
    tracking = joblib.load(source / cid / 'tracking_results.pth')
    lookup = {(o['frame'], o['mot_id']): i for i, o in enumerate(observations)}
    return segments, tracking, lookup


def export_pose(asset, observations, path):
    segments, tracking, lookup = cache_indices(asset, observations)
    poses = {}
    for seg in segments:
        tr = tracking[seg['segment_id']]
        for i, kp in zip(tr['frame_id'], tr['keypoints']):
            key = asset['pose_start_frame'] + int(i), seg['mot_id']
            if key in lookup:
                if key in poses:
                    raise ValueError(f'重复关键点 {key}')
                poses[key] = kp
    np.savez_compressed(path, keys=np.asarray(list(poses), int).reshape(-1, 2),
                        keypoints=np.asarray(list(poses.values())).reshape(-1, 17, 3))


def export_body(asset, geo, out, ground_plan):
    cid = asset['id']
    observations = geo['observations']
    n = len(observations)
    norm_height = np.ones(n)
    raw = np.full((n, 2), np.nan)
    q = np.full((n, 2), np.nan)
    contacts = np.full((n, 4), np.nan)
    hip_conf = np.zeros(n)
    segments, tracking, lookup = cache_indices(asset, observations)
    models = joblib.load(Path(asset['wham']) / cid / 'wham_output.pkl')
    groups = defaultdict(list)
    for seg in segments:
        groups[seg['mot_id']].append(seg)
    lo, hi = geo['main_shot']
    h = {int(f): np.asarray(mat) for f, mat in geo['homographies'].items()}
    href = h[min(h, key=lambda f: abs(f - (lo+hi)//2))]
    hinv = {f: np.linalg.inv(m) for f, m in h.items()}
    tracks = []
    for mid, group in groups.items():
        size = hi-lo+1
        uv = np.full((size, 2, 2), np.nan)
        world = np.full_like(uv, np.nan)
        stable = np.full((size, 2), np.nan)
        conf = np.zeros(size)
        contact = np.full((size, 4), np.nan)
        segids = np.full(size, -1)
        valid_ids = []
        for seg in group:
            sid = seg['segment_id']
            model, tr = models[sid], tracking[sid]
            with np.load(Path(asset['contacts']) / f'contact-{sid}.npz') as c:
                if not (np.array_equal(c['frame_ids'], tr['frame_id']) and
                        np.array_equal(c['frame_ids'], model['frame_ids'])):
                    raise ValueError(f'{cid} WHAM/接触帧错位 {sid}')
                for j, i in enumerate(c['frame_ids']):
                    f = int(i) + asset['pose_start_frame']
                    row = lookup.get((f, mid))
                    if row is None:
                        continue
                    k = f-lo
                    if segids[k] != -1:
                        raise ValueError(f'{cid} WHAM分段重叠 {mid}/{f}')
                    vertices = model['verts'][j, [3216, 3387, 6617, 6787]]
                    feet = project_camera(vertices, asset['width'], asset['height'])
                    scale = np.array([960/asset['width'], 540/asset['height']])
                    uv[k] = [p[np.argmax(p[:, 1])] for p in (feet[:2], feet[2:])]
                    world[k] = project(hinv[f], uv[k]*scale)
                    kp = tr['keypoints'][j]
                    hip = kp[11:13, :2].mean(axis=0)
                    stable[k] = -np.array([project(href, world[k])[:, 1].max(),
                                           project(href, project(hinv[f], [hip*scale]))[0, 1]]) / scale[1]
                    conf[k] = kp[11:13, 2].min()
                    segids[k] = sid
                    contact[k] = c['contact'][j]
                    valid_ids.append((k, row))
        if not valid_ids:
            continue
        height = np.median([observations[i]['bbox'][3] * asset['height']/540 for _, i in valid_ids])
        for run in finite_runs(np.isfinite(stable).all(axis=1)):
            stable[run] = median_filter(stable[run], size=(3, 1), mode='nearest')
        track = dict(height=height, uv=uv, world=world, contact=contact, q=stable/height,
                     segment=segids, hip_conf=conf, fps=geo['fps'])
        points, _, _ = support_points(track, ground_plan['grounding'])
        events, _ = detect(track, ground_plan['detector'])
        tracks.append(dict(id=mid, events=[dict(takeoff=e['a']+lo, landing=e['b']+lo,
                                                score=e['score']) for e in events]))
        k, i = np.asarray(valid_ids).T
        raw[i], q[i], contacts[i], hip_conf[i], norm_height[i] = points[k], stable[k], contact[k], conf[k], height
    np.savez_compressed(out/'inputs'/f'{cid}-body.npz', raw=raw, q=q, contact=contacts,
                        hip_conf=hip_conf, height=norm_height)
    save(out/'grounding/inference.json', {'clips': [dict(id=cid, tracks=tracks)]})
