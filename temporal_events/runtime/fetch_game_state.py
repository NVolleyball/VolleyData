"""从作者公开 ZIP 按 HTTP Range 获取推理文件；不下载优化器状态。"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import io
import json
import os
from pathlib import Path
import tempfile
import zipfile

import requests
from importlib import import_module

FILE_ID = '18vtJSLIpaRHOlvXNmwvSd9stYYAEsMcK'
SOURCE = f'https://drive.google.com/uc?id={FILE_ID}'


class RemoteZip(io.RawIOBase):
    def __init__(self):
        session = requests.Session()
        response = session.get(SOURCE, timeout=60)
        response.raise_for_status()
        self.url = import_module('gdown.download').get_url_from_gdrive_confirmation(response.text)
        with requests.get(self.url, headers={'Range': 'bytes=-65536'}, timeout=60) as r:
            r.raise_for_status()
            if r.status_code != 206:
                raise RuntimeError('服务器不支持范围读取，请使用 gdown 完整下载')
            self.size = int(r.headers['Content-Range'].split('/')[-1])
            self.tail = r.content
        self.position = 0

    def seekable(self):
        return True

    def seek(self, offset, whence=0):
        self.position = offset + (0 if whence == 0 else self.position if whence == 1 else self.size)
        return self.position

    def tell(self):
        return self.position

    def get_range(self, start, end):
        with requests.get(self.url, headers={'Range': f'bytes={start}-{end}'}, timeout=(30, 120)) as r:
            r.raise_for_status()
            expected = f'bytes {start}-{end}/{self.size}'
            if r.status_code != 206 or r.headers.get('Content-Range') != expected:
                raise RuntimeError(f'响应范围错误：{r.headers.get("Content-Range")}, 预期 {expected}')
            data = r.content
            if len(data) != end-start+1:
                raise RuntimeError('下载字节数不完整')
            return data

    def read(self, size=-1):
        end = self.size if size < 0 else min(self.size, self.position+size)
        if end <= self.position:
            return b''
        if self.position >= self.size-len(self.tail):
            data = self.tail[self.position-(self.size-len(self.tail)):end-(self.size-len(self.tail))]
        else:
            data = self.get_range(self.position, end-1)
        self.position = end
        return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--list-only', action='store_true')
    p.add_argument('--workers', type=int, default=8)
    args = p.parse_args()
    required = ['config.json', 'preprocessor_config.json', 'model.safetensors', 'source.json']
    if not args.list_only and all((args.output / name).is_file() for name in required):
        source = json.loads((args.output / 'source.json').read_text())
        if source.get('source') == SOURCE:
            print(f'复用已有推理资产：{args.output}')
            return
    remote = RemoteZip()
    with zipfile.ZipFile(remote) as z:
        infos = z.infolist()
    for item in infos:
        print(f'{item.filename}\t{item.file_size}\t{item.compress_size}', flush=True)
    if args.list_only:
        return
    keep_names = {'config.json', 'preprocessor_config.json', 'pytorch_model.bin', 'model.safetensors'}
    selected = [i for i in infos if Path(i.filename).name in keep_names]
    if not selected:
        raise RuntimeError('压缩包中未找到推理文件')
    args.output.mkdir(parents=True, exist_ok=True)
    work = Path(os.environ['VOLLEY_TMP_ROOT']) / 'volley-runtime'
    work.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='inference-only-', suffix='.partial.zip', dir=work)
    try:
        os.ftruncate(fd, remote.size)
        os.pwrite(fd, remote.tail, remote.size-len(remote.tail))
        ranges = []
        for item in selected:
            header = remote.get_range(item.header_offset, item.header_offset+29)
            import struct
            name_len, extra_len = struct.unpack_from('<HH', header, 26)
            end = item.header_offset+30+name_len+extra_len+item.compress_size
            for start in range(item.header_offset, end, 4*1024*1024):
                ranges.append((start, min(start+4*1024*1024, end)-1))
        def fetch(bounds):
            start, end = bounds
            data = remote.get_range(start, end)
            os.pwrite(fd, data, start)
            return len(data)
        done = 0
        total = sum(b-a+1 for a,b in ranges)
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            for future in as_completed([pool.submit(fetch, pair) for pair in ranges]):
                done += future.result()
                print(f'下载 {done}/{total} 字节', flush=True)
        with zipfile.ZipFile(name) as z:
            for item in selected:
                target = args.output / Path(item.filename).name
                with z.open(item.filename) as source, target.open('wb') as dest:
                    import shutil
                    shutil.copyfileobj(source, dest)
        (args.output/'source.json').write_text(json.dumps(dict(source=SOURCE, zip_size=remote.size,
             selected=[i.filename for i in selected], date='2026-12-01'), ensure_ascii=False, indent=2)+'\n')
    finally:
        os.close(fd)
        # 出错时保留临时片段供排查；仅成功后清理稀疏装配文件。
    Path(name).unlink()


if __name__ == '__main__':
    main()
