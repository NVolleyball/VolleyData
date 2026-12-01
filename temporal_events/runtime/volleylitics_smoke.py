"""在作者公开的一秒音频样本上验证原版 DSP 与已训练哨声模型。"""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parents[2]
UPSTREAM = ROOT / "external-data/temporal_events/repos/Volleylitics"
REVISION = "9d19566408a477fe7f9e372ceae35c301aceade9"
SAMPLES = {
    "match15_179.wav": "作者原始哨声",
    "Shoe_squeak.wav": "作者原始鞋摩擦声",
    "input_3700_4300.wav": "作者带通后的哨声",
    "shoe_squeak_band.wav": "作者带通后的鞋摩擦声",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--upstream", type=Path, default=UPSTREAM)
    parser.add_argument("--models", type=Path)
    args = parser.parse_args()
    if args.models is None:
        if not os.environ.get('VOLLEY_DATA_ROOT'):
            parser.error('请先加载 paths.local.sh，或指定 --models')
        args.models = Path(os.environ['VOLLEY_DATA_ROOT']) / 'shared_assets/temporal_events/volleylitics/models'
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    upstream = args.upstream.resolve()
    revision = subprocess.check_output(
        ["git", "-C", str(upstream), "rev-parse", "HEAD"], text=True
    ).strip()
    if revision != REVISION:
        raise ValueError(f"上游版本不符：{revision}，预期 {REVISION}")
    os.environ["NUMBA_CACHE_DIR"] = str(output / "cache/numba")
    os.environ["YOLO_CONFIG_DIR"] = str(output / "cache/ultralytics")
    sys.path.insert(0, str(upstream))

    import numpy as np
    import soundfile as sf
    import torch
    from rally_segmentator import dsp_detector as dsp
    from rally_segmentator.models import ResNetWhistle, wav_to_logmel_from_audio
    from rally_segmentator.rally_timeline_maker import detect_whistles_dsp

    torch.set_num_threads(4)
    model = ResNetWhistle().eval()
    checkpoint = torch.load(args.models / "best_resnet_whistle_mix.pth", map_location="cpu", weights_only=True)
    model.load_state_dict(checkpoint["model_state"], strict=True)
    result = {
        "upstream_revision": revision,
        "model_revision": "fe472c30704e2b12494f466f92ecb395379f7eaa",
        "device": "cpu",
        "torch": torch.__version__,
        "trained_weights": True,
        "quality_approved": False,
        "scope": "四段作者演示音频，非独立测试集；DSP 区间是候选，不是最终哨声或回合",
        "cnn_threshold_from_upstream": 0.08,
        "samples": [],
    }
    media = output / "review/audio"
    media.mkdir(parents=True, exist_ok=True)
    for name, description in SAMPLES.items():
        start = time.perf_counter()
        path = upstream / "docs/data/blog/images" / name
        audio, sr = sf.read(path, dtype="float32")
        assert sr == 22050 and audio.shape == (22050,), (name, sr, audio.shape)
        dsp.cfg.whistle_low, dsp.cfg.whistle_high = 3700, 4300
        initial = dsp.extract_candidates(dsp.group_frames(dsp.detect_active_frames(audio)))
        accepted = detect_whistles_dsp(audio)
        mel = wav_to_logmel_from_audio(audio)
        assert np.isfinite(mel).all()
        with torch.inference_mode():
            probability = torch.sigmoid(model(torch.from_numpy(mel)[None])).item()
        assert np.isfinite(probability)
        row = {
            "file": name, "description": description, "duration": len(audio) / sr,
            "initial_candidates": initial, "dsp_accepted": accepted,
            "adaptive_band_hz": [float(dsp.cfg.whistle_low), float(dsp.cfg.whistle_high)],
            "mel_shape": list(mel.shape), "whistle_probability": probability,
            "cnn_accepts_snippet": probability > 0.08,
            "elapsed_s": time.perf_counter() - start,
        }
        result["samples"].append(row)
        shutil.copyfile(path, media / name)
        print(json.dumps(row, ensure_ascii=False), flush=True)
    (output / "audio-results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
