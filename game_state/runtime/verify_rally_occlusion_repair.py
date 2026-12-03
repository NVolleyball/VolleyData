"""正式只读HTTP/Range、媒体完整性及原参考事件回归诊断；不写正式审批。"""
import argparse
import json
from pathlib import Path
from urllib.request import Request,urlopen

import cv2
import numpy as np
from rally_tracking import read,write


def verify(root,url):
    before=(root/'review/approval.json').read_text();checks=[]
    def request(path,method='GET',headers=None):
        with urlopen(Request(url+'/'+path,method=method,headers=headers or {}),timeout=30) as r:
            data=r.read();info={'resource':path,'method':method,'status':r.status,'bytes':len(data),
                                'content_range':r.headers.get('Content-Range'),'content_type':r.headers.get('Content-Type')}
            checks.append(info);return info,data
    for path in ['review/index.html','review/client.js','review/index.json','review/approval.json','review/diagnostics.json',
                 'review/visual_audit/manifest.json','plan.json','results.json']:
        info,_=request(path);assert info['status']==200
    manifest=read(root/'review/visual_audit/manifest.json')
    assert len(manifest['images'])==5
    for image in manifest['images']:
        info,content=request('review/visual_audit/'+image['file']);assert info['status']==200
        im=cv2.imdecode(np.frombuffer(content,np.uint8),cv2.IMREAD_COLOR);assert im is not None
        assert [im.shape[1],im.shape[0]]==image['dimensions'];checks.append({'image':image['file'],'dimensions':image['dimensions'],'decode':True})
    plan=read(root/'plan.json');video_checks=[];feature_checks=[]
    for c in plan['clips']:
        request(f'review/data/{c["id"]}.json')
        p=f'clips/{c["id"]}/input.mp4';info,_=request(p,'HEAD');assert info['status']==200
        info,chunk=request(p,headers={'Range':'bytes=0-1023'});assert info['status']==206 and len(chunk)==1024
        local=(root/p).read_bytes();assert chunk==local[:1024]
        info,chunk=request(p,headers={'Range':'bytes=-512'});assert info['status']==206 and chunk==local[-512:]
        middle=len(local)//2;info,chunk=request(p,headers={'Range':f'bytes={middle}-{middle+1023}'});assert info['status']==206 and chunk==local[middle:middle+1024]
        cap=cv2.VideoCapture(str(root/p));n=0;width=int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        while True:
            ok,frame=cap.read()
            if not ok:break
            n+=1
        cap.release();assert n==c['frames'];video_checks.append({'clip':c['id'],'decoded_frames':n,'width':width})
        features=np.load(root/'features'/f'{c["id"]}.npz');emb=features['global_reid'];regions=features['regions']
        assert emb.shape[1]==512;assert np.allclose(np.linalg.norm(emb,axis=1),1,atol=1e-5)
        assert np.isfinite(regions).all();assert np.allclose(np.linalg.norm(regions,axis=2),1,atol=1e-5)
        assert len(emb)==len(read(root/'inputs'/f'{c["id"]}.json')['observations'])
        feature_checks.append({'clip':c['id'],'global_shape':list(emb.shape),'regional_shape':list(regions.shape),'all_observations_cached':True,'l2_normalized':True})
    assert (root/'review/approval.json').read_text()==before;assert json.loads(before)['status']=='pending'
    write(root/'http-validation.json',{'checks':checks,'videos':video_checks,'features':feature_checks,'formal_approval_unchanged':True})
    diag=read(root/'review/diagnostics.json');rows=[]
    for r in diag['references']:
        rows.append({'label':r['label'],'reference':r['reference'],
                     'preserved':{m:x['preserved'] for m,x in r['methods'].items()},
                     'status':{m:(x['best_match'] or {}).get('status','not_found') for m,x in r['methods'].items()}})
    write(root/'reference-regression.json',{'method_status':{m:('passed' if all(x['preserved'][m] for x in rows) else 'failed') for m in ['B0','L1','L2A','L2B']},'status':'failed' if any(not x['preserved'][m] for x in rows for m in ['L1','L2A','L2B']) else 'passed',
             'meaning':'这是视觉质量回归风险门槛，和工程单元测试分开报告；不因HTTP通过而更改。','events':rows})
    if plan['protocol']=='vnl_rally_tracking_v2_1':
        previous=Path(plan['previous_experiment']);saved=read(root/'preservation-before.json')
        now={str(p.relative_to(previous)):{'size':p.stat().st_size,'mtime_ns':p.stat().st_mtime_ns} for p in previous.rglob('*') if p.is_file() and not p.is_symlink()}
        assert saved==now,'首轮实验目录发生变化'
        registry=read(Path(__file__).resolve().parents[2]/'review_tools/.runtime/reports.json')
        assert registry['vnl-rally-occlusion-repair']==read(root/'previous-registration.json')
        assert all(x['preserved']['L1'] for x in rows),'三原参考事件在L1尚未全部恢复'
        false_jump=[{'clip':cid,'identity':e['identity'],'takeoff':e['takeoff'],'landing':e['landing'],'reasons':e['rejection_reasons']}
                    for cid,methods in diag['windows'].items() for e in methods['L1']['events']
                    if e.get('landing_return',{}).get('reason')=='landing_asymmetry_rejected' and
                       e.get('landing_return',{}).get('overlap_risk',{}).get('high_risk')]
        assert false_jump,'没有找到被双重物理门控拒绝的重点窗口候选'
        write(root/'v21-contract-validation.json',{'original_experiment_unchanged':True,'original_registration_unchanged':True,
              'l1_reference_events_preserved':len(rows),'false_jump_guards':false_jump,'formal_approval_pending':True})
    print(json.dumps({'http_checks':len(checks),'video_frames':[v['decoded_frames'] for v in video_checks],
                      'reference_regression':read(root/'reference-regression.json')['status']},ensure_ascii=False))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--experiment',type=Path,required=True);p.add_argument('--url',default='http://127.0.0.1:18765/r/vnl-rally-occlusion-repair')
    a=p.parse_args();verify(a.experiment.resolve(),a.url)
