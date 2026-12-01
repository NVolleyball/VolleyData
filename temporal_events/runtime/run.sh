#!/usr/bin/env bash
set -euo pipefail
runtime_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "$runtime_dir/../.." && pwd)"
project="${1:?用法：run.sh spot|analytics|analytics-stream [参数]}"
shift
case "$project" in spot|analytics|analytics-stream) ;; *) echo '项目须为 spot、analytics 或 analytics-stream' >&2; exit 2 ;; esac
export CUDA_VISIBLE_DEVICES="${CUDA_VISIBLE_DEVICES:-0}"
export WANDB_MODE=disabled
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
export TMPDIR=/data1/XiaoYiFei/myTmp/volley-runtime
export YOLO_CONFIG_DIR="$repo_root/external-data/temporal_events/cache/ultralytics"
export MPLCONFIGDIR="$repo_root/external-data/temporal_events/cache/matplotlib"
mkdir -p "$YOLO_CONFIG_DIR" "$MPLCONFIGDIR"
if [[ "$project" == analytics-stream ]]; then
    exec "$repo_root/external-data/temporal_events/envs/analytics/bin/python" "$runtime_dir/stream_analytics.py" "$@"
fi
exec "$repo_root/external-data/temporal_events/envs/$project/bin/python" "$runtime_dir/run.py" "$project" "$@"
