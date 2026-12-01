"""保留性别原版，转换 Chumpy 数组并验证后挂接至共享 SMPL 运行目录。"""
import argparse
import itertools
import json
import pickle
import subprocess
import sys
import warnings
from pathlib import Path
from unittest.mock import patch

import numpy as np

from compare_smpl_versions import array
from fetch_smpl_assets import DEFAULT, GENDER_BASE, GENDER_REVISION

ROOT = Path(__file__).resolve().parents[2]
FIELDS = ['v_template', 'shapedirs', 'posedirs', 'weights', 'J_regressor', 'f', 'kintree_table']


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--assets', type=Path, default=DEFAULT)
    ap.add_argument('--output', type=Path, required=True)
    args = ap.parse_args()
    args.output = args.output.resolve()
    args.output.relative_to(ROOT / 'experiments')
    args.output.mkdir(parents=True, exist_ok=True)
    target_dir = args.assets / 'converted/staf'
    target_dir.mkdir(parents=True, exist_ok=True)
    with (args.assets / 'smpl/SMPL_NEUTRAL.pkl').open('rb') as file:
        neutral = pickle.load(file, encoding='latin1')
    models = {'neutral': neutral}
    comparisons = {}
    for gender in ['male', 'female']:
        source = args.assets / f'original/staf/SMPL_{gender.upper()}.pkl'
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', FutureWarning)
            with patch.multiple(np, create=True, bool=np.bool_, int=int, float=float,
                                complex=complex, object=object, str=str, unicode=str):
                with source.open('rb') as file:
                    raw = pickle.load(file, encoding='latin1')
                converted = {k: array(v) if hasattr(v, 'r') else v for k, v in raw.items()}
                before = {k: array(raw[k]).copy() for k in FIELDS}
        target = target_dir / source.name
        with target.open('wb') as file:
            pickle.dump(converted, file, protocol=4)
        with target.open('rb') as file:
            restored = pickle.load(file, encoding='latin1')
        equal = all(np.array_equal(before[k], array(restored[k])) for k in FIELDS)
        assert equal, '转换改变了原始参数'
        assert array(restored['shapedirs']).shape == (6890, 3, 10)
        assert np.array_equal(array(restored['f']), array(neutral['f']))
        models[gender] = restored
        comparisons[gender] = {'source': str(source), 'converted': str(target),
                               'all_seven_fields_exactly_equal_after_conversion': equal}
        metadata = {'source': str(source), 'source_url': f'{GENDER_BASE}/{source.name}',
                    'revision': GENDER_REVISION, 'gender': gender,
                    'operation': '仅将顶层 Chumpy 数组转为 NumPy，7 类核心参数数值逐项完全相等。'}
        target.with_suffix('.source.json').write_text(json.dumps(metadata, ensure_ascii=False, indent=2))
        command = [sys.executable, str(Path(__file__).with_name('check_smpl_assets.py')),
                   '--assets', str(args.assets), '--model-file', str(target), '--gender', gender,
                   '--output', str(args.output / gender)]
        with (args.output / f'{gender}-runtime.log').open('w') as log:
            subprocess.run(command, check=True, stdout=log, stderr=subprocess.STDOUT)
    differences = {}
    for a, b in itertools.combinations(models, 2):
        delta = array(models[a]['v_template']) - array(models[b]['v_template'])
        rms = float(np.sqrt(np.mean(delta**2)))
        assert rms > 1e-5, f'{a}/{b} 模板疑似同一内容'
        assert not np.array_equal(array(models[a]['shapedirs']), array(models[b]['shapedirs']))
        differences[f'{a}_vs_{b}'] = {'template_coordinate_rms_m': rms,
                                     'template_max_abs_m': float(np.abs(delta).max()),
                                     'shape_basis_different': True}
    # 数值和实际模型运行检查通过后才启用文件；旧错误来源的断点与元数据移存保留。
    rejected = args.assets / 'rejected/hmr2_gender_aliases'
    rejected.mkdir(parents=True, exist_ok=True)
    for gender in ['male', 'female']:
        name = f'SMPL_{gender.upper()}.pkl'
        canonical = args.assets / 'smpl' / name
        target = target_dir / name
        if canonical.exists() or canonical.is_symlink():
            assert canonical.resolve() == target.resolve(), '已有运行模型指向其他来源，不能覆盖'
        else:
            for old in canonical.parent.glob(name + '.*'):
                assert not (rejected / old.name).exists(), '旧现场归档目标已存在'
                old.rename(rejected / old.name)
            canonical.symlink_to(Path('../converted/staf') / name)
    result = {'status': 'male_female_prepared_and_runtime_passed',
              'conversion': comparisons, 'pairwise_template_differences': differences,
              'source_revision': GENDER_REVISION,
              'note': 'male/female 标签来自 STAF Colab 托管；参数差异排除了 neutral 重命名问题，不等于与官网包逐字节比对。',
              'full_wham_video_pipeline_passed': False}
    (args.output / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
