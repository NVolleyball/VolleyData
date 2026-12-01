"""验证 PVTv2 与 TinyViT 源码可构建并前向；不代表场地关键点模型已复现。"""
import argparse
import importlib.util
import json
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parents[2]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--output', type=Path, required=True)
    args = ap.parse_args()
    args.output.resolve().relative_to(ROOT / 'experiments')
    args.output.mkdir(parents=True, exist_ok=True)
    torch.manual_seed(20261201)
    torch.set_num_threads(4)
    results = []
    for name, path, constructor in [
        ('PVTv2-B0', 'PVT/classification/pvt_v2.py', 'pvt_v2_b0'),
        ('TinyViT-5M', 'Cream-TinyViT/TinyViT/models/tiny_vit.py', 'tiny_vit_5m_224'),
    ]:
        spec = importlib.util.spec_from_file_location(name, ROOT / 'external-data/volley3d/repos' / path)
        module = importlib.util.module_from_spec(spec)
        # timm 注册模型时会查询所属模块。
        import sys
        sys.modules[name] = module
        spec.loader.exec_module(module)
        model = getattr(module, constructor)(pretrained=False).cuda().eval()
        with torch.inference_mode():
            output = model(torch.rand(1, 3, 224, 224, device='cuda'))
        assert list(output.shape) == [1, 1000] and torch.isfinite(output).all()
        results.append({'model': name, 'output_shape': list(output.shape), 'finite_forward': True})
    result = {'status': 'architecture_smoke_passed', 'pretrained': False,
              'quality_approved': False, 'results': results, 'torch': torch.__version__,
              'note': '随机权重分类骨干前向；没有场地关键点预测头、相机标定或几何恢复。'}
    (args.output / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
