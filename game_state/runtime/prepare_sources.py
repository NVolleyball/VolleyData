"""从固定提交建立运行副本；兼容补丁保留为可审阅 diff。"""
import difflib
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMMIT = '2fc7d270eec8290fda075b976b5e06683c788e1e'
source = ROOT / 'external-data/volley3d/repos/Deep-EIoU'
target = Path(__file__).parent / '_upstream/Deep-EIoU'
assert subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD'], text=True).strip() == COMMIT
if target.exists():
    raise SystemExit('运行副本已存在；先保存改动，再移走副本后重建。')
shutil.copytree(source / 'Deep-EIoU', target)
changes = []
for rel in ['tracker/Deep_EIoU.py', 'tracker/matching.py', 'reid/torchreid/metrics/rank.py',
            'reid/torchreid/utils/torchtools.py']:
    p = target / rel
    before = p.read_text()
    after = re.sub(r'np\.float\b', 'np.float64', before)
    after = re.sub(r'np\.bool\b', 'np.bool_', after)
    # PyTorch 2.6+ 的默认值改变；只用于已登记来源的旧格式官方 checkpoint。
    after = after.replace('torch.load(fpath, map_location=map_location)',
                          'torch.load(fpath, map_location=map_location, weights_only=False)')
    p.write_text(after)
    changes.extend(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                                       fromfile='a/' + rel, tofile='b/' + rel, n=0))
(Path(__file__).parent / 'compatibility.patch').write_text(''.join(changes))
print(target)
