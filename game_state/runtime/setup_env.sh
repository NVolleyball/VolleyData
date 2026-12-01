#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
base="${VOLLEY_BASE_PYTHON:-/data1/XiaoYiFei/miniconda3/envs/hair-gs/bin/python}"
export TMPDIR=/data1/XiaoYiFei/myTmp/volley3d-runtime
export PIP_CONFIG_FILE=/dev/null PIP_INDEX_URL=https://pypi.org/simple PIP_EXTRA_INDEX_URL=''
mkdir -p "$TMPDIR"
"$base" -c 'import torch, torchvision; assert torch.__version__ == "2.7.1+cu118"; assert torchvision.__version__ == "0.22.1+cu118"'
"$base" -m venv --system-site-packages "$root/external-data/volley3d/envs/core"
"$root/external-data/volley3d/envs/core/bin/python" -m pip install -r "$root/game_state/runtime/overlay-lock.txt"
