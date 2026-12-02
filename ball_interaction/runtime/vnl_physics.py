"""VNL 人工边界辅助诊断：相机假设、端点高度与物理球路，非三维真值评测。"""
import argparse
import json
import shutil
import time
from pathlib import Path

import cv2
import numpy as np
from scipy.optimize import least_squares

if __package__:
    from .physics_solver import fit_flight
else:
    from physics_solver import fit_flight


def read(path):
    return json.loads(Path(path).read_text())


def write(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False))


def project(matrix, points):
    points = np.atleast_2d(points)
    q = np.c_[points, np.ones(len(points))] @ matrix.T
    return q[:, :2] / q[:, 2:3]


def at_height(matrix, uv, height):
    """已知高度平面与像素射线的交点；高度仍是先验/待估参数。"""
    u, v = uv
    a = np.array([matrix[0] - u * matrix[2], matrix[1] - v * matrix[2]])
    xy = np.linalg.solve(a[:, :2], -a[:, 2] * height - a[:, 3])
    return np.r_[xy, height]


def focal_from_h(h, center):
    h = np.array(h, dtype=float).copy()
    h[0] -= center[0] * h[2]
    h[1] -= center[1] * h[2]
    a, b = h[:, 0], h[:, 1]
    lhs = np.array([a[:2] @ b[:2], a[:2] @ a[:2] - b[:2] @ b[:2]])
    rhs = np.array([-a[2] * b[2], b[2] ** 2 - a[2] ** 2])
    q = float(lhs @ rhs / (lhs @ lhs))
    return q ** -.5 if q > 0 else None


def camera_from_h(h, focal, center):
    world = np.array([[6., 9., 0.], [12., 9., 0.], [6., 0., 0.], [12., 0., 0.]])
    ground = np.c_[world[:, :2], np.ones(4)] @ np.array(h).T
    uv = ground[:, :2] / ground[:, 2:3]
    k = np.array([[focal, 0., center[0]], [0., focal, center[1]], [0., 0., 1.]])
    ok, r, t = cv2.solvePnP(world, uv, k, None, flags=cv2.SOLVEPNP_ITERATIVE)
    if not ok:
        raise ValueError('PnP 未收敛')
    rotation = cv2.Rodrigues(r)[0]
    p = k @ np.c_[rotation, t]
    camera = (-rotation.T @ t).ravel()
    if camera[2] <= 0 or np.min((world @ rotation.T + t.ravel())[:, 2]) <= 0:
        raise ValueError('相机在地面以下或场地点在相机后方')
    return p, {'center_world': camera.tolist(), 'ground_fit_rmse_px': float(
        np.sqrt(np.mean(np.sum((project(p, world) - uv) ** 2, axis=1))))}


def stats(pred, truth):
    if len(pred) == 0:
        return {'n': 0, 'rmse_px': None, 'p95_px': None}
    e = np.linalg.norm(np.asarray(pred) - truth, axis=1)
    return {'n': len(e), 'rmse_px': float(np.sqrt(np.mean(e ** 2))),
            'p95_px': float(np.percentile(e, 95)), 'max_px': float(e.max())}


def solve_segment(segment, data, candidates, plan):
    fps = data['clip']['fps']
    start, end = segment['start']['frame'], segment['end']['frame']
    by_frame = {v['frame']: v for v in data['frames'] if v['valid']}
    center = plan['camera']['principal_point']
    focals = [focal_from_h(by_frame[f]['h_world_image_960'], center)
              for f in range(start, end + 1)]
    positive = [f for f in focals if f is not None]
    if not positive:
        raise ValueError('无可用正焦距估计，保留失败现场并停止')
    focal = float(np.median(positive))
    obs = {d['frame']: [d['best']['x']/2, d['best']['y']/2]
           for d in candidates if d['best'] is not None}
    # 同一批固定观测用于所有变体，时间扰动不通过删除难帧获益。
    train = [f for f in range(start+3, end-2) if f in obs and f % 2 == 0]
    holdout = [f for f in range(start+3, end-2) if f in obs and f % 2 == 1]
    if len(train) < plan['fit']['minimum_train_points'] or not holdout:
        raise ValueError('观测不足')
    lower, upper = np.asarray(segment['height_bounds']).T
    phys = plan['physical']
    variants = []

    def run(label, scale=1., shift=(0, 0), fixed=None):
        lo, hi = start + shift[0], end + shift[1]
        cameras, diagnostics = {}, []
        for f in range(lo, hi+1):
            p, diag = camera_from_h(by_frame[f]['h_world_image_960'], focal*scale, center)
            cameras[f] = p
            diagnostics.append(diag)

        def flight(heights):
            p0 = at_height(cameras[lo], segment['start']['uv'], heights[0])
            p1 = at_height(cameras[hi], segment['end']['uv'], heights[1])
            fl = fit_flight(p0, p1, (hi-lo)/fps, fps=fps, **phys)
            if not fl.optimizer_success or fl.endpoint_residual > .0001:
                raise ValueError('内部物理端点求解未通过')
            return fl

        def predict(fl, frames):
            xyz = fl.at((np.array(frames)-lo)/fps)
            return np.array([project(cameras[f], x)[0] for f, x in zip(frames, xyz)])

        def residual(heights):
            return (predict(flight(heights), train) - np.array([obs[f] for f in train])).ravel()

        opt = None
        if fixed is None:
            opt = least_squares(residual, segment['prior_heights'], bounds=(lower, upper),
                                diff_step=.001, max_nfev=100, ftol=1e-7, xtol=1e-7, gtol=1e-6)
            heights = opt.x
        else:
            heights = np.array(fixed)
        fl = flight(heights)
        frames = list(range(lo, hi+1))
        xyz = fl.at((np.array(frames)-lo)/fps)
        uv = predict(fl, frames)
        result = {'id': label, 'focal_scale': scale, 'frame_shift': list(shift),
                  'heights_m': heights.tolist(), 'height_optimized': fixed is None,
                  'optimizer_success': bool(opt.success) if opt is not None else True,
                  'height_at_bound': bool(np.any(np.minimum(abs(heights-lower), abs(upper-heights)) < .02)),
                  'train': stats(predict(fl, train), np.array([obs[f] for f in train])),
                  'holdout': stats(predict(fl, holdout), np.array([obs[f] for f in holdout])),
                  'endpoint_residual_m': fl.endpoint_residual,
                  'speed0_m_s': float(np.linalg.norm(fl.velocity0)), 'peak_z_m': float(xyz[:, 2].max()),
                  'frames': frames, 'xyz': xyz.tolist(), 'uv': uv.tolist(),
                  'ground_fit_rmse_px_max': max(d['ground_fit_rmse_px'] for d in diagnostics),
                  'camera_height_m_range': [min(d['center_world'][2] for d in diagnostics), max(d['center_world'][2] for d in diagnostics)]}
        result['endpoint_outside_court'] = [bool(x[0]<0 or x[0]>18 or x[1]<0 or x[1]>9) for x in xyz[[0,-1]]]
        result['height_outside_fit_bounds'] = bool(np.any(heights < lower) or np.any(heights > upper))
        variants.append(result)
        return result

    run('prior', fixed=segment['prior_heights'])
    base = run('fitted')
    for scale in plan['camera']['focal_scales']:
        if scale != 1:
            run(f'focal_{scale}', scale=scale)
    for side in range(2):
        for delta in plan['fit']['timing_variants']:
            shift = [0, 0]; shift[side] = delta
            # 固定拟合后的端点高度；空间像素保持不变，使用扰动帧的相机。
            run(f'time_{side}_{delta}', shift=shift, fixed=base['heights_m'])
    for side in range(2):
        for delta in plan['fit']['height_offsets_m']:
            h = base['heights_m'].copy(); h[side] += delta
            run(f'height_{side}_{delta}', fixed=h)
    base_xyz = dict(zip(base['frames'], base['xyz']))
    for v in variants:
        common = [f for f in v['frames'] if f in base_xyz]
        current = dict(zip(v['frames'], v['xyz']))
        delta = np.array([current[f] for f in common]) - np.array([base_xyz[f] for f in common])
        v['difference_from_fitted_rmse_m'] = float(np.sqrt(np.mean(np.sum(delta**2, axis=1))))
        v['difference_time_coverage'] = len(common)/len(base_xyz)
    boundaries = []
    for name in ['start', 'end']:
        e = segment[name]; f = e['frame']
        boundaries.append({**e, 'wasb_at_frame': f in obs, 'wasb_window_frames': [t for t in range(f-2,f+3) if t in obs]})
    missing, gaps, count = [], [], 0
    for f in range(start, end+1):
        if f not in obs:
            missing.append(f); count += 1
        else:
            if count: gaps.append(count)
            count = 0
    if count: gaps.append(count)
    manual = []
    for point in segment['manual_checks']:
        f = point['frame']
        manual.append({**point, 'wasb': obs.get(f), 'wasb_distance_px': float(np.linalg.norm(np.array(obs[f])-point['uv'])) if f in obs else None})
    return {'segment': segment, 'fps': fps, 'focal_px': focal,
            'positive_focal_frames': len(positive), 'focal_range_px': [min(positive), max(positive)],
            'boundaries': boundaries, 'train_frames': train, 'holdout_frames': holdout,
            'candidate_frames': end-start+1-len(missing), 'total_frames': end-start+1,
            'missing_frames': missing, 'longest_gap_frames': max(gaps, default=0),
            'manual_checks': manual, 'observations': [{'frame': f, 'uv': obs[f], 'split': 'train' if f in train else 'holdout' if f in holdout else 'boundary_context'} for f in range(start,end+1) if f in obs],
            'variants': variants}


def run(root):
    if (root/'results.json').exists():
        print('已有完整 results.json，跳过计算；更换配置请创建新实验及协议版本。', flush=True)
        return
    cv2.setNumThreads(2)
    started = time.time()
    plan, annotations = read(root/'plan.json'), read(root/'annotations.json')
    output = {'protocol': plan['protocol'], 'human_approved': False, 'segments': [],
              'limitations': plan['limitations']}
    for s in annotations['segments']:
        d = root/'clips'/s['clip']
        print(s['id'], flush=True)
        result = solve_segment(s, read(d/'projection.json'), read(d/'candidates.json'), plan)
        write(root/'segments'/f"{s['id']}.json", result)
        output['segments'].append(result)
    output['elapsed_seconds'] = time.time()-started
    write(root/'results.json', output)
    print(json.dumps([{'id': r['segment']['id'], 'variants': [{k:v[k] for k in ['id','heights_m','holdout','difference_from_fitted_rmse_m','height_at_bound']} for v in r['variants']]} for r in output['segments']], ensure_ascii=False), flush=True)


def report(root):
    review = root/'review'; review.mkdir(exist_ok=True)
    shutil.copy(Path(__file__).with_name('vnl_physics_review.html'), review/'index.html')
    shutil.copy(Path(__file__).resolve().parents[2]/'review_tools/client.js', review/'review-client.js')
    if not (review/'approval.json').exists():
        write(review/'approval.json', {'status':'pending', 'human_approved':False, 'notes':'', 'segments':{}})
    data = read(root/'results.json')
    # 逐帧截图用于可靠审阅，避免浏览器 seek 在非整数fps下落到相邻帧。
    for r in data['segments']:
        s = r['segment']; directory = review/'frames'/s['id']; directory.mkdir(parents=True, exist_ok=True)
        cap = cv2.VideoCapture(str(root/'clips'/s['clip']/'input.mp4'))
        lo, hi = s['start']['frame']-3, s['end']['frame']+3
        cap.set(cv2.CAP_PROP_POS_FRAMES,lo)
        for f in range(lo,hi+1):
            ok, im = cap.read()
            if not ok: raise RuntimeError(f'解码失败 {s["id"]} {f}')
            cv2.imwrite(str(directory/f'{f}.jpg'),cv2.resize(im,(960,540)))
        cap.release()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment', type=Path, required=True)
    parser.add_argument('stage', choices=['run','report'])
    args = parser.parse_args()
    {'run':run,'report':report}[args.stage](args.experiment)
