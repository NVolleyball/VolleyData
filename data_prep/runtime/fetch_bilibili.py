"""按冻结清单下载公开比赛分P；断点续传、媒体探测与共享资产索引。"""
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


def verify(path, expected):
    result = subprocess.run([
        'ffprobe', '-v', 'error', '-show_format', '-show_streams', '-of', 'json', str(path)
    ], check=True, capture_output=True, text=True)
    probe = json.loads(result.stdout)
    video = next(s for s in probe['streams'] if s['codec_type'] == 'video')
    audio = next(s for s in probe['streams'] if s['codec_type'] == 'audio')
    duration = float(probe['format']['duration'])
    if (video['width'], video['height'], video['codec_name']) != (1920, 1080, 'h264'):
        raise ValueError('媒体不是指定的1080p H.264')
    if audio['codec_name'] != 'aac' or abs(duration - expected) > 3:
        raise ValueError('音频格式或时长不符合冻结清单')
    # 检查头、中、尾解码；这不是全片逐帧检查或比赛完整性验收。
    for start in [0, duration / 2, max(0, duration - 4)]:
        subprocess.run([
            'ffmpeg', '-v', 'error', '-xerror', '-threads', '2', '-ss', str(start),
            '-i', str(path), '-t', '2', '-map', '0:v:0', '-map', '0:a:0',
            '-f', 'null', '-'
        ], check=True, capture_output=True, text=True)
    return probe


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--manifest', type=Path, required=True)
    ap.add_argument('--directory', type=Path, required=True)
    ap.add_argument('--workers', type=int, default=3)
    args = ap.parse_args()
    if args.workers < 1:
        ap.error('并发数必须为正数')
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
                    if abs(info['duration'] - match['expected_duration']) > 3:
                        raise ValueError('线上分P时长变化，停止该条下载')
                    save(directory / 'source.json', {
                        'source': source, 'title': info.get('title'),
                        'uploader': info.get('uploader'), 'uploader_id': info.get('uploader_id'),
                        'selected_id': info.get('id'), 'duration': info.get('duration'),
                        'format_id': info.get('format_id'), 'downloaded_at': time.time(),
                        'selection': '仅指定分P，原始时间轴，无裁剪，无重编码',
                        'formats': [{k: f.get(k) for k in (
                            'format_id', 'width', 'height', 'fps', 'vcodec', 'acodec',
                            'filesize', 'filesize_approx'
                        )} for f in info.get('requested_formats', [])],
                    })
                    ydl.process_info(info)
            state.update(status='verifying', updated_unix=time.time())
            save(state_path, state)
            probe = verify(path, match['expected_duration'])
            save(directory / 'ffprobe.json', probe)
            video = next(s for s in probe['streams'] if s['codec_type'] == 'video')
            state.update(status='complete', bytes=path.stat().st_size,
                         duration=float(probe['format']['duration']),
                         fps=video['avg_frame_rate'], updated_unix=time.time(),
                         verification='音视频流、分辨率、时长及头中尾各2秒解码；未验收比赛内容')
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
        '<!doctype html><meta charset="utf-8"><title>五场比赛素材</title>'
        '<style>body{max-width:1000px;margin:32px auto;font-family:sans-serif;background:#eee}'
        'section{padding:20px;margin:20px 0;background:white}video{width:100%;display:block;margin-top:12px}</style>'
        '<h1>五场比赛素材</h1><p>保留主视频原始时间轴。媒体检查不等于比赛完整性或标注对齐验收。</p>'
        + ''.join(cards))
    return 0 if complete else 1


if __name__ == '__main__':
    raise SystemExit(main())
