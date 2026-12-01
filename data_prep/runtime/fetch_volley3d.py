"""公开数据并发续传；保留已有连续前缀，按区间记录有效字节。"""
import argparse
import concurrent.futures
import json
import os
import threading
import time
import zipfile
from pathlib import Path

import requests

URL = 'https://www.kaggle.com/api/v1/datasets/download/nhwanigasingha/volliq-multiangle-volleyball-dataset'
SIZE = 55791917380


def save(path, value):
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2))
    temporary.replace(path)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--directory', type=Path, required=True)
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--name', default='volliq.zip')
    ap.add_argument('--url', default=URL)
    ap.add_argument('--expected-bytes', type=int, default=SIZE)
    ap.add_argument('--format', choices=['zip', 'raw'], default='zip')
    ap.add_argument('--chunk-mib', type=int, default=64)
    args = ap.parse_args()
    url, size = args.url, args.expected_bytes
    if Path(args.name).name != args.name or args.workers < 1 or size < 1 or args.chunk_mib < 1:
        ap.error('文件名必须为单个名称，大小与并发数必须为正数')
    root = args.directory
    root.mkdir(parents=True, exist_ok=True)
    final = root / args.name
    part = root / (args.name + '.part')
    journal = root / (Path(args.name).stem + '.ranges.json')
    status_path = root / (args.name + '.status.json')
    if final.exists():
        assert final.stat().st_size == size
        if args.format == 'zip':
            with zipfile.ZipFile(final) as z:
                print('复用已完成 ZIP：', len(z.infolist()), '个条目')
        else:
            print('复用已完成文件：', final)
        return
    if journal.exists():
        state = json.loads(journal.read_text())
        assert state['total_bytes'] == size and state['url'] == url
        if not part.exists():
            raise RuntimeError('续传日志存在但部分文件丢失，不能据日志跳过数据')
    else:
        prefix = part.stat().st_size if part.exists() else 0
        assert 0 <= prefix <= size
        chunk = args.chunk_mib * 1024 * 1024
        state = {'url': url, 'total_bytes': size, 'prefix_bytes': prefix,
                 'ranges': [[start, min(start + chunk, size), 0]
                            for start in range(prefix, size, chunk)]}
        save(journal, state)
    # 只接受遵守 Range 的正式文件响应，不把 HTML 或完整响应写进分段位置。
    probe = requests.get(url, headers={'Range': 'bytes=0-0'}, stream=True, timeout=60)
    probe.raise_for_status()
    if probe.status_code != 206 or probe.headers.get('Content-Range') != f'bytes 0-0/{size}':
        raise RuntimeError('下载源不再支持预期的字节区间或大小发生变化')
    probe.close()
    fd = os.open(part, os.O_CREAT | os.O_RDWR, 0o664)
    lock = threading.Lock()
    started = time.monotonic()
    initial = state['prefix_bytes'] + sum(r[2] for r in state['ranges'])
    last_saved = 0.0

    def record(force=False, status='downloading', error=None):
        nonlocal last_saved
        with lock:
            now = time.monotonic()
            if not force and now - last_saved < 15:
                return
            # 先刷新数据，再写已完成区间，避免恢复时跳过未持久化内容。
            os.fsync(fd)
            save(journal, state)
            received = state['prefix_bytes'] + sum(r[2] for r in state['ranges'])
            info = {'name': args.name, 'source': url, 'path': str(part),
                    'expected_bytes': size, 'bytes_received': received,
                    'percent': round(received * 100 / size, 3), 'pid': os.getpid(),
                    'status': status, 'range_journal': str(journal),
                    'workers': args.workers, 'updated_unix': time.time(),
                    'bytes_per_second': round((received - initial) / max(1, now - started)),
                    'note': '并发分段文件可能含空洞，进度以有效区间字节数为准，不看文件逻辑大小。'}
            if error:
                info['error'] = error
            save(status_path, info)
            (root / (Path(args.name).stem + '-download-report.md')).write_text(
                f'# {args.name} 下载运行记录\n\n'
                f'- 状态：`{status}`\n- 有效数据：{received:,} / {size:,} 字节（{info["percent"]}%）\n'
                f'- 当前会话平均速度：{info["bytes_per_second"]:,} 字节/秒\n'
                f'- 尚未完成时不得将 `.part` 作为完整文件；断点状态在 `{journal.name}`。\n')
            last_saved = now

    def transfer(segment):
        first, end, _ = segment
        for attempt in range(12):
            with lock:
                start = first + segment[2]
            if start == end:
                return
            try:
                # 每次从官方入口重新解析重定向，避免长下载沿用过期签名地址。
                with requests.get(url, headers={'Range': f'bytes={start}-{end-1}'},
                                  stream=True, timeout=(30, 90)) as response:
                    response.raise_for_status()
                    expected = f'bytes {start}-{end-1}/{size}'
                    if response.status_code != 206 or response.headers.get('Content-Range') != expected:
                        raise RuntimeError('服务器未按请求区间返回数据')
                    for content in response.iter_content(1024 * 1024):
                        if not content:
                            continue
                        if start + len(content) > end:
                            raise RuntimeError('响应超出请求区间')
                        view = memoryview(content)
                        while view:
                            n = os.pwrite(fd, view, start)
                            start += n
                            view = view[n:]
                            with lock:
                                segment[2] += n
                        record()
                if start != end:
                    raise RuntimeError('区间响应提前结束')
                record(force=True)
                return
            except Exception:
                record(force=True)
                if attempt == 11:
                    raise
                time.sleep(min(60, 5 * (attempt + 1)))
        raise RuntimeError('区间未完成')

    try:
        record(force=True)
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            for _ in pool.map(transfer, [s for s in state['ranges'] if s[2] != s[1] - s[0]]):
                pass
        assert state['prefix_bytes'] + sum(r[2] for r in state['ranges']) == size
        os.ftruncate(fd, size)
        os.fsync(fd)
        entries = None
        if args.format == 'zip':
            with zipfile.ZipFile(part) as z:
                entries = len(z.infolist())
        record(force=True, status='downloaded_archive_directory_checked' if args.format == 'zip' else 'downloaded_size_checked')
        part.replace(final)
        info = json.loads(status_path.read_text())
        info.update(path=str(final), format=args.format,
                    verification='有效区间覆盖与来源总字节数' +
                    ('、ZIP 中央目录；未逐文件解压验收' if args.format == 'zip' else '；文件内容需单独验证'))
        if entries is not None:
            info['zip_entries'] = entries
        save(status_path, info)
        print('完成：', final, entries, flush=True)
    except Exception as exc:
        record(force=True, status='partial_or_failed', error=str(exc))
        raise
    finally:
        os.close(fd)


if __name__ == '__main__':
    main()
