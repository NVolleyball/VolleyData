"""补齐 WHAM 官方下载脚本指定的视频前端权重与示例，复用共享资产。"""
import concurrent.futures
import json
import subprocess
import tarfile
import time
import sys
import os
import hashlib
import argparse
import requests
from html.parser import HTMLParser
from urllib.parse import urlencode, urlparse
from pathlib import Path

ASSETS = {
    'hmr2a.ckpt': '1J6l8teyZrL0zFzHhzkC7efRhU0ZJ5G9Y',
    'dpvo.pth': '1kXTV4EYb-BI3H7J-bkR3Bc4gT9zfnHGT',
    'yolov8x.pt': '1zJ0KP23tXD42D47cw1Gs7zE2BA_V_ERo',
    'vitpose-h-multi-coco.pth': '1xyF7F3I7lWtdq82xmEPVQ5zl4HaasBso',
    'examples.tar.gz': '1KjfODCcOUm_xIMLLR54IcjJtf816Dkc7',
}

class DownloadForm(HTMLParser):
    def __init__(self):
        super().__init__()
        self.action = None
        self.params = {}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'form' and a.get('id') == 'download-form':
            self.action = a['action']
        if tag == 'input' and a.get('type') == 'hidden':
            self.params[a['name']] = a['value']

MIRROR = 'https://huggingface.co/lithiumice/wham_data/resolve/29fe646d48fd966b2b6bf3f764f1f99ef7e3bee0/checkpoints/'

def fetch_mirror(name, target, record):
    response = requests.get(MIRROR + name, allow_redirects=False, timeout=60)
    response.raise_for_status()
    address = response.headers['Location']
    expected_hash = response.headers['X-Linked-Etag'].strip('"')
    size = int(response.headers['X-Linked-Size'])
    journal = ROOT / (Path(name).stem + '.ranges.json')
    partial = target.with_name(name + '.part')
    if journal.exists():
        state = json.loads(journal.read_text())
        assert state['total_bytes'] == size
        # 切源时核对官方已有的三个有效区间，且最终完整校验镜像 LFS 标识。
        ranges = [(0,state['prefix_bytes'])] + [(a,c) for a,b,c in state['ranges'] if c >= 4096]
        ranges = [(a,n) for a,n in ranges if n >= 4096]
        selected = ranges[::max(1,len(ranges)//3)][:3]
        session = requests.Session(); session.trust_env = False
        with partial.open('rb') as f:
            for start,_ in selected:
                r = session.get(address,headers={'Range':f'bytes={start}-{start+4095}'},timeout=30)
                r.raise_for_status()
                f.seek(start)
                assert r.status_code == 206 and r.content == f.read(4096), '镜像与官方有效区间不一致'
        backup = ROOT / (journal.name + '.google-original')
        if not backup.exists():
            backup.write_text(journal.read_text())
        state['url'] = address
        journal.write_text(json.dumps(state,indent=2))
    env = os.environ.copy()
    env['NO_PROXY'] = ','.join(filter(None,[env.get('NO_PROXY'),urlparse(address).hostname]))
    downloader = Path(__file__).resolve().parents[2] / 'data_prep/runtime/fetch_volley3d.py'
    with (ROOT / (name + '.mirror.log')).open('a') as log:
        subprocess.run([sys.executable,str(downloader),'--directory',str(ROOT),'--name',name,
                        '--url',address,'--expected-bytes',str(size),'--format','raw',
                        '--workers','24','--chunk-mib','4'],env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
    digest=hashlib.sha256()
    with target.open('rb') as f:
        for chunk in iter(lambda:f.read(8*1024*1024),b''):
            digest.update(chunk)
    assert digest.hexdigest() == expected_hash, '跨来源续传的完整内容与镜像 LFS 标识不符'
    record.update(mirror=MIRROR+name,verification='官方有效区间对应 + 切源后完整 LFS 内容一致',lfs_oid=expected_hash)

def fetch(item, mirror=False):
    name, file_id = item
    target = ROOT / name
    url = f'https://drive.google.com/uc?id={file_id}&export=download&confirm=t'
    record = {'source': url, 'path': str(target), 'source_script': 'yohanshin/WHAM@2b54f7797391c94876848b905ed875b154c4a295/fetch_demo_data.sh'}
    if target.exists() and (ROOT / (name + '.source.json')).exists():
        print('复用',name,flush=True)
        return
    if not target.exists() and mirror and name in ['hmr2a.ckpt','vitpose-h-multi-coco.pth','yolov8x.pt']:
        fetch_mirror(name,target,record)
    if not target.exists():
        partial = target.with_name(name + '.part')
        download_url = url
        if partial.exists():
            with partial.open('rb') as f:
                is_html = f.read(256).lstrip().lower().startswith((b'<!doctype html', b'<html'))
            if is_html:
                partial.rename(ROOT / (name + f'.drive-warning-{int(time.time())}.html'))
        with requests.get(url, stream=True, timeout=60) as response:
            response.raise_for_status()
            if 'text/html' in response.headers.get('Content-Type', ''):
                form = DownloadForm()
                form.feed(response.text)
                if form.action != 'https://drive.usercontent.google.com/download':
                    raise RuntimeError(f'{name} 没有官方大文件下载表单')
                download_url = form.action + '?' + urlencode(form.params)
        # 确认真实长度及 Range 支持，复用项目已有断点下载器。
        journal = ROOT / (Path(name).stem + '.ranges.json')
        if journal.exists():
            state = json.loads(journal.read_text())
            download_url, size = state['url'], state['total_bytes']
        else:
            with requests.get(download_url, headers={'Range': 'bytes=0-0'}, stream=True, timeout=60) as response:
                response.raise_for_status()
                assert response.status_code == 206, f'{name} 不支持分段下载'
                size = int(response.headers['Content-Range'].split('/')[-1])
        downloader = Path(__file__).resolve().parents[2] / 'data_prep/runtime/fetch_volley3d.py'
        with (ROOT / (name + '.log')).open('a') as log:
            subprocess.run([sys.executable, str(downloader), '--directory', str(ROOT), '--name', name,
                            '--url', download_url, '--expected-bytes', str(size), '--format', 'raw',
                            '--workers', '12', '--chunk-mib', '4'], stdout=log, stderr=subprocess.STDOUT, check=True)
        # 拒绝 Google Drive HTML 配额/确认页。
        with target.open('rb') as f:
            prefix = f.read(256).lstrip().lower()
        if prefix.startswith((b'<!doctype html', b'<html')):
            raise RuntimeError(f'{name} 收到 HTML，保留现场')
    record.update(bytes=target.stat().st_size, downloaded_unix=time.time(), status='downloaded_pending_model_load')
    (ROOT / (name + '.source.json')).write_text(json.dumps(record, ensure_ascii=False, indent=2))
    print(name, target.stat().st_size, flush=True)

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mirror',action='store_true',help='核验后用固定 HF 镜像直连续传大权重')
    parser.add_argument('--only',choices=list(ASSETS),help='只准备单个资产')
    args = parser.parse_args()
    if not os.environ.get('VOLLEY_DATA_ROOT'):
        parser.error('请先加载 paths.local.sh')
    ROOT = Path(os.environ['VOLLEY_DATA_ROOT']) / 'shared_assets/volley3d/wham_video'
    ROOT.mkdir(parents=True, exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(lambda item:fetch(item,args.mirror), [(args.only,ASSETS[args.only])] if args.only else ASSETS.items()))
    if args.only:
        sys.exit(0)
    with tarfile.open(ROOT / 'examples.tar.gz') as archive:
        for member in archive.getmembers():
            if not (member.isfile() or member.isdir()) or member.name.startswith('/') or '..' in Path(member.name).parts:
                raise ValueError(f'不支持的压缩包条目：{member.name}')
        archive.extractall(ROOT)
