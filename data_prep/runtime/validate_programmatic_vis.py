"""检查独立 VIS 表、像素证据、正式 HTTP/Range 和隔离浏览器往返。"""
import argparse
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.request

from vis_sampling import load, save


def validate(p,playwright,chrome,base,report_id='programmatic-vis-alignment'):
    reports=load(p/'results.json')['matches']
    frozen=(p/'review/approval.json').read_bytes()
    checks=[]
    media=[]
    images=set()
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def request(url,headers=None):
        with opener.open(urllib.request.Request(url,headers=headers or {}),timeout=15) as r:
            return r.status,r.headers,r.read()
    prefix=base+'/r/'+report_id+'/'
    assert request(prefix+'review/index.html')[0]==200
    view=load(p/'review/data.json')['matches']
    for m in view:
        mid=m['id']
        r=reports[mid]
        path=p/r['bvid']
        assets=Path(os.environ['VOLLEY_DATA_ROOT'])/'shared_assets/official_vis'
        official,=assets.glob('*/derived/'+mid+'/rallies.json')
        source=load(official)
        aligned=load(path/'aligned_rallies.json')
        observations=load(path/'observations.json')
        states=load(path/'states.json')
        frames={o['frame']:o for o in observations}
        assert all(a['pts']<b['pts'] for a,b in zip(observations,observations[1:]))
        visits=[o for o in observations if o.get('state') is not None]
        assert all(a['state']<=b['state'] for a,b in zip(visits,visits[1:]))
        assert all(o['points']==states[o['state']]['points'] and o['sets'] in states[o['state']]['legal_sets'] for o in visits)
        observed={states[o['state']]['rally'] for o in visits}
        observed.discard(None)
        assert len(source)==len(aligned)==r['total']
        assert len(observed)==r['observed']
        all_actions=load(path/'action_windows.json')['actions']
        assert all_actions==[a for row in aligned for a in row['official_action_timeline']['actions']]
        for src,row in zip(source,aligned):
            assert all(src[k]==row[k] for k in src if k!='actions')
            for a,x in zip(src['actions'],row['official_action_timeline']['actions']):
                assert all(x[k]==v for k,v in a.items())
                if x['window']:
                    assert x['window'][0]<=x['mapped_video_seconds']<=x['window'][1]
            assert len(src['actions'])==len(row['official_action_timeline']['actions'])
            b=(row['video_pts'] or {}).get('bracket')
            if b:
                left,right=[frames[f] for f in b['images']]
                assert [left['points'],right['points']]==[row['score_before'],row['score_after']]
                assert [left['pts'],right['pts']]==[b['lo'],b['hi']]
                assert all((path/f).is_file() for f in b['images'])
        assert load(path/'anomalies.json')['lineup_warnings']==load(official.parent/'summary.json')['lineup_warnings']
        for c in r['clocks'].values():
            assert all(i%5 for i in c['train_rallies']) and all(not i%5 for i in c['test_rallies'])
        if 'template' in m:
            images.add(m['template'])
            for item in m['examples']:
                images.update(f['scene'] for f in item['frames'])
        for q in m['queue_items']+m.get('transient',[]):
            for e in q['evidence']:
                images.update([e['scene'],e['crop']])
        video=p/'videos'/(mid+'.mp4')
        size=video.stat().st_size
        assert video.is_symlink() and not os.path.isabs(os.readlink(video))
        for i in [0,size//2,size-1024]:
            status,headers,data=request(prefix+'videos/'+video.name,{'Range':f'bytes={i}-{i+1023}'})
            cr=f'bytes {i}-{i+1023}/{size}'
            assert status==206 and headers['Content-Range']==cr
            with video.open('rb') as f:
                f.seek(i)
                assert data==f.read(1024)
            media.append(dict(match=mid,range=cr,status=status))
        checks.append(dict(match=mid,rallies=len(aligned),actions=len(all_actions),observed=len(observed)))
    if report_id=='rally-start-refinement':
        assert load(p/'review/approval.json')==dict(status='pending',human_approved=False,notes='')
        assert all(m.get('examples') and 'stft' in m['whistles'] for m in view)
        assert load(p/'start_evaluation.json')['protocol']==load(p/'protocol.json')['protocol']
    images.update(str(f.relative_to(p/'review')) for f in (p/'review').rglob('*')
                  if f.suffix.lower() in {'.png','.jpg','.webp','.jpeg'})
    for f in images:
        status,headers,body=request(urllib.parse.urljoin(prefix+'review/',f))
        assert status==200 and headers.get_content_type().startswith('image/') and body
    for name in ['data.json','review-client.js']+(['rally_start_review.js'] if report_id=='rally-start-refinement' else []):
        assert request(prefix+'review/'+name)[0]==200
    run=Path(tempfile.mkdtemp(prefix='programmatic_vis_browser_',dir=os.environ['VOLLEY_TMP_ROOT']))
    fixture=run/'fixture'
    review=fixture/'review'
    review.mkdir(parents=True)
    for f in (p/'review').iterdir():
        if f.is_file():
            shutil.copyfile(f,review/f.name)
        else:
            (review/f.name).symlink_to(f.resolve())
    for name in ['videos']+[r['bvid'] for r in reports.values()]:
        (fixture/name).symlink_to((p/name).resolve())
    server=Path(__file__).resolve().parents[2]/'review_tools/serve.py'
    command=['python3',str(server),'--registry',str(run/'registry.json')]
    subprocess.run(command+['register','programmatic-test','--root',str(fixture),'--title','隔离测试',
                            '--approval','review/approval.json'],check=True)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    test=f'http://127.0.0.1:{port}'
    with (run/'server.log').open('w') as log:
        proc=subprocess.Popen(command+['serve','--port',str(port)],stdout=log,stderr=log)
        try:
            for _ in range(80):
                if proc.poll() is not None:
                    raise RuntimeError('隔离服务启动失败')
                try:
                    request(test+'/health')
                    break
                except OSError:
                    time.sleep(.1)
            subprocess.run(['node',str(Path(__file__).with_name('test_programmatic_review.cjs')),
                            playwright,chrome,test+'/r/programmatic-test/review/index.html',str(run)],check=True,
                           env=dict(os.environ,TMPDIR=str(run)))
        finally:
            proc.terminate()
            proc.wait(timeout=10)
    assert load(review/'approval.json')['notes']=='隔离浏览器往返验证'
    assert frozen==(p/'review/approval.json').read_bytes()
    unit=subprocess.run([os.sys.executable,str(Path(__file__).with_name('test_programmatic_vis_align.py'))],
                        capture_output=True,text=True,check=True)
    browser=load(run/'browser.json')
    refinement={}
    if report_id=='rally-start-refinement':
        assert sorted(browser['new_old_seek_and_play'])==sorted(reports) and browser['real_revision_conflict']
        evaluation=load(p/'start_evaluation.json')
        assert all(m['preserved_queue'] and m['original_timelines_equal'] for m in evaluation['matches'].values())
        refinement=dict(protocol=evaluation['protocol'],evaluation='start_evaluation.json',
                        whistles='whistle_diagnostics.json',score_evaluation='results.json',
                        all_baseline_queue_items_accounted_for=True,original_timelines_equal=True)
        for name in ['cli_check','registry_check']:
            if (p/(name+'.json')).exists():
                refinement[name]=load(p/(name+'.json'))
    save(p/'validation.json',dict(data_checks=checks,http_page=200,evidence_images_http_200=len(images),
         report_id=report_id,ranges=media,browser=browser,isolated_work=str(run),formal_approval_unchanged=True,
         approval=load(p/'review/approval.json'),**refinement,unit_tests=unit.stderr.strip(),user_local_accepted=False))


if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('--experiment',type=Path,required=True)
    a.add_argument('--playwright',required=True)
    a.add_argument('--chrome',required=True)
    a.add_argument('--base',default='http://127.0.0.1:18765')
    a.add_argument('--report-id',default='programmatic-vis-alignment')
    args=a.parse_args()
    validate(args.experiment.resolve(),args.playwright,args.chrome,args.base,args.report_id)
