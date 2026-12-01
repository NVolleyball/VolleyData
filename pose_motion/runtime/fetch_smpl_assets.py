"""获取已核验渠道的 SMPL 三种模型和 WHAM 官方辅助数据。"""
import argparse
import concurrent.futures
import json
import subprocess
import sys
import tarfile
import time
import os
from pathlib import Path

REVISION = '84ab028353ca7ab4c38a834657d4d7bd3fc81d65'
BASE = f'https://huggingface.co/spaces/brjathu/HMR2.0/resolve/{REVISION}/data/smpl'
GENDER_REVISION = '122b56115d88ee4185c2cb53c3df17511eeb73f9'
GENDER_BASE = f'https://huggingface.co/camenduru/STAF/resolve/{GENDER_REVISION}'
GENDER_ASSETS = [
    ('original/staf/SMPL_MALE.pkl', f'{GENDER_BASE}/SMPL_MALE.pkl', 39056404),
    ('original/staf/SMPL_FEMALE.pkl', f'{GENDER_BASE}/SMPL_FEMALE.pkl', 39056454),
]
ASSETS = [
    (f'smpl/{name}', f'{BASE}/{name}', 109007243)
    # 作者清单中 MALE/FEMALE 与 NEUTRAL 的 LFS oid 相同，不能视为真性别模型。
    for name in ['SMPL_NEUTRAL.pkl']
] + [
    ('original/basicModel_neutral_lbs_10_207_0_v1.0.0.pkl',
     f'{BASE}/basicModel_neutral_lbs_10_207_0_v1.0.0.pkl', 39001280),
    ('wham_auxiliary.tar.gz',
     'https://drive.google.com/uc?id=1pbmzRbWGgae6noDIyQOnohzaVnX_csUZ&export=download&confirm=t', 963523),
] + GENDER_ASSETS


def fetch(root, asset):
    rel, url, expected = asset
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + '.part')
    status = target.with_name(target.name + '.download.json')
    record = {'source': url, 'path': str(target), 'expected_bytes': expected,
              'revision': url.split('/resolve/')[1].split('/')[0] if '/resolve/' in url else None,
              'license': 'SMPL 模型遵循其原始模型许可；托管页面公开不改变许可。'}
    def save(state):
        record.update(status=state, updated_unix=time.time(),
                      bytes_received=target.stat().st_size if target.exists() else
                      partial.stat().st_size if partial.exists() else 0)
        status.write_text(json.dumps(record, ensure_ascii=False, indent=2))
    if target.exists():
        if target.stat().st_size != expected:
            raise RuntimeError(f'已有文件大小与来源元数据不符：{target}')
        save('downloaded_size_checked')
        return
    save('downloading')
    for _ in range(3):
        with target.with_name(target.name + '.download.log').open('a') as log:
            if 'huggingface' in url:
                downloader = Path(__file__).resolve().parents[2] / 'data_prep/runtime/fetch_volley3d.py'
                command = [sys.executable, str(downloader), '--directory', str(target.parent),
                           '--name', target.name, '--url', url, '--expected-bytes', str(expected),
                           '--format', 'raw', '--workers', '8', '--chunk-mib', '4']
            else:
                command = ['curl', '-L', '--fail', '--retry', '2', '--connect-timeout', '30',
                           '--max-time', '240', '-C', '-', url, '-o', str(partial)]
            result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT)
        save('downloading')
        if result.returncode == 0 and target.exists() and target.stat().st_size == expected:
            save('downloaded_size_checked')
            print('已下载', rel, expected, flush=True)
            return
        if result.returncode == 0 and partial.stat().st_size == expected:
            partial.replace(target)
            save('downloaded_size_checked')
            print('已下载', rel, expected, flush=True)
            return
    save('partial_or_failed')
    raise RuntimeError(f'下载未完成，已保留断点：{partial}')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--directory', type=Path)
    ap.add_argument('--only-gender', action='store_true', help='仅补充 STAF 渠道 male/female 原始文件')
    args = ap.parse_args()
    if args.directory is None:
        if not os.environ.get('VOLLEY_DATA_ROOT'):
            ap.error('请先加载 paths.local.sh，或指定 --directory')
        args.directory = Path(os.environ['VOLLEY_DATA_ROOT']) / 'shared_assets/volley3d/body_models'
    args.directory.mkdir(parents=True, exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(lambda asset: fetch(args.directory, asset), GENDER_ASSETS if args.only_gender else ASSETS))
    if args.only_gender:
        print('male/female 原始文件下载完成；需转换并验证后再放入运行目录。', flush=True)
        return
    if (args.directory / 'wham_auxiliary/body_models/J_regressor_h36m.npy').exists():
        print('复用已解压辅助包；模型兼容性需另执行检查。', flush=True)
        return
    with tarfile.open(args.directory / 'wham_auxiliary.tar.gz') as archive:
        for member in archive.getmembers():
            if not (member.isfile() or member.isdir()) or member.name.startswith('/') or '..' in Path(member.name).parts:
                raise ValueError('辅助数据含非常规路径或链接')
        archive.extractall(args.directory / 'wham_auxiliary')
    print('下载与辅助包解压完成；模型兼容性需另执行检查。', flush=True)


if __name__ == '__main__':
    main()
