#!/usr/bin/env python3
"""按冻结的抽帧清单生成本地录像接触表，不执行自动识别。依赖 Pillow、ffmpeg。"""
import argparse
import concurrent.futures
import json
from pathlib import Path
import subprocess
from PIL import Image, ImageDraw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan', type=Path, required=True)
    parser.add_argument('--samples', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    matches = {str(m['vis_match']): m for m in json.loads(args.plan.read_text())['matches']}
    groups = json.loads(args.samples.read_text())
    frames = args.output/'frames'
    frames.mkdir(parents=True, exist_ok=True)

    def one(job):
        mid, t = job
        path = frames/f'{mid}_{t}.jpg'
        if not path.exists():
            subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(t), '-i', matches[mid]['path'],
                            '-frames:v', '1', '-vf', 'scale=640:-1', '-y', str(path)], check=True)

    jobs = sorted(set((str(g['match']), t) for g in groups for t in g['times']))
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(one, jobs))
    for group in groups:
        times = group['times']
        canvas = Image.new('RGB', (1280, ((len(times)+1)//2)*390), 'white')
        draw = ImageDraw.Draw(canvas)
        for i, t in enumerate(times):
            x, y = i % 2*640, i//2*390
            canvas.paste(Image.open(frames/f'{group["match"]}_{t}.jpg'), (x, y))
            draw.text((x+5, y+363), f'{group["match"]}: video {t}s', fill='black')
        canvas.save(args.output/f'{group["label"]}.jpg')


if __name__ == '__main__':
    main()
