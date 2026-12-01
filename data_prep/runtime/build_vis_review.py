#!/usr/bin/env python3
"""生成自包含的 VIS 检索审阅页；录像用原文件符号链接复用。"""
import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment', type=Path, required=True)
    args = parser.parse_args()
    p = args.experiment
    review = p/'review'
    (review/'videos').mkdir(parents=True, exist_ok=True)
    plan = json.loads((p/'plan.json').read_text())
    data = []
    for m in plan['matches']:
        mid = str(m['vis_match'])
        link = review/'videos'/f'{mid}.mp4'
        if not link.is_symlink():
            link.symlink_to(m['path'])
        data.append({'id': mid, 'title': m['title'], 'bvid': m['bvid'], 'offset': 620 if mid == '16121' else 664,
                     'rallies': json.loads((p/'derived'/mid/'rallies.json').read_text()),
                     'summary': json.loads((p/'derived'/mid/'summary.json').read_text()),
                     'gallery': [x.name for x in sorted(review.glob(f'{mid}_*.jpg'))]})
    html = Path(__file__).with_name('vis_review.html').read_text()
    html = html.replace('__DATA__', json.dumps(data, ensure_ascii=False).replace('</', '<\\/'))
    html = html.replace('__OBSERVATIONS__', (p/'observations.json').read_text().replace('</', '<\\/'))
    (review/'index.html').write_text(html)
    approval = review/'approval.json'
    if not approval.exists():
        approval.write_text(json.dumps({'status': 'pending', 'reviewer': None,
                                       'scope': '同场身份、跨局时间结构与先导锚点；未验收全场精确对齐'}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
