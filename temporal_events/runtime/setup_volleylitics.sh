#!/usr/bin/env bash
# 准备独立环境与固定版本源码；大模型复用共享资产。
set -euo pipefail
runtime_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "$runtime_dir/../.." && pwd)"
base_python="${VOLLEY_BASE_PYTHON:-/data1/XiaoYiFei/miniconda3/envs/hair-gs/bin/python}"
runtime_env="$repo_root/external-data/temporal_events/envs/volleylitics"
source_dir="$repo_root/external-data/temporal_events/repos/Volleylitics"
revision=9d19566408a477fe7f9e372ceae35c301aceade9
export TMPDIR=/data1/XiaoYiFei/myTmp/volleylitics
mkdir -p "$TMPDIR"
"$base_python" - <<'PY'
import sys, torch, torchvision
assert sys.version_info[:2] == (3, 10), sys.version
assert torch.__version__ == '2.7.1+cu118', torch.__version__
assert torchvision.__version__ == '0.22.1+cu118', torchvision.__version__
PY
if [[ ! -d "$source_dir" ]]; then
    git clone --depth 1 https://github.com/GYdevy/Volleylitics.git "$source_dir"
    if [[ "$(git -C "$source_dir" rev-parse HEAD)" != "$revision" ]]; then
        git -C "$source_dir" fetch --depth 1 origin "$revision"
        git -C "$source_dir" checkout --detach "$revision"
    fi
fi
if [[ "$(git -C "$source_dir" rev-parse HEAD)" != "$revision" ]]; then
    echo "已有源码版本与冻结版本不同，请保留现有修改后另行准备 $revision" >&2
    exit 1
fi
if [[ ! -x "$runtime_env/bin/python" ]]; then
    "$base_python" -m venv --system-site-packages "$runtime_env"
fi
"$runtime_env/bin/python" -m pip install -r "$runtime_dir/volleylitics-overlay.freeze.txt"
# 上游 NVENC 使用 p1；系统 FFmpeg 4.2 不支持，隔离环境提供 7.0.2。
ffmpeg_bin="$("$runtime_env/bin/python" -c 'import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())')"
ln -sfn "$ffmpeg_bin" "$runtime_env/bin/ffmpeg"
