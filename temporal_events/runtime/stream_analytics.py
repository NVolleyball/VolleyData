"""整场 VideoMAE 状态推理：固定内存、批处理、逐批落盘和断点续跑。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import json
import os
from pathlib import Path
import resource
import subprocess
import time

import cv2
import numpy as np
import torch
from transformers import VideoMAEForVideoClassification, VideoMAEImageProcessor


def write_json(path, value):
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    tmp.replace(path)


def video_info(path):
    result = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0',
                             '-show_streams', '-of', 'json', str(path)],
                            check=True, capture_output=True, text=True)
    stream = json.loads(result.stdout)['streams'][0]
    n, d = map(int, stream['r_frame_rate'].split('/'))
    # 直接记录显示时间戳，避免 avg/r 帧率舍入差异在整场内累计。
    packets = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0',
                              '-show_entries', 'packet=pts_time', '-of', 'csv=p=0', str(path)],
                             check=True, capture_output=True, text=True)
    pts = np.sort(np.asarray([float(line) for line in packets.stdout.splitlines() if line.strip()]))
    if len(pts) != int(stream['nb_frames']) or np.any(np.diff(pts) <= 0):
        raise ValueError('包时间戳不能一一对应显示帧，需要另行逐帧 PTS 解码')
    return dict(fps=n/d, fps_rational=stream['r_frame_rate'], avg_frame_rate=stream['avg_frame_rate'],
                frames=int(stream['nb_frames']), width=stream['width'],
                height=stream['height'], duration_seconds=float(stream['duration']),
                timestamp_source='ffprobe packet pts sorted, one packet per frame',
                max_nominal_timestamp_drift_seconds=float(np.max(np.abs(pts-np.arange(len(pts))/(n/d))))), pts


def iter_windows(video, first, stop, window_frames, samples=16):
    """只保留当前窗口的 16 张 224px 图；跳过的帧仍解码但不转为 BGR。"""
    cap = cv2.VideoCapture(str(video), cv2.CAP_FFMPEG,
                           [cv2.CAP_PROP_N_THREADS, 4])
    if not cap.isOpened():
        raise ValueError(f'无法打开视频：{video}')
    try:
        if first and not cap.set(cv2.CAP_PROP_POS_FRAMES, first):
            raise ValueError('无法定位续跑起点')
        for start in range(first, stop, window_frames):
            end = min(start + window_frames, stop)
            valid = end - start
            # 与上游 _select_frames 的 round(linspace) 一致；短尾重复最后帧。
            indices = (np.rint(np.linspace(0, valid-1, samples)).astype(int)
                       if valid >= samples else np.minimum(np.arange(samples), valid-1))
            selected = set(indices.tolist())
            frames = {}
            for i in range(valid):
                if not cap.grab():
                    raise ValueError(f'提前解码结束：帧 {start+i}，预期直到 {stop}')
                if i in selected:
                    ok, frame = cap.retrieve()
                    if not ok:
                        raise ValueError(f'无法读取帧 {start+i}')
                    frames[i] = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB), (224, 224))
            yield dict(start_frame=start, end_frame_exclusive=end,
                       sample_frames=(indices + start).tolist()), [frames[i] for i in indices]
    finally:
        cap.release()


def next_batch(iterator, size):
    result = []
    for _ in range(size):
        item = next(iterator, None)
        if item is None:
            break
        result.append(item)
    return result


def recover(path, first, stop, window_frames):
    """保留已完成批次；仅截去断电造成的最后一条不完整 JSON。"""
    rows = []
    if not path.exists():
        return rows
    with path.open('rb+') as f:
        while True:
            position = f.tell()
            line = f.readline()
            if not line:
                break
            if not line.endswith(b'\n'):
                f.truncate(position)
                break
            row = json.loads(line)
            expected = rows[-1]['end_frame_exclusive'] if rows else first
            if row['start_frame'] != expected or row['end_frame_exclusive'] != min(expected + window_frames, stop):
                raise ValueError('已存结果时间轴不连续或配置不符')
            rows.append(row)
    return rows


def export(rows, output, fps):
    with (output / 'status.csv').open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=['start_seconds', 'end_seconds', 'state',
                                              'confidence', 'p_no_play', 'p_play', 'p_service'])
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row[k] for k in writer.fieldnames})
    segments = []
    for row in rows:
        if segments and segments[-1]['state'] == row['state']:
            segments[-1]['end_seconds'] = row['end_seconds']
            segments[-1]['windows'] += 1
        else:
            segments.append(dict(start_seconds=row['start_seconds'], end_seconds=row['end_seconds'],
                                 state=row['state'], windows=1))
    write_json(output / 'segments.json', dict(policy='仅合并连续同类窗口，无平滑、无回放过滤、不是回合边界',
                                              segments=segments))
    durations = {}
    for row in rows:
        durations[row['state']] = durations.get(row['state'], 0) + row['end_seconds'] - row['start_seconds']
    return durations


def resources(output, progress, device):
    usage = resource.getrusage(resource.RUSAGE_SELF)
    result = dict(time_unix=time.time(), **progress,
                  rss_peak_mib=usage.ru_maxrss/1024,
                  cpu_user_seconds=usage.ru_utime, cpu_system_seconds=usage.ru_stime)
    if device == 'cuda':
        result['cuda_peak_allocated_mib'] = torch.cuda.max_memory_allocated()/1024**2
        p = subprocess.run(['nvidia-smi', '--query-gpu=index,utilization.gpu,memory.used',
                            '--format=csv,noheader,nounits'], capture_output=True, text=True)
        result['gpu_sample'] = p.stdout.strip()
    with (output / 'resources.jsonl').open('a') as f:
        f.write(json.dumps(result, ensure_ascii=False) + '\n')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--video', type=Path, required=True)
    p.add_argument('--model-dir', type=Path, required=True)
    p.add_argument('--output-dir', type=Path, required=True)
    p.add_argument('--device', choices=['cuda', 'cpu'], default='cuda')
    p.add_argument('--window-frames', type=int, default=30)
    p.add_argument('--batch-size', type=int, default=8)
    p.add_argument('--start-seconds', type=float, default=0)
    p.add_argument('--duration-seconds', type=float)
    p.add_argument('--resume', action='store_true')
    p.add_argument('--verify-upstream', action='store_true', help='首批与原预处理及单窗口推理比较')
    args = p.parse_args()
    if args.window_frames < 16 or args.batch_size < 1 or args.start_seconds < 0 or (args.duration_seconds is not None and args.duration_seconds <= 0):
        p.error('窗口须至少 16 帧，批次/时长须为正，起点非负')
    torch.set_num_threads(4)
    cv2.setNumThreads(1)
    start_time = time.perf_counter()
    info, pts = video_info(args.video)
    first = int(np.searchsorted(pts, args.start_seconds))
    stop = int(np.searchsorted(pts, args.start_seconds+args.duration_seconds)) if args.duration_seconds else info['frames']
    if first >= stop:
        p.error('起点超出视频')
    output = args.output_dir
    output.mkdir(parents=True, exist_ok=True)
    config = dict(schema_version=1, video=str(args.video.resolve()), video_bytes=args.video.stat().st_size,
                  model_dir=str(args.model_dir.resolve()), media=info, start_frame=first, stop_frame=stop,
                  window_frames=args.window_frames, samples=16, preprocessing='upstream_cv2_rgb_resize224_processor',
                  batch_size=args.batch_size, device=args.device, attention='sdpa',
                  dtype='float16' if args.device == 'cuda' else 'float32')
    if (output / 'config.json').exists():
        if not args.resume:
            raise ValueError('输出已存在，请指定 --resume 或使用新目录')
        if json.loads((output / 'config.json').read_text()) != config:
            raise ValueError('续跑配置与已存配置不同')
    else:
        write_json(output / 'config.json', config)
    rows = recover(output / 'windows.jsonl', first, stop, args.window_frames)
    next_frame = rows[-1]['end_frame_exclusive'] if rows else first
    initial_count = len(rows)
    if next_frame == stop:
        print('已有完整时间轴，无需重复推理。', flush=True)
        durations = export(rows, output, info['fps'])
        if not (output / 'summary.json').exists():
            write_json(output / 'summary.json', dict(status='complete', quality_approved=False,
                recovered_after_last_batch=True, windows=len(rows), windows_this_run=0,
                state_duration_seconds=durations, elapsed_seconds_this_run=None,
                note='恢复完整时间轴及导出；上次运行在写汇总前中断，不补造耗时。'))
        write_json(output / 'progress.json', dict(status='complete', next_frame=stop, windows=len(rows)))
        return
    write_json(output / 'progress.json', dict(status='running', next_frame=next_frame, total_frames=stop-first))
    dtype = torch.float16 if args.device == 'cuda' else torch.float32
    model = VideoMAEForVideoClassification.from_pretrained(args.model_dir, torch_dtype=dtype,
                attn_implementation='sdpa', local_files_only=True).to(args.device).eval()
    processor = VideoMAEImageProcessor.from_pretrained(args.model_dir, local_files_only=True)
    classes = [model.config.id2label[i] for i in range(model.config.num_labels)]
    if set(classes) != {'no-play', 'play', 'service'} or model.config.num_frames != 16:
        raise ValueError('模型类别或输入帧数不匹配')
    mean = np.asarray(processor.image_mean, dtype=np.float32).reshape(1, 1, 3, 1, 1)
    std = np.asarray(processor.image_std, dtype=np.float32).reshape(1, 1, 3, 1, 1)
    if not processor.do_rescale or not processor.do_normalize or processor.crop_size != {'height':224, 'width':224} or processor.size != {'shortest_edge':224}:
        raise ValueError('该预处理优化只适用于当前作者配置')
    iterator = iter_windows(args.video, next_frame, stop, args.window_frames)
    last_resource = time.monotonic()
    resources(output, dict(status='start', next_frame=next_frame), args.device)
    inference_seconds = 0
    decode_wait_seconds = 0
    checked = False
    with ThreadPoolExecutor(max_workers=1) as pool, (output / 'windows.jsonl').open('a') as f:
        future = pool.submit(next_batch, iterator, args.batch_size)
        while True:
            t = time.perf_counter()
            batch = future.result()
            decode_wait_seconds += time.perf_counter() - t
            if not batch:
                break
            future = pool.submit(next_batch, iterator, args.batch_size)
            # 224px 输入再经 processor 不会改变尺寸；向量化归一化与上游数值相同。
            array = np.stack([np.stack(frames) for _, frames in batch]).transpose(0, 1, 4, 2, 3).astype(np.float32)
            array = (array * processor.rescale_factor - mean) / std
            tensor = torch.from_numpy(array).to(device=args.device, dtype=dtype)
            t = time.perf_counter()
            with torch.inference_mode():
                logits = model(pixel_values=tensor).logits
                probs = logits.float().softmax(-1).cpu().numpy()
            inference_seconds += time.perf_counter() - t
            if not np.isfinite(probs).all():
                raise ValueError('模型输出非有限值')
            if args.verify_upstream and not checked:
                expected = processor(batch[0][1], return_tensors='pt')['pixel_values']
                delta = float(np.max(np.abs(expected.numpy() - array[:1])))
                with torch.inference_mode():
                    single = model(pixel_values=expected.to(device=args.device, dtype=dtype)).logits.float().softmax(-1).cpu().numpy()[0]
                verification = dict(preprocessing_max_abs_error=delta,
                                    single_vs_batch_probability_max_abs_error=float(np.max(np.abs(single-probs[0]))),
                                    single_label=classes[int(single.argmax())], batch_label=classes[int(probs[0].argmax())])
                write_json(output / 'upstream_verification.json', verification)
                if delta > 1e-6 or single.argmax() != probs[0].argmax():
                    raise ValueError(f'与原预处理/单窗口结果不一致：{verification}')
                checked = True
            for (meta, _), probability in zip(batch, probs):
                state = classes[int(probability.argmax())].upper().replace('-', '_')
                row = dict(**meta, start_seconds=float(pts[meta['start_frame']]),
                           end_seconds=float(pts[meta['end_frame_exclusive']]) if meta['end_frame_exclusive'] < len(pts) else info['duration_seconds'], state=state,
                           confidence=float(probability.max()),
                           **{'p_'+label.replace('-', '_'):float(probability[i]) for i, label in enumerate(classes)})
                rows.append(row)
                f.write(json.dumps(row) + '\n')
            f.flush()
            os.fsync(f.fileno())
            elapsed = time.perf_counter() - start_time
            progress = dict(status='running', windows=len(rows), next_frame=rows[-1]['end_frame_exclusive'],
                            elapsed_seconds_this_run=elapsed,
                            processed_video_seconds_this_run=(rows[-1]['end_frame_exclusive']-next_frame)/info['fps'])
            write_json(output / 'progress.json', progress)
            if (len(rows)-initial_count) % (args.batch_size*20) == 0:
                print(json.dumps(progress), flush=True)
            if time.monotonic() - last_resource >= 300:
                resources(output, progress, args.device)
                last_resource = time.monotonic()
    durations = export(rows, output, info['fps'])
    elapsed = time.perf_counter() - start_time
    result = dict(status='complete', quality_approved=False, windows=len(rows),
                  windows_this_run=len(rows)-initial_count, elapsed_seconds_this_run=elapsed,
                  processed_video_seconds_this_run=(stop-next_frame)/info['fps'],
                  realtime_factor_this_run=(stop-next_frame)/info['fps']/elapsed,
                  inference_seconds=inference_seconds, decode_wait_seconds=decode_wait_seconds,
                  state_duration_seconds=durations, torch_version=torch.__version__,
                  gpu=torch.cuda.get_device_name() if args.device == 'cuda' else None,
                  peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,
                  peak_cuda_allocated_mib=torch.cuda.max_memory_allocated()/1024**2 if args.device == 'cuda' else 0)
    write_json(output / 'summary.json', result)
    write_json(output / 'progress.json', dict(status='complete', next_frame=stop, windows=len(rows)))
    resources(output, dict(status='complete', next_frame=stop), args.device)
    print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
