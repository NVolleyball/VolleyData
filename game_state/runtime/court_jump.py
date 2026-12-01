"""人工标定与跳跃物理诊断；仅消费已存在的 VNL 视频与 MOT 输出。"""
import argparse
import json
import shutil
from pathlib import Path

import cv2
import numpy as np
from scipy.signal import butter, sosfiltfilt


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def project(h, points):
    return cv2.perspectiveTransform(np.asarray(points, np.float64).reshape(1, -1, 2), h)[0]


def homography(world, image):
    return cv2.getPerspectiveTransform(np.float32(world), np.float32(image))


def linear_h(frame, anchors, world):
    fs = [a['frame'] for a in anchors]
    qs = np.asarray([a['image_quad'] for a in anchors])
    q = [[np.interp(frame, fs, qs[:, i, j]) for j in range(2)] for i in range(4)]
    return homography(world, q)


def camera_motion(gray0, gray1, h, tracks0, tracks1, config):
    """只在地面取点；排除人物、网与比分牌。失败返回 None，不静默外推。"""
    mask = np.zeros_like(gray0)
    poly = project(h, [[0, 0], [18, 0], [18, 9], [0, 9]])
    cv2.fillConvexPoly(mask, np.int32(poly), 255)
    # 网口可能覆盖地面的区域保守排除，避免把非平面网纹当作场地。
    nx0, nx1 = config['net_mask_world_x']
    net = project(h, [[nx0, 0], [nx1, 0], [nx1, 9], [nx0, 9]])
    cv2.fillConvexPoly(mask, np.int32(net), 0)
    sx0, sy0, sx1, sy1 = config['scoreboard_mask_960']
    mask[sy0:sy1, sx0:sx1] = 0  # 两段比分牌的保守并集
    padding = config['player_mask_padding_px']
    minimum = config['min_inliers']
    for row in np.concatenate([tracks0, tracks1], axis=0):
        x, y, w, ht = row[2:6] / 2
        cv2.rectangle(mask, (int(x)-padding, int(y)-padding), (int(x+w)+padding, int(y+ht)+padding), 0, -1)
    pts = cv2.goodFeaturesToTrack(gray0, config['max_features'], config['quality'], config['min_distance'], mask=mask)
    if pts is None or len(pts) < minimum:
        return None, {'features': 0 if pts is None else len(pts), 'inliers': 0}
    lk = {'winSize': tuple(config['lk_window']), 'maxLevel': config['lk_max_level']}
    nxt, st, _ = cv2.calcOpticalFlowPyrLK(gray0, gray1, pts, None, **lk)
    back, sb, _ = cv2.calcOpticalFlowPyrLK(gray1, gray0, nxt, None, **lk)
    keep = (st[:, 0] > 0) & (sb[:, 0] > 0) & (np.linalg.norm(back[:, 0]-pts[:, 0], axis=1) < config['forward_backward_max_px'])
    if keep.sum() < minimum:
        return None, {'features': len(pts), 'inliers': int(keep.sum())}
    m, inliers = cv2.findHomography(pts[keep], nxt[keep], cv2.RANSAC, config['ransac_px'])
    count = int(inliers.sum()) if inliers is not None else 0
    if m is None or count < minimum:
        return None, {'features': len(pts), 'inliers': count}
    corners = np.float64([[0, 0], [960, 0], [960, 540], [0, 540]])
    displacement = np.linalg.norm(project(m, corners)-corners, axis=1)
    if not np.isfinite(displacement).all() or displacement.max() > config['max_corner_motion_px']:
        return None, {'features': len(pts), 'inliers': count, 'rejected_motion': True}
    return m, {'features': len(pts), 'inliers': count}


def build_camera(root, clip, ann, world, config):
    anchors = ann['fit']
    lo, hi = ann['valid_frames']
    linear = {f: linear_h(f, anchors, world) for f in range(lo, hi+1)}
    rows = np.loadtxt(root/'clips'/clip['id']/'tracks.txt', delimiter=',', ndmin=2)
    per_frame = {f: rows[rows[:, 0] == f+1] for f in range(lo, hi+1)}
    cap = cv2.VideoCapture(str(root/'clips'/clip['id']/'input.mp4'))
    grays = {}
    for f in range(clip['frames']):
        ok, image = cap.read()
        if not ok:
            raise RuntimeError(f"视频提前结束：{clip['id']} / {f}")
        if lo <= f <= hi:
            grays[f] = cv2.cvtColor(cv2.resize(image, (960, 540)), cv2.COLOR_BGR2GRAY)
    cap.release()
    transforms, log = {}, []
    for f in range(lo+1, hi+1):
        m, info = camera_motion(grays[f-1], grays[f], linear[f-1], per_frame[f-1], per_frame[f], config)
        transforms[f] = m
        log.append({'frame': f, 'valid': m is not None, **info})
    result, fallback = {}, []
    for left, right in zip(anchors[:-1], anchors[1:]):
        start, end = left['frame'], right['frame']
        accumulated = {start: np.eye(3)}
        valid = all(transforms[f] is not None for f in range(start+1, end+1))
        if valid:
            for f in range(start+1, end+1):
                accumulated[f] = transforms[f] @ accumulated[f-1]
                accumulated[f] /= accumulated[f][2, 2]
            hs, he = linear[start], linear[end]
            reverse_end = np.linalg.inv(accumulated[end]) @ he
            for f in range(start, end+1):
                a = (f-start)/(end-start)
                fw = project(accumulated[f] @ hs, world)
                bw = project(accumulated[f] @ reverse_end, world)
                result[f] = homography(world, (1-a)*fw+a*bw)
        else:
            fallback.append([start, end])
            result.update({f: linear[f] for f in range(start, end+1)})
    return result, linear, per_frame, {'steps': log, 'fallback_intervals': fallback}


def stats(values):
    a = np.asarray(values, float)
    return {'count': len(a), 'mean': float(a.mean()), 'median': float(np.median(a)),
            'p95': float(np.percentile(a, 95)), 'max': float(a.max())} if len(a) else {'count': 0}


def calibration_report(root, clip, ann, cameras):
    records, scores = [], {}
    for mode, hs in cameras.items():
        pixels, meters = [], []
        for hold in ann['holdout']:
            f = hold['frame']
            w = np.asarray([p['world'] for p in hold['points']])
            p = np.asarray([p['image'] for p in hold['points']])
            pred = project(hs[f], w)
            pe = np.linalg.norm(pred-p, axis=1)
            me = np.linalg.norm(project(np.linalg.inv(hs[f]), p)-w, axis=1)
            pixels.extend(pe); meters.extend(me)
            records.append({'method': mode, 'frame': f, 'pixel_errors_960': pe.tolist(), 'ground_discrepancy_m': me.tolist()})
            if mode == 'motion_anchored':
                im = cv2.imread(str(root/'review'/'calibration'/clip['id']/f'{f:04d}.jpg'))
                for u, v in zip(p, pred):
                    cv2.circle(im, tuple(np.int32(u)), 5, (0, 255, 255), 1)
                    cv2.drawMarker(im, tuple(np.int32(v)), (255, 255, 0), cv2.MARKER_CROSS, 10, 1)
                    cv2.line(im, tuple(np.int32(u)), tuple(np.int32(v)), (0, 0, 255), 1)
                cv2.imwrite(str(root/'review'/f'holdout-{clip["id"]}-{f}.jpg'), im)
        scores[mode] = {'pixel_error_960': stats(pixels), 'ground_discrepancy_m': stats(meters)}
    return {'scores': scores, 'points': records}


def filtered_tracks(per_frame, hs, fps, config):
    lo, hi = min(hs), max(hs)
    ids = sorted({int(row[1]) for rows in per_frame.values() for row in rows})
    output = {}
    for tid in ids:
        raw = np.full((hi-lo+1, 2), np.nan)
        for f, rows in per_frame.items():
            rr = rows[rows[:, 1] == tid]
            if len(rr):
                x, y, w, h = rr[0, 2:6]/2
                raw[f-lo] = project(np.linalg.inv(hs[f]), [[x+w/2, y+h]])[0]
        filled = raw.copy()
        observed = np.where(np.isfinite(raw[:, 0]))[0]
        for a, b in zip(observed[:-1], observed[1:]):
            if 1 < b-a <= config['gap_fill_max_frames']+1:
                for i in range(a+1, b):
                    filled[i] = raw[a]+(raw[b]-raw[a])*(i-a)/(b-a)
        valid = np.where(np.isfinite(filled[:, 0]))[0]
        smooth = filled.copy()
        sos = butter(config['order'], config['cutoff_hz'], fs=fps, output='sos')
        for run in np.split(valid, np.where(np.diff(valid) > 1)[0]+1):
            if len(run) < 3:
                continue
            pad = config['edge_pad_frames']
            padded = np.pad(filled[run], ((pad, pad), (0, 0)), mode='edge')
            smooth[run] = sosfiltfilt(sos, padded, axis=0, padtype=None)[pad:-pad]
        output[tid] = {'raw': raw, 'smooth': smooth, 'corrected': smooth.copy(), 'z': np.zeros(hi-lo+1)}
    return output


def apply_jumps(trajectories, jumps, hs, fps, gravity):
    lo = min(hs)
    reports = []
    for event in jumps:
        tr = trajectories[event['track_id']]
        a, b = event['takeoff']-lo, event['landing']-lo
        if not np.isfinite(tr['smooth'][a:b+1]).all():
            raise ValueError(f"事件 {event['id']} 有无法跨越的轨迹缺失")
        t = np.arange(b-a+1)/fps
        duration = (b-a)/fps
        xy = tr['smooth'][a] + (tr['smooth'][b]-tr['smooth'][a]) * (t/duration)[:, None]
        z = gravity/2*t*(duration-t)
        tr['corrected'][a:b+1] = xy
        tr['z'][a:b+1] = z
        manual = np.array([project(np.linalg.inv(hs[f]), [p])[0] for f, p in zip([event['takeoff'], event['landing']], event['manual_feet'])])
        manual_xy = manual[0]+(manual[1]-manual[0])*(t/duration)[:, None]
        delta = np.linalg.norm(tr['smooth'][a:b+1]-xy, axis=1)
        # 边界±2帧的所有组合，保持同一标定/滤波；描述敏感性，不用于挑选最好结果。
        variants, heights = [], []
        uncertainty = event['boundary_uncertainty_frames']
        for da in range(-uncertainty, uncertainty+1):
            for db in range(-uncertainty, uncertainty+1):
                aa, bb = a+da, b+db
                if aa < 0 or bb >= len(tr['smooth']) or bb <= aa:
                    continue
                at = (a+b)/2
                endpoints = tr['smooth'][[aa, bb]]
                if np.isfinite(endpoints).all():
                    variants.append(endpoints[0]+(endpoints[1]-endpoints[0])*(at-aa)/(bb-aa))
                    heights.append(gravity*((bb-aa)/fps)**2/8)
        center = (tr['smooth'][a]+tr['smooth'][b])/2
        report = {**event, 'duration_s': duration, 'model_peak_height_m': gravity*duration**2/8,
                  'smooth_to_corrected_displacement_m': stats(delta),
                  'endpoint_continuity_m': float(max(np.linalg.norm(xy[0]-tr['smooth'][a]), np.linalg.norm(xy[-1]-tr['smooth'][b]))),
                  'manual_endpoint_discrepancy_m': np.linalg.norm(tr['smooth'][[a, b]]-manual, axis=1).tolist(),
                  'boundary_sensitivity': {'peak_height_range_m': [min(heights), max(heights)], 'max_midpoint_shift_m': float(np.linalg.norm(np.array(variants)-center, axis=1).max())},
                  'series': {'frames': list(range(event['takeoff'], event['landing']+1)), 'raw': tr['raw'][a:b+1].tolist(),
                             'smooth': tr['smooth'][a:b+1].tolist(), 'corrected': xy.tolist(), 'manual_endpoint_variant': manual_xy.tolist(), 'z_prior': z.tolist()}}
        # 稀疏原始轨迹保留 null；不可让 NaN 进入 JSON。
        report['series']['raw'] = [p if np.isfinite(p).all() else None for p in report['series']['raw']]
        reports.append(report)
    return reports


def run(root):
    plan = json.loads((root/'plan.json').read_text())
    annotations = json.loads((root/'annotations.json').read_text())
    world = annotations['world_quad']
    cv2.setNumThreads(2)
    cv2.setRNGSeed(plan['motion']['random_seed'])
    result = {'protocol': plan['protocol'], 'quality_approved': False, 'clips': [], 'jumps': []}
    for clip in plan['clips']:
        cid = clip['id']; ann = annotations['clips'][cid]
        print(f'{cid}: camera', flush=True)
        hs, linear, rows, motion = build_camera(root, clip, ann, world, plan['motion'])
        fixed = {f: linear[min(linear)] for f in hs}
        validation = calibration_report(root, clip, ann, {'fixed_first_frame': fixed, 'linear_anchors': linear, 'motion_anchored': hs})
        trajectories = filtered_tracks(rows, hs, clip['fps'], plan['filter'])
        jumps = apply_jumps(trajectories, [e for e in annotations['jumps'] if e['clip'] == cid], hs, clip['fps'], plan['jump']['gravity_m_s2'])
        lo, hi = ann['valid_frames']; frames = []
        for f in range(clip['frames']):
            entry = {'frame': f, 'valid': f in hs, 'players': []}
            if f in hs:
                entry['h_world_image_960'] = hs[f].tolist()
                for tid, tr in trajectories.items():
                    idx = f-lo
                    if not np.isfinite(tr['smooth'][idx]).all():
                        continue
                    rr = rows[f][rows[f][:, 1] == tid]
                    entry['players'].append({'id': tid, 'bbox': (rr[0, 2:6]/2).tolist() if len(rr) else None,
                        'raw': tr['raw'][idx].tolist() if np.isfinite(tr['raw'][idx]).all() else None,
                        'smooth': tr['smooth'][idx].tolist(), 'corrected': tr['corrected'][idx].tolist(),
                        'z_prior': float(tr['z'][idx]), 'gap_interpolated': len(rr) == 0})
            frames.append(entry)
        data = {'clip': clip, 'valid_frames': [lo, hi], 'frames': frames, 'jumps': jumps, 'validation': validation,
                'annotation': ann, 'motion': motion}
        write_json(root/'clips'/cid/'projection.json', data)
        result['clips'].append({'id': cid, 'frames': clip['frames'], 'valid_frames': hi-lo+1,
            'valid_range': [lo, hi], 'excluded_frames': clip['frames']-(hi-lo+1), 'track_ids': len(trajectories),
            'calibration': validation['scores'], 'motion_fallback_intervals': motion['fallback_intervals'],
            'motion_valid_steps': sum(s['valid'] for s in motion['steps']),
            'projected_observations': sum(len(r) for r in rows.values())})
        result['jumps'].extend([{k: v for k, v in e.items() if k != 'series'} for e in jumps])
        print(json.dumps(result['clips'][-1], ensure_ascii=False), flush=True)
    write_json(root/'results.json', result)
    review = root/'review'
    shutil.copyfile(Path(__file__).with_name('court_jump_review.html'), review/'index.html')
    shutil.copyfile(Path(__file__).resolve().parents[2]/'review_tools'/'client.js', review/'client.js')
    if not (review/'approval.json').exists():
        write_json(review/'approval.json', {'status': 'pending', 'clips': {c['id']: {'decision': 'pending', 'notes': ''} for c in plan['clips']}, 'notes': ''})
    for name in ['court_jump.py', 'court_jump_review.html']:
        shutil.copyfile(Path(__file__).with_name(name), root/'source'/name)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment', type=Path, required=True)
    run(parser.parse_args().experiment.resolve())
