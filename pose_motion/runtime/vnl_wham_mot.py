"""MOT 驱动 WHAM 的固定两片对照；复用原片与基线，保留所有缺帧。"""
import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path

from vnl_wham import dump

ROOT = Path(__file__).resolve().parents[2]


def prepare(root):
    import numpy as np
    baseline = Path(os.environ['VOLLEY_DATA_ROOT']) / 'Archived/eval/20261202_pose_motion_wham_vnl'
    original = json.loads((baseline / 'plan.json').read_text())
    root.mkdir(exist_ok=True, parents=True)
    if (root / 'plan.json').exists():
        raise ValueError('配置已冻结，不能覆盖')
    plan = {'protocol': 'vnl_wham_mot_frontend_v1', 'baseline': str(baseline),
            'question': '用既有MOT身份与框直接驱动姿态前端，能否改善覆盖与模型跟人，暴露哪些遮挡失败？',
            'repo_head': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
            'selection': '沿用原两片完整407帧；目标集合按原MOT三时点画面抽查，助手给出候选而非人类确认',
            'configuration': {'visibility_threshold': 0.3, 'minimum_joints': 6, 'minimum_segment_frames': 2,
                              'gap_policy': '任何缺帧均拆段；同一MOT身份在映射中保留；不补帧、不拼不同ID',
                              'crop': 'MOT矩形最大边×1.2，连续段内中值平滑，端点nearest',
                              'mode': 'local', 'flip_eval': True, 'smplify': False},
            'limitations': ['组合前端对照：身份、框、平滑和短段阈值一起变化，非单因素消融',
                           'MOT ID和框不是身份真值；重叠时ViTPose仍可能串到邻人',
                           '两片MOT集合只作助手候选，不是通用场上人员筛选器',
                           '基线为事后几何关联，新方法为输入身份；覆盖差不能解释为身份准确率提升'],
            'clips': original['clips'], 'quality_approved': False}
    targets = {'16121_r001': list(range(2, 15)), '18949_r143': list(range(1, 14))}
    # 先冻结配置，后准备缓存与输入。
    dump(root / 'plan.json', plan)
    src = root / 'source'; src.mkdir()
    for name in ['mot_frontend.py', 'run_wham.py', 'vnl_wham_mot.py', 'build_mot_review.py', 'test_mot_frontend.py']:
        shutil.copyfile(Path(__file__).with_name(name), src / name)
    for clip in plan['clips']:
        cid = clip['id']; inp = root / 'inputs' / cid; inp.mkdir(parents=True)
        (inp / f'{cid}.mp4').symlink_to(baseline / clip['input'])
        (inp / 'tracks.txt').symlink_to(baseline / 'inputs' / cid / 'tracks.txt')
        rows = np.loadtxt(inp / 'tracks.txt', delimiter=',', ndmin=2)
        rows = rows[(rows[:, 0] >= clip['start_frame']+1) & (rows[:, 0] <= clip['end_frame']+1)]
        observations = [{'frame': int(r[0])-1-clip['start_frame'], 'mot_id': int(r[1]),
                         'bbox_xyxy': [float(r[2]), float(r[3]), float(r[2]+r[4]), float(r[3]+r[5])]} for r in rows]
        config = {**plan['configuration'], 'frames': clip['frames'], 'target_ids': targets[cid],
                  'roster_source': 'assistant_visual_candidate', 'human_confirmed': False,
                  'observations': observations}
        dump(inp / 'mot-input.json', config)


def run(root, gpu):
    plan = json.loads((root / 'plan.json').read_text())
    for clip in plan['clips']:
        folder = root / clip['id']; folder.mkdir(exist_ok=True)
        state = folder / 'run.json'
        if state.exists() and json.loads(state.read_text())['status'] == 'completed':
            continue
        with (folder / 'run.log').open('a') as log:
            subprocess.run([str(ROOT / 'external-data/volley3d/envs/wham/bin/python'), '-u',
                            str(Path(__file__).with_name('run_wham.py')), '--video', str(root / clip['input']),
                            '--output', str(folder), '--mot-input', str(root / 'inputs' / clip['id'] / 'mot-input.json')],
                           env=dict(os.environ, CUDA_VISIBLE_DEVICES=str(gpu)), cwd=ROOT,
                           stdout=log, stderr=subprocess.STDOUT, check=True)


def report(root):
    import cv2
    import numpy as np
    import joblib
    import imageio.v2 as imageio
    from build_mot_review import build
    plan = json.loads((root / 'plan.json').read_text()); baseline = Path(plan['baseline'])
    summaries = []
    for c in plan['clips']:
        cid = c['id']; folder = root / cid; result = folder / cid
        state = json.loads((folder / 'run.json').read_text()); assert state['status'] == 'completed'
        frontend = json.loads((folder / 'frontend.json').read_text())
        inputs = json.loads((root / 'inputs' / cid / 'mot-input.json').read_text())
        tracking = joblib.load(result / 'tracking_results.pth')
        outputs = joblib.load(result / 'wham_output.pkl')
        mapping = {s['segment_id']: s for s in frontend['segments']}
        emitted = set()
        for sid, val in outputs.items():
            ids = val['frame_ids']; assert np.array_equal(ids, mapping[sid]['frames'])
            assert np.all(np.diff(ids) == 1)
            emitted.update((mapping[sid]['mot_id'], int(f)) for f in ids)
        expected = {(r['mot_id'], r['frame']) for r in inputs['observations'] if r['mot_id'] in inputs['target_ids']}
        assert emitted <= expected
        old = json.loads((baseline / cid / 'associations.json').read_text())
        matched = {(r['mot_id'], r['local_frame']) for r in old if r['mot_id'] is not None} & expected
        counts = []
        for mid in inputs['target_ids']:
            wanted = {f for m, f in expected if m == mid}; got = {f for m, f in emitted if m == mid}
            counts.append({'mot_id': mid, 'mot_observations': len(wanted), 'baseline_associated_frames': sum(m == mid for m, f in matched),
                           'output_frames': len(got), 'segments': sum(s['mot_id'] == mid for s in mapping.values()),
                           'missing_source_frames': [f+c['start_frame'] for f in sorted(wanted-got)]})
        jumps = []
        for j in c['jumps']:
            keys = {(j['track_id'], f-c['start_frame']) for f in range(j['takeoff'], j['landing']+1)}
            jumps.append({**j, 'expected_frames': len(keys), 'baseline_associated_frames': len(matched & keys),
                          'output_frames': len(emitted & keys),
                          'baseline_missing_source_frames': sorted(f+c['start_frame'] for m, f in keys-matched),
                          'output_missing_source_frames': sorted(f+c['start_frame'] for m, f in keys-emitted),
                          'segments': [s['segment_id'] for s in mapping.values() if s['mot_id'] == j['track_id'] and any((j['track_id'], f) in keys for f in s['frames'])]})
        summary = {'clip': cid, 'mot_observations': len(expected), 'baseline_associated_observations': len(matched),
                   'output_observations': len(emitted), 'segments': len(mapping), 'players': counts, 'jumps': jumps,
                   'meaning': '同一MOT观测集合的覆盖诊断；基线事后关联与新输入绑定口径不同，不是身份准确率',
                   'quality_approved': False}
        dump(folder / 'diagnostics.json', summary); summaries.append(summary)
        by_frame = [[] for _ in range(c['frames'])]
        for sid, tr in tracking.items():
            for idx, f in enumerate(tr['frame_id']):
                by_frame[int(f)].append((mapping[sid]['mot_id'], sid, tr['keypoints'][idx]))
        cap = cv2.VideoCapture(str(result / 'output.mp4'))
        writer = imageio.get_writer(str(folder / 'labeled.mp4'), fps=c['fps'], codec='libx264', pixelformat='yuv420p',
                                   macro_block_size=1, ffmpeg_params=['-crf', '20', '-movflags', '+faststart'])
        evidence = folder / 'evidence'; evidence.mkdir(exist_ok=True)
        snapshots = {0, c['frames']//2, c['frames']-1}
        snapshots.update(f-c['start_frame'] for j in c['jumps'] for f in [j['takeoff'], j['landing']])
        snapshots.update(f-c['start_frame'] for j in jumps for f in j['baseline_missing_source_frames'])
        for f, poses in enumerate(by_frame):
            ok, im = cap.read(); assert ok
            sx, sy = 960/im.shape[1], 540/im.shape[0]; im = cv2.resize(im, (960, 540))
            for mid, sid, kp in poses:
                good = kp[:, 2] > .3
                pos = (kp[good, :2].min(axis=0)*[sx, sy]).astype(int)
                cv2.putText(im, f'D{mid}/S{sid}', tuple(pos), cv2.FONT_HERSHEY_SIMPLEX, .43, (0, 255, 255), 1)
            missing = sorted(m for m, t in expected-emitted if t == f)
            cv2.rectangle(im, (0, 0), (960, 35), (20, 20, 20), -1)
            cv2.putText(im, f"source {f+c['start_frame']} | D:MOT S:segment | missing {missing}", (8, 24),
                        cv2.FONT_HERSHEY_SIMPLEX, .5, (255,255,255), 1)
            writer.append_data(im[:, :, ::-1])
            if f in snapshots: cv2.imwrite(str(evidence / f'frame-{f+c["start_frame"]}.jpg'), im)
        cap.release(); writer.close()
    dump(root / 'results.json', {'protocol': plan['protocol'], 'clips': summaries, 'quality_approved': False})
    build(root)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--experiment', type=Path, required=True)
    ap.add_argument('--gpu', type=int, default=3)
    ap.add_argument('stage', choices=['prepare', 'run', 'report'])
    a = ap.parse_args(); root = a.experiment.resolve()
    if a.stage == 'run': run(root, a.gpu)
    elif a.stage == 'prepare': prepare(root)
    else: report(root)
