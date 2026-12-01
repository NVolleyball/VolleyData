"""按清单下载公开比赛分P；支持断点续传、ffprobe 参数记录与共享资产索引。"""
import argparse
import concurrent.futures
import html
import json
import os
from pathlib import Path
import subprocess
import threading
import time

from yt_dlp import YoutubeDL


def save(path, value):
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    temp.replace(path)


def probe_media(path):
    result = subprocess.run([
        'ffprobe', '-v', 'error', '-show_format', '-show_streams', '-of', 'json', str(path)
    ], check=True, capture_output=True, text=True)
    probe = json.loads(result.stdout)
    next(s for s in probe['streams'] if s['codec_type'] == 'video')
    next(s for s in probe['streams'] if s['codec_type'] == 'audio')
    return probe


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--manifest', type=Path, required=True)
    ap.add_argument('--directory', type=Path, required=True)
    ap.add_argument('--workers', type=int, default=3)
    ap.add_argument('--min-duration', type=int, default=1800,
                    help='最小时长阈值（秒），低于该值停止下载以过滤短附片；设为 0 关闭')
    args = ap.parse_args()
    plan = json.loads(args.manifest.read_text())
    root = args.directory.resolve()
    root.mkdir(parents=True, exist_ok=True)
    save(root / 'selection.json', plan)
    stop = threading.Event()

    def monitor():
        while not stop.is_set():
            with (root / 'resources.jsonl').open('a') as f:
                f.write(json.dumps({'time': time.time(), 'pid': os.getpid(),
                                    'loadavg': os.getloadavg()}) + '\n')
            stop.wait(300)

    threading.Thread(target=monitor, daemon=True).start()

    def fetch(match):
        key = f"{match['bvid']}_p{match['page']}"
        directory = root / key
        directory.mkdir(exist_ok=True)
        path = directory / 'match.mp4'
        state_path = directory / 'status.json'
        source = f"https://www.bilibili.com/video/{match['bvid']}/?p={match['page']}"
        state = dict(match, source=source, status='preparing', path=str(path))
        save(state_path, state)
        last = 0.0

        def progress(event):
            nonlocal last
            now = time.monotonic()
            if now - last < 15 and event['status'] != 'finished':
                return
            last = now
            state.update(status='downloading', updated_unix=time.time(),
                         stream_downloaded_bytes=event.get('downloaded_bytes'),
                         stream_total_bytes=event.get('total_bytes'),
                         bytes_per_second=event.get('speed'))
            save(state_path, state)

        def postprocess(event):
            state.update(status='postprocessing', updated_unix=time.time(),
                         postprocessor=event.get('postprocessor'))
            save(state_path, state)

        try:
            if not path.exists():
                options = {
                    'proxy': '', 'noplaylist': True, 'cachedir': False,
                    'format': 'bestvideo[height=1080][vcodec^=avc1]+bestaudio[ext=m4a]',
                    'outtmpl': str(directory / 'match.%(ext)s'),
                    'merge_output_format': 'mp4', 'continuedl': True,
                    'socket_timeout': 30, 'retries': 8, 'fragment_retries': 8,
                    'quiet': True, 'noprogress': True, 'progress_hooks': [progress],
                    'postprocessor_hooks': [postprocess],
                }
                with YoutubeDL(options) as ydl:
                    info = ydl.extract_info(source, download=False)
                    duration = info.get('duration') or 0
                    if args.min_duration > 0 and duration < args.min_duration:
                        raise ValueError(
                            f'分P时长仅 {duration} 秒，低于最小时长阈值 {args.min_duration} 秒'
                        )
                    save(directory / 'source.json', {
                        'source': source, 'title': info.get('title'),
                        'uploader': info.get('uploader'), 'uploader_id': info.get('uploader_id'),
                        'selected_id': info.get('id'), 'duration': info.get('duration'),
                        'format_id': info.get('format_id'), 'downloaded_at': time.time(),
                        'formats': [{k: f.get(k) for k in (
                            'format_id', 'width', 'height', 'fps', 'vcodec', 'acodec',
                            'filesize', 'filesize_approx'
                        )} for f in info.get('requested_formats', [])],
                    })
                    ydl.process_info(info)
            state.update(status='probing', updated_unix=time.time())
            save(state_path, state)
            probe = probe_media(path)
            save(directory / 'ffprobe.json', probe)
            video = next(s for s in probe['streams'] if s['codec_type'] == 'video')
            state.update(status='complete', bytes=path.stat().st_size,
                         width=video.get('width'), height=video.get('height'),
                         duration=float(probe['format']['duration']),
                         fps=video['avg_frame_rate'], updated_unix=time.time())
            save(state_path, state)
            print('完成', key, state['bytes'], state['fps'], flush=True)
        except Exception as exc:
            state.update(status='failed', error=str(exc), updated_unix=time.time())
            save(state_path, state)
            print('失败', key, type(exc).__name__, flush=True)
        return state

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(fetch, plan['matches']))
    stop.set()
    complete = all(r['status'] == 'complete' for r in results)
    save(root / 'manifest.json', {'status': 'complete' if complete else 'partial',
                                 'matches': results, 'updated_unix': time.time()})
    cards = []
    for r in results:
        label = html.escape(r['title'])
        link = html.escape(r['source'], quote=True)
        rel = Path(r['path']).relative_to(root).as_posix()
        media = f'<video controls preload="none" src="{rel}"></video>' if r['status'] == 'complete' else '<p>下载尚未完成</p>'
        cards.append(f'<section><h2>{label}</h2><a href="{link}">原始来源</a>{media}</section>')
    (root / 'index.html').write_text(
        '<!doctype html><meta charset="utf-8"><title>比赛素材</title>'
        '<style>body{max-width:1000px;margin:32px auto;font-family:sans-serif;background:#eee}'
        'section{padding:20px;margin:20px 0;background:white}video{width:100%;display:block;margin-top:12px}</style>'
        '<h1>比赛素材</h1><p>原始分 P 主视频。</p>'
        + ''.join(cards))
    return 0 if complete else 1


if __name__ == '__main__':
    raise SystemExit(main())
