#!/usr/bin/env bash
set -euo pipefail
runtime_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd -- "$runtime_dir/../.." && pwd)"
project="${1:?用法：run.sh spot|analytics|analytics-stream|volleylitics|volleylitics-smoke|volleylitics-vnl [参数]}"
shift
case "$project" in spot|analytics|analytics-stream|volleylitics|volleylitics-smoke|volleylitics-vnl) ;; *) echo '未知项目入口' >&2; exit 2 ;; esac
export CUDA_VISIBLE_DEVICES="${CUDA_VISIBLE_DEVICES:-0}"
export WANDB_MODE=disabled
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
export TMPDIR="${VOLLEY_TMP_ROOT:?请先加载 paths.local.sh}/volley-runtime"
export YOLO_CONFIG_DIR="$repo_root/external-data/temporal_events/cache/ultralytics"
export MPLCONFIGDIR="$repo_root/external-data/temporal_events/cache/matplotlib"
mkdir -p "$YOLO_CONFIG_DIR" "$MPLCONFIGDIR"
if [[ "$project" == volleylitics* ]]; then
    export TMPDIR="${VOLLEY_TMP_ROOT:?请先加载 paths.local.sh}/volleylitics"
    export OMP_NUM_THREADS="${OMP_NUM_THREADS:-4}"
    export MKL_NUM_THREADS="${MKL_NUM_THREADS:-4}"
    mkdir -p "$TMPDIR"
    python_bin="$repo_root/external-data/temporal_events/envs/volleylitics/bin/python"
    export PATH="$(dirname -- "$python_bin"):$PATH"
    if [[ "$project" == volleylitics-vnl ]]; then
        exec "$python_bin" "$runtime_dir/volleylitics_vnl.py" "$@"
    fi
    if [[ "$project" == volleylitics-smoke ]]; then
        exec "$python_bin" "$runtime_dir/volleylitics_smoke.py" "$@"
    fi
    if [[ -z "${VOLLEYLITICS_WHISTLE_MODEL:-}" || -z "${VOLLEYLITICS_RALLY_MODEL:-}" || -z "${VOLLEYLITICS_BALL_MODEL:-}" ]]; then
        model_dir="${VOLLEY_DATA_ROOT:?请先加载 paths.local.sh}/shared_assets/temporal_events/volleylitics/models"
    fi
    export VOLLEYLITICS_WHISTLE_MODEL="${VOLLEYLITICS_WHISTLE_MODEL:-$model_dir/best_resnet_whistle_mix.pth}"
    export VOLLEYLITICS_RALLY_MODEL="${VOLLEYLITICS_RALLY_MODEL:-$model_dir/rally_model_best.pth}"
    export VOLLEYLITICS_BALL_MODEL="${VOLLEYLITICS_BALL_MODEL:-$model_dir/temp_best_ball.pt}"
    # 保持调用者的 cwd，视频与输出相对路径仍相对于 VolleyData 根目录。
    exec "$python_bin" "$repo_root/external-data/temporal_events/repos/Volleylitics/run_pipeline.py" "$@"
fi
if [[ "$project" == analytics-stream ]]; then
    exec "$repo_root/external-data/temporal_events/envs/analytics/bin/python" "$runtime_dir/stream_analytics.py" "$@"
fi
exec "$repo_root/external-data/temporal_events/envs/$project/bin/python" "$runtime_dir/run.py" "$project" "$@"
