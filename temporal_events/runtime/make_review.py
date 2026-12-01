"""将运行检查的 JSON 汇总为离线审阅页，不生成质量判定。"""
import argparse
import html
import json
from pathlib import Path


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('run_dir', type=Path)
    args = p.parse_args()
    rows = []
    for file in sorted(args.run_dir.glob('*.json')):
        data = json.loads(file.read_text())
        if 'project' not in data or 'mode' not in data:
            continue
        result = {k:v for k,v in data.items() if k != 'predictions'}
        rows.append(f'<h2>{html.escape(file.name)}</h2><p><a href="../{html.escape(file.name)}">完整 JSON</a></p>'
                    f'<pre>{html.escape(json.dumps(result,ensure_ascii=False,indent=2))}</pre>')
        if data['project'] == 'analytics':
            rows.append('<table><tr><th>窗口（秒）</th><th>模型预测</th><th>置信度</th></tr>')
            for pred in data['predictions']:
                rows.append(f'<tr><td>{pred["start_seconds"]:.2f}–{pred["end_seconds"]:.2f}</td>'
                            f'<td>{html.escape(pred["state"])}</td><td>{pred["confidence"]:.4f}</td></tr>')
            rows.append('</table>')
    target = args.run_dir/'review/index.html'
    target.parent.mkdir(exist_ok=True)
    target.write_text('''<!doctype html><html lang="zh"><meta charset="utf-8">
<title>候选项目运行检查</title><style>body{max-width:960px;margin:32px auto;font:16px/1.6 sans-serif;color:#223}pre{white-space:pre-wrap;background:#f4f5f7;padding:16px}table{border-collapse:collapse}td,th{border:1px solid #ccd;padding:8px}video{max-width:100%}.notice{background:#fff0ce;padding:16px}</style>
<h1>候选项目运行检查</h1><p class="notice">这里只审阅工程运行证据。随机权重没有动作识别意义；作者权重在演示片段上的输出也不构成质量验收。输入带有原项目覆盖图层，无人工真值，不报告准确率。</p>
<h2>运行输入</h2><video controls src="../demo-derived.mp4"></video>
<p>输入来自 volleyball_analytics/assets/readme/11_f1.gif，截取 64 帧，25 FPS。下面的状态分类输出若少于 64 帧，请按 JSON 的 frames_read 判断实际覆盖。</p>
''' + ''.join(rows) + '</html>')
    print(target)


if __name__ == '__main__':
    main()
