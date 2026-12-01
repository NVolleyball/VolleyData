#!/usr/bin/env python3
"""抽取转播关键帧比分牌；保留真实 PTS，独立于官方事件时间。"""
import argparse
import json
from pathlib import Path
import re
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--video', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    log = args.output/'decode.log'
    with log.open('w') as f:
        subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'info', '-threads', '4', '-skip_frame', 'nokey',
                        '-i', args.video, '-vf', 'crop=900:110:500:940,showinfo', '-vsync', '0', '-q:v', '2',
                        '-y', str(args.output/'%06d.jpg')], stderr=f, stdout=subprocess.DEVNULL, check=True)
    rows = []
    for line in log.read_text().splitlines():
        m = re.search(r'\bn:\s*(\d+).*?pts_time:([0-9.e+-]+)', line)
        if m:
            row = {'frame': f'{int(m[1])+1:06d}.jpg', 'video_seconds': float(m[2])}
            if not (args.output/row['frame']).exists():
                raise ValueError(row)
            rows.append(row)
    (args.output/'index.json').write_text(json.dumps(rows, indent=2))
    print(json.dumps({'output': str(args.output), 'keyframes': len(rows), 'first': rows[0], 'last': rows[-1]}))


if __name__ == '__main__':
    main()
