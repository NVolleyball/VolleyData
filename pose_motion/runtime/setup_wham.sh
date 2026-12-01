#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
export TMPDIR="${VOLLEY_TMP_ROOT:?请先加载 paths.local.sh}/wham-runtime"
export PIP_CONFIG_FILE=/dev/null PIP_INDEX_URL=https://pypi.org/simple PIP_EXTRA_INDEX_URL=''
export NO_PROXY="${NO_PROXY:+$NO_PROXY,}pypi.org,files.pythonhosted.org"
mkdir -p "$TMPDIR"
base="${VOLLEY_BASE_PYTHON:?请先加载 paths.local.sh}"
envdir="$root/external-data/volley3d/envs/wham"
"$base" -m venv --system-site-packages "$envdir"
"$envdir/bin/python" -m pip install 'joblib==1.5.2' 'imageio-ffmpeg==0.6.0'
"$envdir/bin/python" -m pip install 'numpy==1.26.4' 'opencv-python==4.10.0.84' 'smplx==0.1.28' 'chumpy==0.70' 'mmcv==1.3.9' 'timm==0.6.13' 'ultralytics==8.3.40' 'xtcocotools==1.14.3' 'yacs==0.1.8' 'progress==1.6' 'munkres==1.1.4' 'json_tricks==3.17.3' 'gdown==5.2.0' 'einops==0.8.1' 'fvcore==0.1.5.post20221221' 'iopath==0.1.10' 'scikit-image==0.25.2' 'yapf==0.40.1'
