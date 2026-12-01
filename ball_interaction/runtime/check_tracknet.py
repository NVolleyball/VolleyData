"""TrackNetV3 随机权重结构检查；不代表排球检测能力。"""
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
    spec = importlib.util.spec_from_file_location('tracknet_v3', ROOT / 'external-data/volley3d/repos/TrackNetV3/model.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    torch.manual_seed(20261201)
    torch.set_num_threads(4)
    results = []
    for name, model, inputs, expected in [
        ('TrackNet', module.TrackNet(24, 8), [torch.rand(1, 24, 288, 512)], [1, 8, 288, 512]),
        ('InpaintNet', module.InpaintNet(), [torch.rand(1, 8, 2), torch.zeros(1, 8, 1)], [1, 8, 2]),
    ]:
        model = model.cuda().train()
        output = model(*[x.cuda() for x in inputs])
        assert list(output.shape) == expected and torch.isfinite(output).all()
        output.square().mean().backward()
        grads = [p.grad for p in model.parameters() if p.requires_grad]
        assert all(g is not None and torch.isfinite(g).all() for g in grads)
        results.append({'model': name, 'output_shape': expected, 'finite_forward_backward': True})
        del output, model
        torch.cuda.empty_cache()
    result = {'status': 'architecture_smoke_passed', 'pretrained': False,
              'quality_approved': False, 'results': results, 'torch': torch.__version__,
              'note': '8 帧模型结构的随机权重前向/反向；未获得 Volley3D 重训的排球权重。'}
    (args.output / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
