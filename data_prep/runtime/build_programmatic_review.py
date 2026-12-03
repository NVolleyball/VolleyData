"""组装四场 SSH 审阅视图，保存比分牌证据和可定位的全画面。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import shutil
import subprocess

from vis_sampling import load, save


def camera_examples(rows, protected, anchors, scene):
    selected={}
    def add(row, why):
        selected.setdefault(row['rally'],(row,[]))[1].append(why)
    for mode in ('cut_to_main_cam','already_main_cam','uncertain_camera'):
        row=next((r for r in rows if r['recommended_clip']['mode']==mode),None)
        if row:
            add(row,'模式样例')
    add(next(r for r in rows if r['rally']==protected),'比分异常')
    valid=[a for a in anchors if a['new_lead'] is not None]
    for metric,caption in [(min,'锚点提前量最小'),(max,'锚点提前量最大')]:
        if valid:
            no=metric(valid,key=lambda a:a['new_lead'])['rally']
            add(next(r for r in rows if r['rally']==no),caption)
    cases=[]
    for row,reasons in selected.values():
        clip=row['recommended_clip']
        signal=next(s for s in row['refinements'] if s['signal']=='main_camera')
        entry=clip['main_cam_entry']
        samples=[p[0] for p in signal['samples']]
        if entry is not None:
            times=[('切入前一采样帧',max(t for t in samples if t<entry)),('切入主镜头',entry)]
        else:
            times=[('搜索窗首帧',next(iter(samples),None)),('回退起点',clip['fallback_start'])]
        times.append(('旧发球预测',clip['serve_pred']))
        cases.append(dict(rally=row['rally'],mode=clip['mode'],reason=' · '.join(reasons),frames=[
            dict(label=label,pts=t,scene=scene(t)) for label,t in times if t is not None]))
    return cases


def build(root,assets):
    review=root/'review'
    evidence=review/'evidence'
    videos=root/'videos'
    for d in [evidence,videos]:
        d.mkdir(exist_ok=True,parents=True)
    source=Path(__file__).parent
    shutil.copyfile(source/'programmatic_review.html',review/'index.html')
    shutil.copyfile(source.parents[1]/'review_tools/client.js',review/'review-client.js')
    shutil.copyfile(source/'rally_start_review.js',review/'rally_start_review.js')
    if not (review/'approval.json').exists():
        save(review/'approval.json',dict(status='pending',human_approved=False,notes=''))
    result=load(root/'results.json')
    refined=(root/'start_evaluation.json').exists()
    if refined:
        scores=load(root/'start_evaluation.json')
        whistles=load(root/'whistle_diagnostics.json')
    matches=[]
    jobs=[]
    for mid,info in result['matches'].items():
        bvid=info['bvid']
        base=root/bvid
        video=assets/(bvid+'_p1')/'match.mp4'
        link=videos/(mid+'.mp4')
        if not link.is_symlink():
            link.symlink_to(os.path.relpath(video.resolve(),videos.resolve()))
        rows=load(base/'aligned_rallies.json')
        queue=load(base/'review_queue.json')
        points=[]
        lookup={r['rally']:r for r in rows}
        for r in rows:
            bracket=(r['video_pts'] or {}).get('bracket')
            if bracket:
                t=(bracket['lo']+bracket['hi'])/2
                points.append(dict(rally=r['rally'],set=r['set'],pts=t,usable=r['usable'],
                                   rally_offset=t-r['rally_end'] if r['rally_end'] is not None else None,
                                   action_offset=t-r['last_action'] if r['last_action'] is not None else None,
                                   rally_error=t-r['official_rally_timeline']['rally_end'] if r['official_rally_timeline']['rally_end'] is not None else None,
                                   action_error=t-r['official_action_timeline']['actions'][-1]['mapped_video_seconds'] if r['last_action'] is not None else None))
        seen={}
        extra={}
        transient=[]
        def scene(t):
            path=evidence/f"{mid}_{t:.3f}.jpg"
            jobs.append((link,t,path))
            return str(path.relative_to(review))
        if refined:
            score=scores['matches'][mid]
            transient=load(base/'anomalies.json')['transient_segments']
            diagnostic={k:{field:value for field,value in v.items() if field!='rows'}
                        for k,v in whistles['matches'][mid].items() if k in ('stft','archived')}
            extra=dict(start_metrics=score,transient=transient,whistles=diagnostic,
                pred_late=scores['pred_late_seconds_by_match'].get(mid),
                template='../'+bvid+'/camera/template.png',model=load(base/'camera/model.json'),
                examples=camera_examples(rows,score['protected']['rally'],
                    [a for a in scores['anchors'] if a['match']==mid],scene))
        for q in queue+transient:
            if not q.get('evidence') and q['rally'] in lookup:
                r=lookup[q['rally']]
                b=(r['video_pts'] or {}).get('bracket')
                if b:
                    q['evidence']=[dict(pts=b[k],frame=f) for k,f in zip(['lo','hi'],b['images'])]
            unique={}
            for e in q.get('evidence',[]):
                unique[e['frame']]=e
                if e['frame'] not in seen:
                    seen[e['frame']]=scene(e['pts'])
                e['scene']=seen[e['frame']]
                e['crop']='../'+bvid+'/'+e['frame']
            q['evidence']=list(unique.values())
        matches.append(dict(id=mid,**info,points=points,queue_items=queue,**extra))
    def screenshot(job):
        video,t,path=job
        if not path.exists():
            subprocess.run(['ffmpeg','-nostdin','-loglevel','error','-ss',str(max(0,t-.001)),'-threads','2','-i',str(video),
                            '-vf','scale=768:-2','-frames:v','1','-threads','1','-y',str(path)],check=True)
        if path.stat().st_size==0:
            raise ValueError(path)
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(screenshot,{j[2]:j for j in jobs}.values()))
    save(review/'data.json',dict(matches=matches))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--experiment',type=Path,required=True)
    p.add_argument('--videos',type=Path,required=True)
    a=p.parse_args()
    build(a.experiment,a.videos)
