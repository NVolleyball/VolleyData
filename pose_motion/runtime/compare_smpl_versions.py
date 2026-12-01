"""比较原版 Chumpy neutral 与作者托管 NumPy neutral 的 WHAM 所需参数。"""
import argparse
import json
import pickle
import warnings
import os
from pathlib import Path
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[2]


def array(value):
    if hasattr(value, 'r'):
        value = value.r
    if hasattr(value, 'toarray'):
        value = value.toarray()
    return np.asarray(value)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--assets', type=Path)
    ap.add_argument('--output', type=Path, required=True)
    args = ap.parse_args()
    if args.assets is None:
        if not os.environ.get('VOLLEY_DATA_ROOT'):
            ap.error('请先加载 paths.local.sh，或指定 --assets')
        args.assets = Path(os.environ['VOLLEY_DATA_ROOT']) / 'shared_assets/volley3d/body_models'
    args.output.resolve().relative_to(ROOT / 'experiments')
    args.output.mkdir(parents=True, exist_ok=True)
    # Chumpy 0.70 导入引用已移除的 NumPy 别名，仅在读取旧资产时局部兼容。
    aliases = dict(bool=np.bool_, int=int, float=float, complex=complex,
                   object=object, str=str, unicode=str)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', FutureWarning)
        with patch.multiple(np, create=True, **aliases):
            with (args.assets / 'original/basicModel_neutral_lbs_10_207_0_v1.0.0.pkl').open('rb') as file:
                original = pickle.load(file, encoding='latin1')
            original = {k: array(v) if hasattr(v, 'r') else v for k, v in original.items()}
    with (args.assets / 'smpl/SMPL_NEUTRAL.pkl').open('rb') as file:
        hosted = pickle.load(file, encoding='latin1')
    comparisons = {}
    for key in ['v_template', 'shapedirs', 'posedirs', 'weights', 'J_regressor', 'f', 'kintree_table']:
        a, b = array(original[key]), array(hosted[key])
        if key == 'shapedirs':
            a, b = a[..., :10], b[..., :10]
        same_shape = a.shape == b.shape
        equal = same_shape and np.allclose(a, b, atol=1e-7, rtol=1e-6)
        comparisons[key] = {'original_shape': list(a.shape), 'hosted_shape': list(b.shape),
                            'equal_with_tolerance': bool(equal),
                            'max_abs_difference': float(np.max(np.abs(a.astype(float)-b.astype(float)))) if same_shape else None}
    equivalent = all(row['equal_with_tolerance'] for row in comparisons.values())
    result = {'first_10_beta_parameters_equivalent': equivalent, 'comparisons': comparisons,
              'atol': 1e-7, 'rtol': 1e-6, 'note': '参数比较，不是 WHAM 全流程准确率验证。'}
    if not equivalent:
        target = args.assets / 'smpl_v1.0.0_numpy/SMPL_NEUTRAL.pkl'
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('wb') as file:
            pickle.dump(original, file, protocol=4)
        result['derived_original_numpy_model'] = str(target)
        target.with_suffix('.source.json').write_text(json.dumps({
            'source': str(args.assets / 'original/basicModel_neutral_lbs_10_207_0_v1.0.0.pkl'),
            'operation': '仅将顶层 Chumpy 数组转为 NumPy，保留原始 v1.0.0 参数，不重估或训练。'
        }, ensure_ascii=False, indent=2))
    (args.output / 'version-comparison.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
