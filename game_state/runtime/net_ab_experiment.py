"""冻结两段 VNL 输入、运行局部遮挡对照、复用 v2.1 的起落与接地门控。"""
import argparse
import json
import os
import subprocess
from pathlib import Path

from net_ab_windows import conflict_windows

PROTOCOL = 'vnl_net_occlusion_ab_v1'
ARCHIVE = '20261203_game_state_rally_occlusion_repair_v2'
METHODS = ['L1', 'A', 'B', 'AB']


def read(path):
    return json.loads(path.read_text())


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.new')
    tmp.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(',', ':')) + '\n')
    tmp.replace(path)


def prepare(root):
    root.mkdir(exist_ok=True, parents=True)
    archive = Path(os.environ['VOLLEY_DATA_ROOT']) / 'Archived/eval'
    v21 = archive / ARCHIVE
    old = read(v21 / 'plan.json')
    assert old['protocol'] == 'vnl_rally_tracking_v2_1'
    config = {'buffer': 3, 'exit_horizon': 30}
    plan = {'protocol': PROTOCOL, 'clips': old['clips'], 'methods': METHODS,
            'window': config, 'base_protocol': old['protocol'], 'v21': str(v21),
            'paths': old['paths'], 'repo_head': subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip(),
            'gate': {k: old[k] for k in ['grounding','filter','detector','policy','connector']},
            'inference': '仅用自动缓存与既有标定，参考边界只在评测阶段读取',
            'model_configs': ['sam/config.json', 'parts/config.json'],
            'quality_approved': False}
    if (root / 'plan.json').exists() and read(root / 'plan.json') != plan:
        raise ValueError('配置与冻结协议不同')
    save(root / 'plan.json', plan)
    parts_config = root/'parts/config.json'
    if not parts_config.exists():
        save(parts_config,read(Path(__file__).with_name('net_ab_parts_config.json')))
    windows = {}
    manifest = {}
    for clip in old['clips']:
        cid = clip['id']
        c = read(v21 / 'clips' / cid / 'result.json')
        windows[cid] = conflict_windows(c['observations'], c['variants']['L1']['players'], c['main_shot'], **config)
        files = {'video': v21/'clips'/cid/'input.mp4', 'observations': v21/'inputs'/f'{cid}.json',
                 'keypoints': v21/'inputs'/f'{cid}-keypoints.npz', 'signals': v21/'inputs'/f'{cid}-body.npz',
                 'reid_for_l1_gate': v21/'features'/f'{cid}.npz', 'frozen_result': v21/'clips'/cid/'result.json',
                 'auto_candidates': Path(old['paths']['grounding'])/'inference.json'}
        for path in files.values():
            if not path.is_file():
                raise FileNotFoundError(path)
        manifest[cid] = {k: str(v.resolve()) for k,v in files.items()}
        video = root/'clips'/cid/'input.mp4'
        video.parent.mkdir(parents=True, exist_ok=True)
        if not video.exists():
            video.symlink_to(files['video'].resolve())
        print(cid, [(w['id'],w['start'],w['end'],w['members'],w['before'],w['after'],w['reason']) for w in windows[cid]], flush=True)
    save(root/'inputs.json', {'clips': manifest, 'upstream_archives': old['paths']})
    save(root/'windows.json', {'clips': windows})


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--experiment', type=Path, required=True)
    p.add_argument('stage', choices=['prepare','run','evaluate'])
    args = p.parse_args()
    if args.stage == 'prepare':
        prepare(args.experiment)
    else:
        from net_ab_identity import run, evaluate
        (run if args.stage == 'run' else evaluate)(args.experiment)
