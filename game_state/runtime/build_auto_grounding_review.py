"""推理结束后才读取人工参考，生成评价与远程审阅；不回写推理轨迹。"""
import argparse
import json
import shutil
from pathlib import Path
import cv2
import numpy as np
from landing_ablation import read,write


def build(root,baseline):
    result=read(root/'inference.json');old=read(baseline/'results.json') if baseline else {'events':[]}
    review=root/'review';review.mkdir(exist_ok=True)
    evidence=root/'evidence';evidence.mkdir(exist_ok=True)
    summary=[]
    for clip in result['clips']:
        cid=clip['id'];data=read(root/'clips'/cid/'projection.json')
        cap=cv2.VideoCapture(str(root/'clips'/cid/'input.mp4'))
        for track in clip['tracks']:
            track['key']=f"{cid}-{track['id']}"
            ref=next((e for e in old['events'] if e['clip']==cid and e['track_id']==track['id']),None)
            track['label']=ref['label'] if ref else f"{'女排' if cid=='16121_r001' else '男排'} ID{track['id']}（额外扫描）"
            if ref:
                lo=track['valid_frames'][0];a,b=ref['reviewed']['takeoff'],ref['reviewed']['landing']
                overlaps=[e for e in track['events'] if e['takeoff']<b and e['landing']>a]
                track['reference']={'takeoff':a,'landing':b,'observations':ref['observations'],
                                    'view_window':ref['view_window'],'D':ref['methods']['D'],'F':ref['methods']['F']}
                methods={'D':ref['methods']['D'],'F':ref['methods']['F'],'H':track['corrected']}
                scores={}
                for key,points in methods.items():
                    xy=np.array([p if p else [np.nan,np.nan] for p in points]);errors=[]
                    for p in ref['observations']:
                        if p['role']=='holdout' and np.isfinite(xy[p['frame']-lo]).all():
                            errors.append(float(np.linalg.norm(xy[p['frame']-lo]-p['world'])))
                    start,end=ref['scores']['D']['common_landing_window']['frames']
                    v=np.linalg.norm(np.diff(xy[start-lo:end-lo+1],n=2,axis=0)*track['fps'],axis=1)
                    scores[key]={'reference_foot_mean_m':float(np.mean(errors)) if errors else None,
                                 'reference_count':len(errors),'common_window':[start,end],
                                 'max_velocity_change_m_s':float(np.max(v)) if np.isfinite(v).all() else None}
                track['evaluation']={'scores':scores,'matched_events':[
                    {'takeoff':e['takeoff'],'landing':e['landing'],'takeoff_difference':e['takeoff']-a,'landing_difference':e['landing']-b}
                    for e in overlaps]}
                summary.append({'clip':cid,'track_id':track['id'],'label':track['label'],**track['evaluation']})
            for index,e in enumerate(track['events']):
                a,b=e['takeoff'],e['landing'];frames=[a-2,a,(a+b)//2,b-2,b,b+2];tiles=[];manifest=[]
                for f in frames:
                    f=int(np.clip(f,*track['valid_frames']));cap.set(cv2.CAP_PROP_POS_FRAMES,f);ok,im=cap.read()
                    if not ok:raise ValueError(f'读帧失败{cid}/{f}')
                    player=next((p for p in data['frames'][f]['players'] if p['id']==track['id']),None)
                    if player:
                        x,y,w,h=np.array(player['bbox'])*2
                        x0=int(np.clip(x+w/2-130,0,im.shape[1]-260));y0=int(np.clip(y+h-180,0,im.shape[0]-240))
                    else:x0,y0=0,0
                    crop=im[y0:y0+240,x0:x0+260].copy();local=f-track['valid_frames'][0]
                    for feet,color in [(track['foot_image'][local],(140,140,140)),([track['support_image'][local]],(120,240,100))]:
                        if feet:
                            for p in feet:
                                if p:cv2.drawMarker(crop,tuple((np.array(p)-[x0,y0]).astype(int)),color,cv2.MARKER_CROSS,12,2)
                    crop=cv2.copyMakeBorder(crop,26,0,0,0,cv2.BORDER_CONSTANT)
                    cv2.putText(crop,f'ID{track["id"]} f{f}',(6,19),cv2.FONT_HERSHEY_SIMPLEX,.5,(255,255,255),1)
                    tiles.append(crop);manifest.append({'frame':f,'crop_origin':[x0,y0]})
                name=f'{track["key"]}-{index}.jpg';cv2.imwrite(str(evidence/name),cv2.vconcat([cv2.hconcat(tiles[:3]),cv2.hconcat(tiles[3:])]))
                e['evidence']=name;e['evidence_frames']=manifest
        cap.release()
    result['evaluation_scope']=(f'{len(summary)}个已有参考事件；人工边界和脚点仅在报告阶段读取，未进入推理。'
                                '全窗候选没有完整真值，不计算precision/recall。')
    write(root/'report.json',result)
    write(root/'evaluation.json',{'protocol':result['protocol'],'reference_events':summary,'quality_approved':False})
    shutil.copyfile(Path(__file__).with_name('auto_grounding_review.html'),review/'index.html')
    shutil.copyfile(Path(__file__).resolve().parents[2]/'review_tools/client.js',review/'client.js')
    if not (review/'approval.json').exists():
        write(review/'approval.json',{'status':'pending','quality_approved':False,'tracks':{},'next_step':'pending','notes':''})
    print(json.dumps(summary,ensure_ascii=False),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--experiment',type=Path,required=True);p.add_argument('--baseline',type=Path)
    a=p.parse_args();build(a.experiment.resolve(),a.baseline.resolve() if a.baseline else None)
