"""从固定上游生成独立 WHAM 运行副本，记录兼容补丁并挂接共享资产。"""
import difflib
import json
import re
import shutil
import subprocess
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / 'external-data/volley3d/repos/WHAM'
DST = ROOT / 'external-data/volley3d/runtime/WHAM'

def main():
    assets = Path(os.environ['VOLLEY_DATA_ROOT']) / 'shared_assets/volley3d'
    revision = subprocess.check_output(['git', '-C', str(SRC), 'rev-parse', 'HEAD'], text=True).strip()
    assert revision == '2b54f7797391c94876848b905ed875b154c4a295'
    if not DST.exists():
        shutil.copytree(SRC, DST, ignore=shutil.ignore_patterns('.git', '__pycache__'))
    patches = []
    for relative in ['lib/models/__init__.py', 'lib/models/preproc/backbone/hmr2.py']:
        original = (SRC / relative).read_text()
        changed = original.replace('torch.load(cfg.TRAIN.CHECKPOINT)', 'torch.load(cfg.TRAIN.CHECKPOINT, weights_only=False)')
        changed = changed.replace("torch.load(checkpoint_pth, map_location='cpu')", "torch.load(checkpoint_pth, map_location='cpu', weights_only=False)")
        changed = changed.replace('network.load_state_dict(model_state_dict, strict=False)',
            "loaded = network.load_state_dict(model_state_dict, strict=False)\n        logger.info(f'WHAM checkpoint keys: {loaded}')\n        assert not ((set(loaded.missing_keys) - set(ignore_keys)) & set(dict(network.named_parameters())))")
        changed = changed.replace("model.load_state_dict(torch.load(checkpoint_pth, map_location='cpu', weights_only=False)['state_dict'], strict=False)",
            "loaded = model.load_state_dict(torch.load(checkpoint_pth, map_location='cpu', weights_only=False)['state_dict'], strict=False)\n        print(f'HMR2 checkpoint keys: {loaded}')\n        assert not (set(loaded.missing_keys) & set(dict(model.named_parameters())))")
        (DST / relative).write_text(changed)
        patches.extend(difflib.unified_diff(original.splitlines(True), changed.splitlines(True), fromfile='a/'+relative, tofile='b/'+relative))
    dpvo = Path('third-party/DPVO')
    for source in (SRC / dpvo / 'dpvo').rglob('*'):
        if source.suffix not in ['.cu', '.cpp']:
            continue
        relative = source.relative_to(SRC)
        original = source.read_text()
        changed = re.sub(r'(DISPATCH[^\n]*?\b\w+)\.type\(\)', r'\1.scalar_type()', original)
        changed = changed.replace('torch::linalg::cholesky(S)', 'at::linalg_cholesky(S)')
        if changed != original:
            (DST / relative).write_text(changed)
            patches.extend(difflib.unified_diff(original.splitlines(True), changed.splitlines(True), fromfile='a/'+str(relative), tofile='b/'+str(relative)))
    eigen = ROOT / 'external-data/volley3d/runtime/eigen-3.4.0'
    assert (eigen / 'Eigen/Core').exists(), '先准备官方指定的 Eigen 3.4.0'
    for relative in [dpvo/'setup.py',dpvo/'dpvo/dpvo.py']:
        original=(SRC/relative).read_text()
        changed=original.replace("osp.join(ROOT, 'thirdparty/eigen-3.4.0')",repr(str(eigen)))
        changed=changed.replace('dtype=np.float)', 'dtype=float)')
        (DST/relative).write_text(changed)
        patches.extend(difflib.unified_diff(original.splitlines(True),changed.splitlines(True),fromfile='a/'+str(relative),tofile='b/'+str(relative)))
    relative=Path('lib/data/datasets/dataset_custom.py')
    original=(SRC/relative).read_text()
    changed=original.replace('cam_angvel = convert_dpvo_to_cam_angvel(self.slam_results, self.fps)',
        "cam_angvel = convert_dpvo_to_cam_angvel(self.slam_results, self.fps)\n        cam_angvel = cam_angvel[self.tracking_results[index]['frame_id']]")
    (DST/relative).write_text(changed)
    patches.extend(difflib.unified_diff(original.splitlines(True),changed.splitlines(True),fromfile='a/'+str(relative),tofile='b/'+str(relative)))
    (DST / 'compatibility.patch').write_text(''.join(patches))
    body = DST / 'dataset/body_models'
    body.mkdir(parents=True, exist_ok=True)
    links = {body / 'smpl': assets / 'body_models/smpl'}
    for file in (assets / 'body_models/wham_auxiliary/body_models').iterdir():
        if file.is_file():
            links[body / file.name] = file
    checkpoints = DST / 'checkpoints'
    checkpoints.mkdir(exist_ok=True)
    for name in ['hmr2a.ckpt', 'vitpose-h-multi-coco.pth', 'yolov8x.pt', 'dpvo.pth']:
        links[checkpoints / name] = assets / 'wham_video' / name
    links[checkpoints / 'wham_vit_bedlam_w_3dpw.pth.tar'] = assets / 'models/wham_vit_bedlam_w_3dpw.pth.tar'
    links[DST / 'examples'] = assets / 'wham_video/examples'
    for link, source in links.items():
        if not link.is_symlink() and not link.exists():
            link.symlink_to(source)
    (DST / 'runtime-source.json').write_text(json.dumps({'upstream': str(SRC), 'revision': revision, 'patch': 'compatibility.patch'}, indent=2))
    print(DST)

if __name__ == '__main__':
    main()
