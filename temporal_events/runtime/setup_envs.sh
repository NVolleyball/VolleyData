#!/usr/bin/env bash
set -euo pipefail
runtime_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "$runtime_dir/../.." && pwd)"
base_python="${VOLLEY_BASE_PYTHON:-/data1/XiaoYiFei/miniconda3/envs/hair-gs/bin/python}"
export TMPDIR=/data1/XiaoYiFei/myTmp/volley-runtime
export PIP_CONFIG_FILE=/dev/null
export PIP_INDEX_URL=https://pypi.org/simple
export PIP_EXTRA_INDEX_URL=''
mkdir -p "$TMPDIR"
"$base_python" - <<'PY'
import sys, torch, torchvision
assert sys.version_info[:2] == (3, 10), sys.version
assert torch.__version__ == '2.7.1+cu118', torch.__version__
assert torchvision.__version__ == '0.22.1+cu118', torchvision.__version__
print('复用基础库：', sys.executable, torch.__version__, torchvision.__version__)
PY
for project in spot analytics; do
    runtime_env="$repo_root/external-data/temporal_events/envs/$project"
    "$base_python" -m venv --system-site-packages "$runtime_env"
    constraints=()
    if [[ -f "$runtime_dir/$project-overlay.freeze.txt" ]]; then
        constraints=(-c "$runtime_dir/$project-overlay.freeze.txt")
    fi
    "$runtime_env/bin/python" -m pip install -r "$runtime_dir/requirements-$project.txt" "${constraints[@]}"
done
