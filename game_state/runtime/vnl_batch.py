"""按冻结片段清单准备 VNL 输入、运行两条现有推理入口并汇总诊断。"""
import argparse
import concurrent.futures
import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
PYTHON = ROOT / 'external-data/volley3d/envs/core/bin/python'


def read(path):
    return json.loads(path.read_text())


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2))


def probe(path):
    return json.loads(subprocess.check_output([
        'ffprobe', '-v', 'error', '-select_streams', 'v:0', '-count_frames',
        '-show_entries', 'stream=width,height,r_frame_rate,nb_read_frames,duration',
        '-of', 'json', str(path)], text=True))['streams'][0]


def command(args, log, env=None):
    with log.open('w') as stream:
        stream.write(json.dumps([str(a) for a in args], ensure_ascii=False) + '\n')
        stream.flush()
        subprocess.run([str(a) for a in args], stdout=stream, stderr=subprocess.STDOUT,
                       env=env, check=True, cwd=ROOT)


def prepare(root, plan):
    for clip in plan['clips']:
        dest = root / clip['input']
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            command(['ffmpeg', '-nostdin', '-v', 'error', '-ss', clip['start_seconds'],
                     '-i', clip['source_video'], '-t', clip['duration_seconds'], '-an',
                     '-r', clip['source_probe']['r_frame_rate'], '-c:v', 'libx264',
                     '-preset', 'fast', '-crf', '18', '-pix_fmt', 'yuv420p',
                     '-threads', '4', '-movflags', '+faststart', dest], dest.parent / 'extract.log')
        info = probe(dest)
        assert abs(float(info['duration']) - clip['duration_seconds']) < .12, info
        write(dest.parent / 'input_probe.json', info)
        print('已准备', clip['id'], info['nb_read_frames'], flush=True)


def monitor(root, stop):
    while True:
        sample = {'time': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                  'loadavg': os.getloadavg(),
                  'completed': [str(p.relative_to(root)) for p in root.glob('clips/*/*/result.json')]}
        try:
            sample['gpu'] = subprocess.check_output([
                'nvidia-smi', '--query-gpu=index,memory.used,utilization.gpu', '--format=csv'], text=True)
        except subprocess.CalledProcessError as exc:
            sample['gpu_error'] = str(exc)
        with (root / 'resources.jsonl').open('a') as f:
            f.write(json.dumps(sample, ensure_ascii=False) + '\n')
        if stop.wait(300):
            return


def run_model(root, plan, name):
    spec = plan['models'][name]
    env = dict(os.environ, CUDA_VISIBLE_DEVICES=str(spec['gpu']), OMP_NUM_THREADS='4',
               OPENBLAS_NUM_THREADS='4')
    for clip in plan['clips']:
        folder = root / 'clips' / clip['id']
        output = folder / name
        expected = int(read(folder / 'input_probe.json')['nb_read_frames'])
        if (output / 'result.json').exists():
            assert read(output / 'result.json')['frames'] == expected
            continue
        command([PYTHON, ROOT / spec['entry'], '--video', folder / 'input.mp4',
                 '--output', output, '--frames', expected], folder / f'{name}.log', env)
        assert read(output / 'result.json')['frames'] == expected
        print('推理完成', name, clip['id'], expected, flush=True)


def report(root, plan):
    rows = []
    for clip in plan['clips']:
        folder = root / 'clips' / clip['id']
        info = read(folder / 'input_probe.json')
        n = int(info['nb_read_frames'])
        if not (folder / 'input.jpg').exists():
            command(['ffmpeg', '-nostdin', '-v', 'error', '-i', folder / 'input.mp4',
                     '-frames:v', '1', '-q:v', '3', folder / 'input.jpg'], folder / 'poster.log')
        deep, ball = [read(folder / name / 'result.json') for name in ['deep-eiou', 'wasb']]
        assert deep['frames'] == ball['frames'] == n
        candidates = read(folder / 'wasb/candidates.json')
        assert [x['frame'] for x in candidates] == list(range(n))
        missing, longest = 0, 0
        for item in candidates:
            missing = 0 if item['visible'] else missing + 1
            longest = max(longest, missing)
        for name in ['deep-eiou', 'wasb']:
            src = folder / name / 'overlay.mp4'
            dest = folder / name / 'overlay-h264.mp4'
            if not dest.exists():
                command(['ffmpeg', '-nostdin', '-v', 'error', '-i', src, '-an',
                         '-c:v', 'libx264', '-preset', 'fast', '-crf', '20',
                         '-pix_fmt', 'yuv420p', '-threads', '4', '-movflags', '+faststart', dest],
                        folder / f'{name}-encode.log')
            overlay = probe(dest)
            assert int(overlay['nb_read_frames']) == n
            assert abs(float(overlay['duration']) - float(info['duration'])) < .12
        row = dict(clip, frames=n, fps=deep['fps'], track_rows=deep['track_rows'],
                   unique_ids=len(deep['unique_ids']),
                   mean_tracks=round(sum(deep['tracks_per_frame']) / n, 2),
                   ball_frames=ball['frames_with_detection'],
                   ball_fraction=round(ball['frames_with_detection'] / n, 4),
                   longest_no_candidate_frames=longest,
                   deep_elapsed=deep['elapsed_seconds'], wasb_elapsed=ball['elapsed_seconds'])
        rows.append(row)
    review = root / 'review'
    review.mkdir(exist_ok=True)
    write(root / 'results.json', {'protocol': plan['protocol'], 'quality_approved': False,
          'clips': rows, 'total_frames': sum(r['frames'] for r in rows),
          'total_ball_frames': sum(r['ball_frames'] for r in rows),
          'note': '唯一诊断汇总；候选帧比例不是召回率，ID总数不是ID切换次数。'})
    write(root / 'validation.json', {'input_and_both_outputs_frame_counts_equal': True,
          'candidate_indices_complete': True, 'h264_durations_match': True, 'clips': len(rows)})
    if not (review / 'approval.json').exists():
        write(review / 'approval.json', {'status': 'pending', 'human_approved': False,
              'notes': '', 'clips': {r['id']: {'tracking': 'pending', 'ball': 'pending', 'notes': ''}
                                      for r in rows}})
    shutil.copyfile(ROOT / 'review_tools/client.js', review / 'review-client.js')
    shutil.copyfile(Path(__file__).with_name('vnl_review.html'), review / 'index.html')
    print(json.dumps(rows, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment', type=Path, required=True)
    parser.add_argument('--model', choices=['deep-eiou', 'wasb'], help='只续跑指定模型；默认运行两者')
    parser.add_argument('stage', choices=['prepare', 'run', 'report'])
    args = parser.parse_args()
    root = args.experiment.resolve()
    root.relative_to(ROOT / 'experiments')
    plan = read(root / 'plan.json')
    if args.stage == 'prepare':
        prepare(root, plan)
    elif args.stage == 'report':
        report(root, plan)
    else:
        # prepare 必须完整结束再启动 GPU 工作，避免并发裁片时读到半成品。
        for clip in plan['clips']:
            folder = root / 'clips' / clip['id']
            if not (folder / 'input_probe.json').exists():
                raise RuntimeError(f'请先完成 prepare：{clip["id"]}')
        stop = threading.Event()
        worker = threading.Thread(target=monitor, args=(root, stop), daemon=True)
        worker.start()
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                names = [args.model] if args.model else plan['models']
                futures = [pool.submit(run_model, root, plan, name) for name in names]
                for future in futures:
                    future.result()
        finally:
            stop.set()
            worker.join()


if __name__ == '__main__':
    main()
