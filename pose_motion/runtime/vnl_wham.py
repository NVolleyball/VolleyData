"""VNL 连续主镜头 WHAM 实验：冻结输入、运行、与既有 MOT 关联及诊断。"""
import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')


def prepare(root):
    import cv2
    court = Path(os.environ['VOLLEY_DATA_ROOT']) / 'Archived/eval/20261201_game_state_court_jump'
    ann = json.loads((court / 'annotations.json').read_text())
    original = json.loads((court / 'plan.json').read_text())
    root.mkdir(parents=True, exist_ok=True)
    if (root / 'plan.json').exists():
        raise ValueError('配置已冻结；请使用现有实验或指定新目录')
    plan = {
        'protocol': 'vnl_wham_pose_diagnostic_v1', 'date': '2026-12-02',
        'question': 'WHAM在真实VNL连续主镜头中的覆盖、手脚贴合，以及与既有球员轨迹的关联是否支持后续场地融合',
        'repo_head': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
        'source_court': str(court),
        'selection': '沿用已标定的男女排两片全部有效主镜头，事先固定；不按人体结果挑选',
        'frame_convention': '零起始；source_frame=local_frame+start_frame；MOT帧号减1',
        'mode': 'local', 'smpl_gender': 'neutral', 'flip_eval': True, 'smplify': False,
        'association': {'minimum_iou': 0.2, 'minimum_margin': 0.05,
                        'description': '逐帧按可信2D关节外接矩形与Deep-EIoU框做Hungarian匹配；低IoU或行/列歧义保留为未关联；非身份真值'},
        'limitations': ['无三维真值；重投影差异仅是前后端一致性', '相机坐标不是球场坐标',
                       '官方前端删除少于30个观测的轨迹；原始结果全部保留',
                       '主镜头裁片不覆盖完整回合，切镜前后均未推断',
                       '既有起落标签由assistant_visual给出，未经人工逐项验收'],
        'clips': [], 'quality_approved': False,
    }
    for c in original['clips']:
        cid = c['id']; lo, hi = ann['clips'][cid]['valid_frames']
        target = root / 'inputs' / cid
        target.mkdir(parents=True)
        source = court / 'clips' / cid / 'input.mp4'
        (target / 'source.mp4').symlink_to(source)
        (target / 'tracks.txt').symlink_to(court / 'clips' / cid / 'tracks.txt')
        dest = target / f'{cid}.mp4'
        clip = {'id': cid, 'title': c['title'], 'start_frame': lo, 'end_frame': hi,
                'frames': hi-lo+1, 'fps': c['fps'], 'source_start_seconds': c['start_seconds'],
                'source_video': str(source), 'input': str(dest.relative_to(root)),
                'jumps': [j for j in ann['jumps'] if j['clip'] == cid]}
        plan['clips'].append(clip)
    # 运行前先落盘配置和源码来源。
    dump(root / 'plan.json', plan)
    snapshot = root / 'source'; snapshot.mkdir()
    for name in ['vnl_wham.py', 'run_wham.py', 'build_wham_review.py']:
        shutil.copyfile(Path(__file__).with_name(name), snapshot / name)
    shutil.copyfile(court / 'annotations.json', snapshot / 'court-annotations.json')
    for c in plan['clips']:
        subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-i', c['source_video'],
                        '-vf', f"trim=start_frame={c['start_frame']}:end_frame={c['end_frame']+1},setpts=PTS-STARTPTS",
                        '-an', '-c:v', 'libx264', '-crf', '18', '-pix_fmt', 'yuv420p',
                        '-threads', '4', '-movflags', '+faststart', str(root / c['input'])], check=True)
        cap = cv2.VideoCapture(str(root / c['input']))
        assert int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) == c['frames']
        assert abs(cap.get(cv2.CAP_PROP_FPS)-c['fps']) < 1e-4
        cap.release()
    dump(root / 'inputs.json', plan['clips'])


def run(root, gpu):
    plan = json.loads((root / 'plan.json').read_text())
    env = dict(os.environ, CUDA_VISIBLE_DEVICES=str(gpu))
    for c in plan['clips']:
        output = root / c['id']; output.mkdir(exist_ok=True)
        state = output / 'run.json'
        if state.exists() and json.loads(state.read_text())['status'] == 'completed':
            continue
        with (output / 'run.log').open('a') as log:
            subprocess.run([str(ROOT / 'external-data/volley3d/envs/wham/bin/python'), '-u',
                            str(Path(__file__).with_name('run_wham.py')), '--video', str(root / c['input']),
                            '--output', str(output), '--mode', 'local'], env=env, stdout=log,
                           stderr=subprocess.STDOUT, check=True, cwd=ROOT)


def associate(boxes, mot, minimum_iou, minimum_margin):
    """双方唯一匹配；存在可竞争的候选时宁可保留未关联。"""
    import numpy as np
    from scipy.optimize import linear_sum_assignment
    if not len(boxes) or not len(mot):
        return []
    a = np.asarray(boxes); b = np.asarray(mot)
    inter = np.maximum(0, np.minimum(a[:, None, 2:], b[None, :, 2:]) -
                       np.maximum(a[:, None, :2], b[None, :, :2])).prod(axis=2)
    area_a = np.maximum(0, a[:, 2:]-a[:, :2]).prod(axis=1)
    area_b = np.maximum(0, b[:, 2:]-b[:, :2]).prod(axis=1)
    iou = inter / np.maximum(area_a[:, None]+area_b[None, :]-inter, 1e-8)
    ii, jj = linear_sum_assignment(-iou)
    matches = []
    for i, j in zip(ii, jj):
        alt = max(np.max(np.delete(iou[i], j), initial=0), np.max(np.delete(iou[:, j], i), initial=0))
        score = float(iou[i, j]); margin = score-float(alt)
        matches.append({'pose_index': int(i), 'mot_index': int(j), 'iou': score, 'margin': margin,
                        'accepted': score >= minimum_iou and margin >= minimum_margin})
    return matches


def report(root):
    import cv2
    import joblib
    import numpy as np
    import imageio.v2 as imageio
    from build_wham_review import build
    plan = json.loads((root / 'plan.json').read_text())
    summary = []
    pending = []
    for c in plan['clips']:
        folder = root / c['id']; result = folder / c['id']
        state = json.loads((folder / 'run.json').read_text()) if (folder / 'run.json').exists() else {'status': 'not_started'}
        if state['status'] != 'completed':
            pending.append({'clip': c['id'], 'status': state['status']})
            continue
        tracking = joblib.load(result / 'tracking_results.pth')
        mot = np.loadtxt(root / 'inputs' / c['id'] / 'tracks.txt', delimiter=',', ndmin=2)
        by_frame = [[] for _ in range(c['frames'])]
        focal = np.hypot(state['width'], state['height'])
        for sid, tr in tracking.items():
            joints = np.load(result / f'joints-camera-{sid}.npz')
            assert np.array_equal(joints['frame_ids'], tr['frame_id'])
            for idx, f in enumerate(tr['frame_id']):
                kp = tr['keypoints'][idx]
                good = kp[:, 2] > 0.3
                box = np.r_[kp[good, :2].min(axis=0), kp[good, :2].max(axis=0)]
                xyz = joints['joints'][idx, :17]
                uv = xyz[:, :2] / xyz[:, 2:3] * focal + [state['width']/2, state['height']/2]
                by_frame[int(f)].append({'id': int(sid), 'keypoints': kp, 'box': box,
                                        'projected': uv, 'wrists_camera_m': joints['wrists'][idx]})
        records = []; confidences = []; residuals = []; accepted = 0; mot_count = 0
        snapshot_frames = sorted(set([0, c['frames']-1] +
            [f-c['start_frame'] for j in c['jumps'] for f in [j['takeoff'], (j['takeoff']+j['landing'])//2, j['landing']]]))
        evidence = folder / 'evidence'; evidence.mkdir(exist_ok=True)
        cap = cv2.VideoCapture(str(root / c['input']))
        writer = imageio.get_writer(str(folder / 'association.mp4'), fps=c['fps'], codec='libx264',
                                    pixelformat='yuv420p', macro_block_size=1,
                                    ffmpeg_params=['-crf', '20', '-movflags', '+faststart'])
        for f, poses in enumerate(by_frame):
            ok, im = cap.read(); assert ok
            frame = f+c['start_frame']; rows = mot[mot[:, 0] == frame+1]
            mot_count += len(rows)
            boxes = np.c_[rows[:, 2:4], rows[:, 2:4]+rows[:, 4:6]]
            matches = associate([p['box'] for p in poses], boxes,
                                plan['association']['minimum_iou'], plan['association']['minimum_margin'])
            lookup = {m['pose_index']: m for m in matches}
            im = cv2.resize(im, (960, 540)); scale = np.array([960/state['width'], 540/state['height']])
            for row, box in zip(rows, boxes):
                x1, y1, x2, y2 = (box*np.tile(scale, 2)).astype(int)
                cv2.rectangle(im, (x1, y1), (x2, y2), (90, 90, 90), 1)
            for pi, p in enumerate(poses):
                match = lookup.get(pi); tid = None
                if match and match['accepted']:
                    tid = int(rows[match['mot_index'], 1]); accepted += 1
                record = {'local_frame': f, 'source_frame': frame, 'wham_id': p['id'], 'mot_id': tid,
                          'association': match, 'wrists_camera_m': p['wrists_camera_m'].tolist(),
                          'wrists_2d': p['keypoints'][[9, 10]].tolist()}
                records.append(record)
                kp = p['keypoints']; uv = p['projected']
                valid = (kp[[9, 10], 2] > 0.3)
                residuals.extend((np.linalg.norm(uv[[9, 10]]-kp[[9, 10], :2], axis=1)*960/state['width'])[valid].tolist())
                confidences.extend(kp[[9, 10], 2].tolist())
                color = (0, 230, 120) if tid is not None else (0, 150, 255)
                pos = (p['box'][:2]*scale).astype(int)
                cv2.putText(im, f"W{p['id']} / D{tid if tid is not None else '?'}", tuple(pos), cv2.FONT_HERSHEY_SIMPLEX, .38, color, 1)
                for j in [9, 10, 15, 16]:
                    if kp[j, 2] > .3:
                        pt = tuple((kp[j, :2]*scale).astype(int))
                        cv2.circle(im, pt, 3, color, -1)
                    if np.isfinite(uv[j]).all() and (abs(uv[j]) < 10000).all():
                        pt = tuple((uv[j]*scale).astype(int))
                        cv2.drawMarker(im, pt, (255, 255, 255), cv2.MARKER_CROSS, 7, 1)
            cv2.rectangle(im, (0, 0), (960, 42), (20, 20, 20), -1)
            cv2.putText(im, f"{c['id']} source {frame} / local {f} | W:WHAM D:Deep-EIoU | dot:2D cross:3D projection", (8, 24), cv2.FONT_HERSHEY_SIMPLEX, .48, (255, 255, 255), 1)
            writer.append_data(im[:, :, ::-1])
            if f in snapshot_frames:
                cv2.imwrite(str(evidence / f'frame-{frame}.jpg'), im)
        cap.release(); writer.close()
        associations = []
        for sid in sorted(tracking):
            rr = [r for r in records if r['wham_id'] == sid]
            counts = {tid: sum(r['mot_id'] == tid for r in rr) for tid in sorted({r['mot_id'] for r in rr if r['mot_id'] is not None})}
            associations.append({'wham_id': int(sid), 'frames': len(rr), 'matched_frames_by_mot': counts,
                                 'unmatched_frames': sum(r['mot_id'] is None for r in rr)})
        jump_coverage = []
        for j in c['jumps']:
            expected = range(j['takeoff'], j['landing']+1)
            rr = [r for r in records if r['mot_id'] == j['track_id'] and r['source_frame'] in expected]
            jump_coverage.append({**j, 'matched_frames': len(rr), 'expected_frames': len(expected),
                                  'wham_ids': sorted({r['wham_id'] for r in rr}),
                                  'missing_source_frames': sorted(set(expected)-{r['source_frame'] for r in rr})})
        metrics = {'clip': c['id'], 'frames': c['frames'], 'wham_tracks': len(tracking),
                   'pose_observations': len(records), 'mot_observations': mot_count,
                   'accepted_associations': accepted, 'unassociated_pose_observations': len(records)-accepted,
                   'wrist_confidence_above_03_fraction': float(np.mean(np.array(confidences) > .3)),
                   'wrist_projection_disagreement_px_960': {'median': float(np.median(residuals)), 'p90': float(np.percentile(residuals, 90))},
                   'tracks': associations, 'jumps': jump_coverage,
                   'meaning': '数量与内部一致性诊断，不是召回率、身份准确率或三维精度', 'quality_approved': False}
        dump(folder / 'associations.json', records)
        dump(folder / 'diagnostics.json', metrics)
        summary.append(metrics)
    dump(root / 'results.json', summary)
    dump(root / 'report-status.json', {'status': 'partial' if pending else 'completed', 'pending': pending,
                                      'completed_clips': [m['clip'] for m in summary], 'quality_approved': False})
    build(root)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--experiment', type=Path, required=True)
    ap.add_argument('--gpu', type=int, default=3)
    ap.add_argument('stage', choices=['prepare', 'run', 'report'])
    args = ap.parse_args(); root = args.experiment.resolve()
    if args.stage == 'prepare': prepare(root)
    elif args.stage == 'run': run(root, args.gpu)
    else: report(root)
