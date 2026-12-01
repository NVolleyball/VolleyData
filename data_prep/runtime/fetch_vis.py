#!/usr/bin/env python3
"""下载清单内比赛的官方 VIS 原始 XML，并保留请求与来源。"""
import argparse
import datetime as dt
import json
from pathlib import Path
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan', type=Path, required=True)
    parser.add_argument('--directory', type=Path, required=True)
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    for match in plan['matches']:
        directory = args.directory / str(match['vis_match'])
        directory.mkdir(parents=True, exist_ok=True)
        for name, request_type, options in [('match', 'GetVolleyMatch', ''),
                                            ('live', 'GetVolleyLive', f' Options="{plan["options"]}"')]:
            request = f'<Requests><Request Type="{request_type}" No="{match["vis_match"]}"{options} /></Requests>'
            path = directory / f'{name}.xml'
            expected = 'VolleyLive' if name == 'live' else 'VolleyballMatch'
            if path.exists():
                root = ET.parse(path).getroot()
                if root.tag != expected and root.find('.//' + expected) is None:
                    raise ValueError(f'{path} 缺少 {expected}，请先检查已有响应')
                print(f'复用 {path}', flush=True)
                continue
            (directory / f'{name}.request.xml').write_text(request)
            url = plan['endpoint'] + '?' + urllib.parse.urlencode({'Request': request})
            http_request = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Accept': 'application/xml'})
            with urllib.request.urlopen(http_request, timeout=90) as response:
                data = response.read()
                metadata = {'url': url, 'downloaded_at_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
                            'http_status': response.status, 'bytes': len(data),
                            'content_type': response.headers.get('Content-Type')}
            path.write_bytes(data)
            (directory / f'{name}.metadata.json').write_text(json.dumps(metadata, indent=2))
            root = ET.fromstring(data)
            if root.tag != expected and root.find('.//' + expected) is None:
                raise ValueError(f'{path} 缺少 {expected}，已保留响应供排查')
            print(f'{path}: {len(data)} 字节', flush=True)


if __name__ == '__main__':
    main()
