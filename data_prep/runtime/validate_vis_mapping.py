#!/usr/bin/env python3
"""核验映射完整性、真实 HTTP 媒体及隔离审批；不会写正式审批。"""
import argparse
import json
import os
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

from complete_vis_mapping import read, write


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment', type=Path, required=True)
    parser.add_argument('--temporary-root', type=Path, required=True)
    parser.add_argument('--playwright', required=True)
    parser.add_argument('--chrome', required=True)
    parser.add_argument('--test-port', type=int, default=18769)
    args = parser.parse_args()
    p = args.experiment.resolve()
    run = args.temporary_root.resolve()
    temporary_root = Path(os.environ['VOLLEY_TMP_ROOT']).resolve()
    assert temporary_root in run.parents and run != p
    run.mkdir(parents=True, exist_ok=True)
    formal_approval = (p/'review/approval.json').read_bytes()
    original_protocol = (p/'protocol.json').read_bytes()
    original_results = (p/'mapping/results.json').read_bytes()
    data = read(p/'review/data.json')
    counts = []
    for match in data['matches']:
        mid = match['id']
        raw = read(p/'derived'/mid/'rallies.json')
        aligned = read(p/'mapping'/(mid+'_aligned_rallies.json'))
        assert len(raw) == len(aligned)
        for r, a in zip(raw, aligned):
            assert (r['rally'], r['score_before'], r['score_after'], r['raw']) == (a['rally'], a['score_before'], a['score_after'], a['raw'])
            acts = a['official_action_timeline']['actions']
            assert len(acts) == len(r['actions'])
            for source, target in zip(r['actions'], acts):
                assert all(target[k] == v for k, v in source.items())
                assert 0 <= target['mapped_video_seconds'] <= match['duration']
            for anchor in ([a['video_pts']['serve']] if a['video_pts']['serve'] else []) + a['video_pts']['score_changes']:
                assert anchor['lo'] <= anchor['hi']
                assert all((p/f).exists() for f in anchor['images'])
        counts.append(dict(match=mid, rallies=len(aligned), actions=sum(len(r['actions']) for r in raw)))
    assert CounterSplit(data['anchors']) == {'train':14, 'test':7}
    assert len(data['anomalies']['rejected_frames']) == 102
    assert len(data['gaps']) == 8
    assert any('lineup_warning' in r['anomalies'] for r in data['matches'][1]['rallies'] if r['rally']==35)
    # 代理绕开，验证真实服务，不只验证文件存在。
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def request(url, headers=None, body=None):
        req = urllib.request.Request(url, data=body, headers=headers or {})
        with opener.open(req, timeout=30) as response:
            return response.status, dict(response.headers), response.read()
    base = 'http://127.0.0.1:18765'
    status, _, body = request(base+'/health')
    reports = json.loads(body)['reports']
    assert 'broadcast-status' in reports and 'vis-mapping-alignment' in reports
    prefix = base+'/r/vis-mapping-alignment/'
    assert request(prefix+'review/index.html')[0] == 200
    media = []
    for mid in ['16121','18949']:
        image = next(a['images'][0] for a in data['anchors'] if a['match']==mid)
        assert request(prefix+image)[0] == 200
        for byte_range in ['bytes=0-1023','bytes=1000000-1001023','bytes=-1024']:
            status, headers, body = request(prefix+'videos/'+mid+'.mp4', {'Range':byte_range})
            assert status == 206 and len(body)==1024 and 'Content-Range' in headers
            media.append(dict(match=mid, requested=byte_range, content_range=headers['Content-Range']))
    fixture=run/'fixture';(fixture/'review').mkdir(parents=True,exist_ok=True)
    for name in ['index.html','alignment-review.js','alignment-review.css','review-client.js','data.json','approval.json']:
        shutil.copyfile(p/'review'/name,fixture/'review'/name)
    for local, source in [('review/evidence',p/'review/evidence'),('scoreboards',p/'scoreboards'),('mapping',p/'mapping')]:
        link=fixture/local
        if not link.exists():link.symlink_to(os.path.relpath(source,link.parent))
    (fixture/'videos').mkdir(exist_ok=True)
    for mid in ['16121','18949']:
        link=fixture/'videos'/(mid+'.mp4')
        if not link.exists():link.symlink_to(os.path.relpath((p/'videos'/(mid+'.mp4')).resolve(),link.parent))
    root=Path(__file__).resolve().parents[2]
    server=root/'review_tools/serve.py';registry=run/'reports.json'
    subprocess.run(['python3',str(server),'--registry',str(registry),'register','vis-mapping-test','--root',str(fixture),'--title','隔离对齐审阅测试','--approval','review/approval.json'],check=True)
    test_base='http://127.0.0.1:'+str(args.test_port)
    with (run/'server.log').open('a') as log:
        proc=subprocess.Popen(['python3','-u',str(server),'--registry',str(registry),'serve','--port',str(args.test_port)],stdout=log,stderr=log)
        write(run/'server-process.json',dict(pid=proc.pid,port=args.test_port))
        try:
            for _ in range(50):
                assert proc.poll() is None, '隔离服务启动失败，查看日志/端口冲突'
                try:
                    request(test_base+'/health');break
                except OSError:time.sleep(.1)
            subprocess.run(['node',str(Path(__file__).with_name('test_alignment_review.cjs')),args.playwright,args.chrome,
                            test_base+'/r/vis-mapping-test/review/index.html',str(run)],check=True,
                           env=dict(os.environ,TMPDIR=str(run)))
        finally:
            proc.terminate();proc.wait(timeout=10)
    assert (p/'review/approval.json').read_bytes()==formal_approval
    assert (p/'protocol.json').read_bytes()==original_protocol
    assert (p/'mapping/results.json').read_bytes()==original_results
    for name in ['browser-results.json','browser-check.png','mobile-check.png']:
        shutil.copyfile(run/name,p/'review'/name)
    write(p/'validation.json',dict(counts=counts,http_page=True,http_images=True,http_video_ranges=media,
        formal_approval_unchanged=True,baseline_unchanged=True,browser=read(run/'browser-results.json'),
        isolation_directory=str(run),server_verified=True,user_local_browser_accepted=False,quality_approved=False))
    print('映射完整性、正式 HTTP 媒体与隔离审批浏览器测试通过；用户本机与质量仍待验收。')


def CounterSplit(rows):
    return {s:sum(r['split']==s for r in rows) for s in ['train','test']}


if __name__ == '__main__':
    main()
