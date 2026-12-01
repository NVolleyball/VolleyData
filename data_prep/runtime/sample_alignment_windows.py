#!/usr/bin/env python3
"""对人工选定的视频窗口密集抽帧，保留解码 PTS；不读取官方时间标签。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import subprocess
from PIL import Image, ImageDraw


def extract(group, videos, root):
    dest = root / 'review' / 'evidence' / group['id']
    dest.mkdir(parents=True, exist_ok=True)
    index = dest / 'index.json'
    if index.exists():
        return json.loads(index.read_text())
    step = group['step']
    command = ['ffmpeg', '-hide_banner', '-threads', '2', '-copyts', '-ss', str(group['start']),
               '-i', videos[str(group['match'])], '-to', str(group['end']),
               '-vf', f"select='isnan(prev_selected_t)+gte(t-prev_selected_t,{step-.001})',scale=1280:-1,showinfo",
               '-vsync', '0', '-q:v', '3', '-y', str(dest / '%05d.jpg')]
    with (dest / 'decode.log').open('w') as log:
        subprocess.run(command, stdout=subprocess.DEVNULL, stderr=log, check=True)
    frames = []
    for line in (dest / 'decode.log').read_text().splitlines():
        m = re.search(r'\bn:\s*(\d+).*?pts_time:([0-9.e+-]+)', line)
        if m and float(m[2]) < group['end']:
            frames.append({'pts': float(m[2]), 'image': f'review/evidence/{group["id"]}/{int(m[1])+1:05d}.jpg'})
    if not frames or not group['start']-.1 <= frames[0]['pts'] <= group['start']+.1:
        raise ValueError(f'PTS/抽帧异常: {group}, {frames[:1]}')
    pages = []
    for page, start in enumerate(range(0, len(frames), 12)):
        chunk = frames[start:start+12]
        sheet = Image.new('RGB', (1280, ((len(chunk)+1)//2)*385), 'white')
        draw = ImageDraw.Draw(sheet)
        for i, frame in enumerate(chunk):
            x, y = i%2*640, i//2*385
            sheet.paste(Image.open(root / frame['image']).resize((640,360)), (x,y))
            draw.text((x+5,y+363),f"#{start+i} PTS={frame['pts']:.5f}s",fill='black')
        name = f'review/evidence/{group["id"]}/sheet_{page}.jpg'
        sheet.save(root / name); pages.append(name)
    result = dict(group, frames=frames, sheets=pages, time_basis='ffmpeg 解码 PTS，秒；非官方时间')
    index.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment', type=Path, required=True)
    parser.add_argument('--windows', type=Path, required=True)
    args = parser.parse_args()
    videos = {str(m['vis_match']):m['path'] for m in json.loads((args.experiment/'plan.json').read_text())['matches']}
    groups = json.loads(args.windows.read_text())
    with ThreadPoolExecutor(max_workers=3) as pool:
        for result in pool.map(lambda g:extract(g,videos,args.experiment),groups):
            print(result['id'], len(result['frames']), flush=True)


if __name__ == '__main__':
    main()
