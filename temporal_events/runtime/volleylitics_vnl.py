"""整场复用上游检测函数，按阶段缓存；不切片转码，不读取官方标签。"""
import argparse
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
UPSTREAM = ROOT / 'external-data/temporal_events/repos/Volleylitics'


def write_json(path, value):
    temporary = path.with_suffix(path.suffix + '.partial')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    temporary.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment', type=Path, required=True)
    parser.add_argument('--match', required=True)
    args = parser.parse_args()
    exp = args.experiment.resolve()
    plan = json.loads((exp / 'plan.json').read_text())
    match = next(m for m in plan['matches'] if m['id'] == args.match)
    out = exp / 'outputs' / args.match
    out.mkdir(parents=True, exist_ok=True)
    actual_commit = subprocess.check_output(['git', '-C', str(UPSTREAM), 'rev-parse', 'HEAD'], text=True).strip()
    if actual_commit != plan['upstream_commit']:
        raise ValueError('上游版本与冻结计划不符')
    identity = {'match': match, 'inference': plan['inference'], 'upstream_commit': actual_commit}
    if (out / 'identity.json').exists():
        if json.loads((out / 'identity.json').read_text()) != identity:
            raise ValueError('已有输出配置不一致，请使用新实验目录')
    else:
        write_json(out / 'identity.json', identity)
    if (out / 'summary.json').exists():
        print('整场已完成，复用现有结果'); return
    started = time.monotonic()
    state = {'stage': 'loading', 'pid': os.getpid(), 'match': args.match}
    stop = threading.Event()

    def sample():
        row = dict(state, unix=time.time(), elapsed_seconds=time.monotonic()-started,
                   max_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,
                   cpu_seconds=sum(os.times()[:2]))
        gpu = subprocess.run(['nvidia-smi', '--query-gpu=index,memory.used,utilization.gpu', '--format=csv,noheader,nounits'], capture_output=True, text=True)
        row['gpus'] = gpu.stdout.strip()
        with (out / 'resources.jsonl').open('a') as f:
            f.write(json.dumps(row) + '\n')
        write_json(out / 'progress.json', row)

    def monitor():
        while not stop.wait(300):
            sample()

    sample()
    thread = threading.Thread(target=monitor, daemon=True); thread.start()
    timings_path = out / 'timings.json'
    timings = json.loads(timings_path.read_text()) if timings_path.exists() else {}

    def stage(name, function):
        state['stage'] = name
        write_json(out / 'progress.json', dict(state, unix=time.time()))
        before = time.monotonic()
        result = function()
        timings[name] = time.monotonic() - before
        write_json(timings_path, timings)
        return result

    try:
        sys.path.insert(0, str(UPSTREAM))
        import numpy as np
        import torch
        from rally_segmentator import rally_timeline_maker as upstream
        torch.set_num_threads(4)
        upstream.DEVICE = upstream.select_device('gpu')
        upstream.VIDEO_PATH = match['path']
        upstream.SEGMENTS = [(0.0, float('inf'))]
        models = Path(plan['inference']['models'])
        whistle, rally, ball = stage('load_models', lambda: upstream.load_models(
            models/'best_resnet_whistle_mix.pth', models/'rally_model_best.pth', models/'temp_best_ball.pt'))
        batch = plan['inference']['batch_size']
        audio_path = out / 'whistles.json'
        if audio_path.exists():
            audio = json.loads(audio_path.read_text())
        else:
            y = stage('load_audio', lambda: upstream.load_audio_from_video(match['path'], upstream.cfg.sr))
            accepted = stage('dsp', lambda: upstream.detect_whistles_dsp(y))
            candidates = stage('whistle_cnn', lambda: upstream.filter_whistles_cnn(accepted, y, whistle, batch))
            centers = upstream.window_nms(candidates, window=1.5)
            audio = {'accepted': accepted, 'candidates': candidates, 'centers': centers,
                     'audio_seconds': len(y)/upstream.cfg.sr,
                     'band_hz': [float(upstream.cfg.whistle_low), float(upstream.cfg.whistle_high)]}
            # 上游部分字段是 numpy 标量。
            audio = json.loads(json.dumps(audio, default=lambda v: v.item()))
            write_json(audio_path, audio)
            del y
        timeline_path = out / 'timeline.npz'
        if timeline_path.exists():
            with np.load(timeline_path) as data:
                arrays = [data[k] for k in ['t', 'p', 'ball_t', 'ball_conf']]
        else:
            arrays = stage('video_models', lambda: upstream.build_timeline(rally, ball, batch, match['net_y_img']))
            with (out / 'timeline.partial.npz').open('wb') as f:
                np.savez_compressed(f, **dict(zip(['t', 'p', 'ball_t', 'ball_conf'], arrays)))
            (out / 'timeline.partial.npz').replace(timeline_path)
        expected = round(match['video_duration'] * 5)
        if abs(len(arrays[0]) - expected) > 2:
            raise RuntimeError(f'整场解码覆盖不完整: {len(arrays[0])} vs {expected}')
        if not np.allclose(arrays[0], np.arange(len(arrays[0]))/5):
            raise RuntimeError('时间线不连续')
        rallies, uncertain = stage('analyze', lambda: upstream.analyze_intervals(audio['centers'], *arrays))
        upstream.save_results(rallies, uncertain, args.match, str(out))
        state['stage'] = 'complete'
        summary = {'match': args.match, 'status': 'complete', 'quality_approved': False,
                   'rallies': len(rallies), 'uncertain': len(uncertain), 'whistles': len(audio['centers']),
                   'frames': len(arrays[0]), 'last_frame_seconds': float(arrays[0][-1]),
                   'video_seconds': match['video_duration'], 'timings_seconds': timings,
                   'stage_total_seconds': sum(timings.values()), 'this_run_seconds': time.monotonic()-started,
                   'video_realtime_factor': match['video_duration']/timings['video_models'],
                   'max_rss_mib': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,
                   'gpu_peak_allocated_mib': torch.cuda.max_memory_allocated()/1024**2}
        write_json(out / 'summary.json', summary)
        print(json.dumps(summary, ensure_ascii=False), flush=True)
    except BaseException as error:
        state.update(stage='failed', error=repr(error))
        raise
    finally:
        stop.set(); thread.join(timeout=2); sample()


if __name__ == '__main__':
    main()
