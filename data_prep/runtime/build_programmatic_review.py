"""组装四场 SSH 审阅视图，保存比分牌证据和可定位的全画面。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import shutil
import subprocess

from vis_sampling import load, save


def build(root,assets):
    review=root/'review'
    evidence=review/'evidence'
    videos=root/'videos'
    for d in [evidence,videos]:
        d.mkdir(exist_ok=True,parents=True)
    source=Path(__file__).parent
    shutil.copyfile(source/'programmatic_review.html',review/'index.html')
    shutil.copyfile(source.parents[1]/'review_tools/client.js',review/'review-client.js')
    if not (review/'approval.json').exists():
        save(review/'approval.json',dict(status='pending',human_approved=False,notes=''))
    result=load(root/'results.json')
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
        for q in queue:
            if not q.get('evidence') and q['rally'] in lookup:
                r=lookup[q['rally']]
                b=(r['video_pts'] or {}).get('bracket')
                if b:
                    q['evidence']=[dict(pts=b[k],frame=f) for k,f in zip(['lo','hi'],b['images'])]
            unique={}
            for e in q.get('evidence',[]):
                unique[e['frame']]=e
                if e['frame'] not in seen:
                    path=evidence/f"{mid}_{e['pts']:.3f}.jpg"
                    jobs.append((link,e['pts'],path))
                    seen[e['frame']]=str(path.relative_to(review))
                e['scene']=seen[e['frame']]
                e['crop']='../'+bvid+'/'+e['frame']
            q['evidence']=list(unique.values())
        matches.append(dict(id=mid,**info,points=points,queue_items=queue))
    def screenshot(job):
        video,t,path=job
        if not path.exists():
            subprocess.run(['ffmpeg','-nostdin','-loglevel','error','-ss',str(t),'-threads','2','-i',str(video),
                            '-vf','scale=768:-2','-frames:v','1','-threads','1','-y',str(path)],check=True)
        if path.stat().st_size==0:
            raise ValueError(path)
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(screenshot,jobs))
    save(review/'data.json',dict(matches=matches))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--experiment',type=Path,required=True)
    p.add_argument('--videos',type=Path,required=True)
    a=p.parse_args()
    build(a.experiment,a.videos)
