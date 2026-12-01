"""验证指定性别 SMPL 与 WHAM 身体模型封装；不代表 WHAM 视频全流程已复现。"""
import argparse
import json
import pickle
import sys
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--assets', type=Path)
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--model-file', type=Path, help='显式指定待验证模型；默认使用作者托管的 NumPy neutral')
    ap.add_argument('--gender', choices=['neutral', 'male', 'female'], default='neutral')
    args = ap.parse_args()
    if args.assets is None:
        if not os.environ.get('VOLLEY_DATA_ROOT'):
            ap.error('请先加载 paths.local.sh，或指定 --assets')
        args.assets = Path(os.environ['VOLLEY_DATA_ROOT']) / 'shared_assets/volley3d/body_models'
    args.output = args.output.resolve()
    args.output.relative_to(ROOT / 'experiments')
    args.output.mkdir(parents=True, exist_ok=True)
    import numpy as np
    import torch
    import smplx
    torch.set_num_threads(4)
    model_path = args.model_file or args.assets / f'smpl/SMPL_{args.gender.upper()}.pkl'
    source_file = model_path.resolve().with_suffix('.source.json')
    if source_file.exists():
        source_revision = json.loads(source_file.read_text()).get('revision')
    elif model_path.resolve() == (args.assets / 'smpl/SMPL_NEUTRAL.pkl').resolve():
        source_revision = '84ab028353ca7ab4c38a834657d4d7bd3fc81d65'
    else:
        source_revision = None
    # 使用已固定来源或由原版转换的模型；原始 Chumpy 版先经过 prepare_gender_models.py。
    with model_path.open('rb') as file:
        data = pickle.load(file, encoding='latin1')
    shapes = {key: list(data[key].shape) for key in
              ['v_template', 'shapedirs', 'posedirs', 'weights', 'J_regressor', 'f']}
    assert shapes['v_template'] == [6890, 3]
    assert shapes['weights'] == [6890, 24]
    assert shapes['J_regressor'] == [24, 6890]
    body = smplx.SMPL(str(model_path), gender=args.gender, num_betas=10, create_transl=False)
    betas = torch.zeros(1, 10, requires_grad=True)
    pose = torch.zeros(1, 69)
    baseline = body(betas=betas, body_pose=pose)
    assert list(baseline.vertices.shape) == [1, 6890, 3]
    assert torch.isfinite(baseline.vertices).all()
    baseline.vertices.square().sum().backward()
    assert betas.grad is not None and torch.isfinite(betas.grad).all()
    with torch.no_grad():
        changed_betas = torch.zeros(1, 10)
        changed_betas[0, 0] = 1
        changed_pose = pose.clone()
        changed_pose[0, 48] = .3
        shaped = body(betas=changed_betas, body_pose=pose)
        posed = body(betas=torch.zeros(1, 10), body_pose=changed_pose)
        assert not torch.allclose(baseline.vertices, shaped.vertices)
        assert not torch.allclose(baseline.vertices, posed.vertices)
    auxiliary = args.assets / 'wham_auxiliary/body_models'
    sys.path.insert(0, str(ROOT / 'external-data/volley3d/repos/WHAM'))
    from configs import constants
    for field, name in [('JOINTS_REGRESSOR_WHAM', 'J_regressor_wham.npy'),
                        ('JOINTS_REGRESSOR_H36M', 'J_regressor_h36m.npy'),
                        ('JOINTS_REGRESSOR_FEET', 'J_regressor_feet.npy')]:
        setattr(constants.BMODEL, field, str(auxiliary / name))
    from lib.models.smpl import SMPL
    wham_body = SMPL(str(model_path), gender=args.gender, num_betas=10, create_transl=False)
    with torch.no_grad():
        output = wham_body.get_output(betas=torch.zeros(1, 10), body_pose=pose)
    assert list(output.vertices.shape) == [1, 6890, 3]
    assert list(output.joints.shape) == [1, 31, 3]
    assert list(output.feet.shape) == [1, 4, 3]
    assert all(torch.isfinite(value).all() for value in [output.vertices, output.joints, output.feet])
    np.savez(args.output / f'{args.gender}_forward.npz', vertices=output.vertices.numpy(),
             joints=output.joints.numpy(), feet=output.feet.numpy(), faces=body.faces)
    result = {'status': 'body_model_runtime_passed', 'model': str(model_path),
              'gender': args.gender, 'raw_shapes': shapes, 'num_betas_used': 10,
              'smpl_vertices_shape': list(baseline.vertices.shape),
              'wham_joints_shape': list(output.joints.shape), 'wham_feet_shape': list(output.feet.shape),
              'finite_beta_gradient': True, 'shape_and_pose_response_checked': True,
              'full_wham_video_pipeline_passed': False, 'quality_approved': False,
              'source_revision': source_revision,
              'torch': torch.__version__, 'numpy': np.__version__}
    (args.output / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
