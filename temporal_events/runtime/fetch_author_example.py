"""获取作者 notebook 的公开短视频；保留中间分块，完整后登记共享资产。"""
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import requests


def main():
    url = 'https://drive.usercontent.google.com/download?id=1kmPY_a2OZ9m484Ypx-DDuK_pE0QLxxaR&export=download&confirm=t'
    root = Path(os.environ['VOLLEY_DATA_ROOT']) / 'shared_assets/temporal_events/volleyball_analytics/author_examples'
    root.mkdir(parents=True, exist_ok=True)
    target = root/'tokyo2020-poland-vs-iran.mp4'
    size = 20076360
    if target.exists() and target.stat().st_size == size:
        print(f'复用 {target}')
        return
    work = Path(os.environ['VOLLEY_TMP_ROOT']) / 'volley-author-example'
    work.mkdir(parents=True, exist_ok=True)
    bounds = [(s, min(size-1,s+1024*1024-1)) for s in range(0,size,1024*1024)]
    def fetch(pair):
        start, end = pair
        part = work/f'{start}-{end}.part'
        if not part.exists() or part.stat().st_size != end-start+1:
            r=requests.get(url, headers={'Range':f'bytes={start}-{end}'}, timeout=(30,60))
            r.raise_for_status()
            assert r.status_code==206 and r.headers['Content-Range']==f'bytes {start}-{end}/{size}', r.headers
            assert len(r.content)==end-start+1
            part.write_bytes(r.content)
        return part
    with ThreadPoolExecutor(max_workers=6) as pool:
        for f in as_completed([pool.submit(fetch,b) for b in bounds]):
            print(f'完成分块 {f.result().name}',flush=True)
    with target.open('wb') as dest:
        for start,end in bounds:
            dest.write((work/f'{start}-{end}.part').read_bytes())
    (root/'source.json').write_text(json.dumps(dict(source='https://drive.google.com/uc?id=1kmPY_a2OZ9m484Ypx-DDuK_pE0QLxxaR',
        reference='volleyball_analytics/notebooks/setup.ipynb',bytes=size,date='2026-12-01'),indent=2)+'\n')
    print(f'下载完成 {target}',flush=True)


if __name__ == '__main__':
    main()
