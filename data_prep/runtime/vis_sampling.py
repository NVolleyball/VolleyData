"""保存分辨率归一化的比分牌与源 PTS。每个完成的局部窗口可单独复用。"""
import json
import re
import subprocess
from pathlib import Path


def save(path, data):
    tmp = path.with_suffix(path.suffix + '.new')
    tmp.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2))
    tmp.replace(path)


def load(path):
    return json.loads(path.read_text())


def probe(video):
    info = json.loads(subprocess.check_output([
        'ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
        'stream=width,height,start_time:format=duration', '-of', 'json', str(video)]))
    s = info['streams'][0]
    return s['width'], s['height'], float(info['format']['duration']), float(s.get('start_time', 0))


def extract(video, directory, profile, window=None):
    directory.mkdir(exist_ok=True, parents=True)
    index = directory / 'index.json'
    w, h, duration, start = probe(video)
    meta = [str(video.resolve()), video.stat().st_size, video.stat().st_mtime_ns,
            profile['reference'], profile['crop'], window, profile['dense_hz']]
    if index.exists():
        cached = load(index)
        if cached['source'] == meta and all((directory / f['frame']).exists() for f in cached['frames']):
            return cached['frames']
    rw, rh = profile['reference']
    x, y, cw, ch = profile['crop']
    sx, sy = w/rw, h/rh
    crop = [round(a*b/2)*2 for a, b in zip([cw,ch,x,y], [sx,sy,sx,sy])]
    filters = ['crop=' + ':'.join(map(str,crop)), f'scale={cw}:{ch}']
    cmd = ['ffmpeg','-nostdin','-hide_banner','-copyts','-threads','3','-filter_threads','1']
    if window is None:
        cmd += ['-skip_frame','nokey']
    else:
        lo, hi = window
        cmd += ['-ss',str(max(0,lo-start)), '-t',str(hi-lo+0.1)]
        filters.insert(0, f"select='isnan(prev_selected_t)+gte(t-prev_selected_t,{1/profile['dense_hz']-0.001})'")
    cmd += ['-i',str(video),'-map','0:v:0','-an','-vf',','.join(filters+['showinfo']),
            '-vsync','0','-threads','1','-q:v','2','-y',str(directory/'%06d.jpg')]
    with (directory/'decode.log').open('w') as log:
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=log, check=True)
    frames = []
    for line in (directory/'decode.log').read_text().splitlines():
        m = re.search(r'\bn:\s*(\d+).*?pts_time:([\d.eE+-]+)',line)
        if m:
            frame = f'{int(m[1])+1:06}.jpg'
            if not (directory/frame).exists():
                raise RuntimeError(frame)
            frames.append({'frame':frame,'pts':float(m[2])})
    if not frames:
        raise ValueError(f'抽帧结果为空 {directory}')
    save(index, {'source':meta,'frames':frames})
    return frames
