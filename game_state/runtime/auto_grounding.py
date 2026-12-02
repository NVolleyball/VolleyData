"""给定MOT身份、人体缓存与逐帧标定，自动起落、接地取点及2D轨迹。

推理只读plan/contacts/WHAM/projection，不读人工事件或参考脚点。
相机稳定后的脚/髋共同抛物线隆起与WHAM接触分数作为自动候选证据。
这是本项目无训练的开发基线，不是PoseConvSpot复现。
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import joblib
import numpy as np
from scipy.ndimage import median_filter

from court_jump import project
from landing_ablation import read, write, finite_list, smooth_track
from pose_linkage import project_camera

ROOT=Path(__file__).resolve().parents[2]


def prepare(root,source,calibration,clip_id=None,track_ids=None):
    """一次设置输入；不接受起落帧、地面窗口或人工脚点参数。"""
    if (root/'plan.json').exists():raise ValueError('已有冻结配置，直接run或在新目录prepare')
    original=read(source/'plan.json')
    clips=[{k:c[k] for k in ['id','fps','start_frame','end_frame']} for c in original['clips'] if clip_id is None or c['id']==clip_id]
    if not clips:raise ValueError('输入没有指定视频')
    if track_ids and len(clips)!=1:raise ValueError('指定球员ID时需同时指定一个视频--clip')
    for c in clips:
        if track_ids:c['track_ids']=track_ids
    for name in ['clips','source','review']:(root/name).mkdir(parents=True,exist_ok=True)
    for c in clips:
        src=(calibration/'clips'/c['id']).resolve()
        if not (src/'projection.json').exists() or not (src/'input.mp4').exists():raise FileNotFoundError(src)
        (root/'clips'/c['id']).symlink_to(src,target_is_directory=True)
    write(root/'plan.json',{'protocol':'vnl_auto_grounding_v1','source':str(source),'clips':clips,
          'repo_head':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
          'method':'共同脚/髋抛物线隆起＋接触低分约束；全段扫描，无训练；不是PoseConvSpot',
          'detector':{'context_seconds':.2,'min_seconds':.2,'max_seconds':1.2,'min_foot_lift_body':.08,
                      'min_hip_lift_body':.06,'max_lift_body':.85,'max_fit_rmse_body':.06,'min_fit_gain':.35,
                      'contact_threshold':.5,'min_low_contact_fraction':.35,'separation_seconds':.12},
          'grounding':{'lower_foot_strength':20,'contact_strength':2,'anchor_seconds':.2,'anchor_huber_m':.15,
                       'anchor_max_rmse_m':.25,'max_ground_speed_m_s':8},
          'filter':{'order':5,'cutoff_hz':1.3,'gap_fill_max_frames':3,'edge_pad_frames':20},
          'evaluation':'推理不读参考标注；可选参考只由report读取；开发数据不作为独立泛化评测。',
          'quality_approved':False})
    for name in ['auto_grounding.py','build_auto_grounding_review.py','auto_grounding_review.html',
                 'pose_linkage.py','court_jump.py','landing_ablation.py']:
        shutil.copyfile(Path(__file__).with_name(name),root/'source'/name)
    shutil.copyfile(ROOT/'pose_motion/runtime/export_wham_contacts.py',root/'source/export_wham_contacts.py')


def finite_runs(valid):
    ids=np.flatnonzero(valid)
    return [x for x in np.split(ids,np.flatnonzero(np.diff(ids)>1)+1) if len(x)]


def signals(source, contacts, clip, data):
    cid=clip['id'];lo,hi=clip['start_frame'],clip['end_frame'];n=hi-lo+1
    front=read(source/cid/'frontend.json');cache=source/cid/cid
    output=joblib.load(cache/'wham_output.pkl');tracking=joblib.load(cache/'tracking_results.pth')
    href=np.array(data['frames'][(lo+hi)//2]['h_world_image_960'])
    all_tracks=[]
    for tid in sorted(set(s['mot_id'] for s in front['segments'])):
        uv=np.full((n,2,2),np.nan);world=np.full_like(uv,np.nan)
        contact=np.full((n,4),np.nan);hip=np.full((n,2),np.nan);bbox=np.full((n,4),np.nan)
        ankle_conf=np.zeros((n,2));hip_conf=np.zeros(n);segment=np.full(n,-1)
        stable=np.full((n,2),np.nan);foot_stable=np.full((n,2,2),np.nan)
        for s in front['segments']:
            if s['mot_id']!=tid:continue
            sid=s['segment_id'];val=output[sid];tr=tracking[sid]
            con=np.load(contacts/cid/f'contact-{sid}.npz')
            assert np.array_equal(val['frame_ids'],con['frame_ids'])
            assert np.array_equal(val['frame_ids'],tr['frame_id'])
            for j,i in enumerate(val['frame_ids']):
                assert segment[i]==-1
                feet=project_camera(val['verts'][j,[3216,3387,6617,6787]])
                uv[i]=[p[np.argmax(p[:,1])] for p in (feet[:2],feet[2:])]
                contact[i]=con['contact'][j];segment[i]=sid
                kp=tr['keypoints'][j];hip[i]=kp[11:13,:2].mean(axis=0)
                ankle_conf[i]=kp[15:17,2];hip_conf[i]=kp[11:13,2].min()
                player=next(p for p in data['frames'][lo+i]['players'] if p['id']==tid)
                bbox[i]=np.array(player['bbox'])*2
                hinv=np.linalg.inv(data['frames'][lo+i]['h_world_image_960'])
                world[i]=project(hinv,uv[i]/2)
                foot_stable[i]=project(href,world[i])*2
                stable[i]=project(href,project(hinv,[hip[i]/2]))[0]*2
        height=float(np.nanmedian(bbox[:,3]))
        # 共同参考相机中的上移为正；按全段框高归一化，不引入人工事件窗口。
        q=np.column_stack([-np.nanmax(foot_stable[:,:,1],axis=1),-stable[:,1]])/height
        for run in finite_runs(np.isfinite(q).all(axis=1)):
            q[run]=median_filter(q[run],size=(3,1),mode='nearest')
        all_tracks.append({'id':tid,'lo':lo,'hi':hi,'fps':clip['fps'],'height':height,
                           'uv':uv,'world':world,'contact':contact,'q':q,'segment':segment,
                           'bbox':bbox,'ankle_conf':ankle_conf,'hip_conf':hip_conf})
    return all_tracks


def detect(track,config):
    q=track['q'];fps=track['fps'];n=len(q)
    context=max(3,round(config['context_seconds']*fps))
    minimum=max(5,round(config['min_seconds']*fps));maximum=round(config['max_seconds']*fps)
    candidates=[]
    # 穷举起落组合，对每个组合都使用同一固定长度的前后地面上下文。
    for a in range(context,n-minimum-context):
        for b in range(a+minimum,min(a+maximum,n-context-1)+1):
            start,end=a-context,b+context
            if (track['segment'][start:end+1]!=track['segment'][a]).any() or track['segment'][a]<0:continue
            y=q[start:end+1]
            if not np.isfinite(y).all():continue
            if np.mean(track['hip_conf'][start:end+1]>.3)<.8:continue
            t=(np.arange(start,end+1)-a)/(b-a)
            hump=np.where((t>0)&(t<1),4*t*(1-t),0)
            base=np.column_stack([np.ones(len(t)),t,np.maximum(t,0),np.maximum(t-1,0)])
            design=np.column_stack([base,hump])
            coef=np.linalg.lstsq(design,y,rcond=None)[0]
            amplitude=coef[-1]
            if amplitude[0]<config['min_foot_lift_body'] or amplitude[1]<config['min_hip_lift_body']:continue
            if amplitude.max()>config['max_lift_body']:continue
            residual=y-design@coef
            error=np.sqrt(np.mean(residual**2,axis=0))
            if error.max()>config['max_fit_rmse_body']:continue
            base_error=np.sum((y-base@np.linalg.lstsq(base,y,rcond=None)[0])**2,axis=0)
            gain=1-np.sum(residual**2,axis=0)/np.maximum(base_error,1e-10)
            if gain.min()<config['min_fit_gain']:continue
            c=np.max(track['contact'][a+1:b],axis=1)
            low_fraction=float(np.mean(c<config['contact_threshold']))
            if low_fraction<config['min_low_contact_fraction']:continue
            score=float(np.sqrt(amplitude.prod())*np.sqrt(gain.prod())/(error.mean()+.02))
            candidates.append({'a':a,'b':b,'score':score,'amplitude_body':amplitude.tolist(),
                               'fit_rmse_body':error.tolist(),'fit_gain':gain.tolist(),'low_contact_fraction':low_fraction})
    selected=[];suppressed=[]
    gap=max(1,round(config['separation_seconds']*fps))
    for c in sorted(candidates,key=lambda x:x['score'],reverse=True):
        if any(c['a']<s['b']+gap and c['b']>s['a']-gap for s in selected):
            suppressed.append(c);continue
        near=[p for p in candidates if p['score']>=c['score']*.9 and p['a']<c['b'] and p['b']>c['a']]
        c={**c,'takeoff_range':[min(p['a'] for p in near),max(p['a'] for p in near)],
           'landing_range':[min(p['b'] for p in near),max(p['b'] for p in near)]}
        selected.append(c)
    return sorted(selected,key=lambda c:c['a']),{'passing_pairs':len(candidates),'suppressed_pairs':len(suppressed)}


def support_points(track,config):
    """接触分数、足点图像高度与连续性融合；低分保留但标记，不靠人工选脚。"""
    n=len(track['uv']);weights=np.full((n,2),np.nan)
    score=np.maximum(track['contact'][:,:2].max(axis=1),0)[:,None]
    score=np.column_stack([score[:,0],np.maximum(track['contact'][:,2:].max(axis=1),0)])
    for run in finite_runs(np.isfinite(track['world']).all(axis=(1,2))):
        y=track['uv'][run,:,1]/track['height']
        logits=(y-y.max(axis=1,keepdims=True))*config['lower_foot_strength']+score[run]*config['contact_strength']
        w=np.exp(logits-logits.max(axis=1,keepdims=True));w/=w.sum(axis=1,keepdims=True)
        w=median_filter(w,size=(3,1),mode='nearest');w/=w.sum(axis=1,keepdims=True)
        weights[run]=w
    xy=np.sum(track['world']*weights[:,:,None],axis=1)
    uv=np.sum(track['uv']*weights[:,:,None],axis=1)
    return xy,uv,weights


def estimate_anchor(raw,track,boundary,direction,air,config):
    """自动从单侧短地面窗取所有合格帧，稳健直线外推到事件端点。"""
    span=max(3,round(config['anchor_seconds']*track['fps']))
    query=np.arange(max(0,boundary-span+1),boundary+1) if direction<0 else np.arange(boundary,min(len(raw),boundary+span))
    segment=track['segment'][boundary]
    valid=np.isfinite(raw[query]).all(axis=1)&(~air[query])&(track['segment'][query]==segment)
    query=query[valid]
    if len(query)<3:return None,{'reason':'接地窗不足3个有效观测','frames':(query+track['lo']).tolist()}
    t=(query-boundary)/track['fps'];design=np.column_stack([np.ones(len(t)),t])
    contact=np.clip(np.max(track['contact'][query],axis=1),0,1)
    weight=.25+.75*contact
    for _ in range(3):
        coef=np.linalg.lstsq(design*np.sqrt(weight[:,None]),raw[query]*np.sqrt(weight[:,None]),rcond=None)[0]
        residual=np.linalg.norm(raw[query]-design@coef,axis=1)
        weight=(.25+.75*contact)*np.minimum(1,config['anchor_huber_m']/np.maximum(residual,1e-8))
    endpoint=coef[0];rmse=float(np.sqrt(np.mean(residual**2)))
    info={'frames':(query+track['lo']).tolist(),'weights':weight.tolist(),'rmse_m':rmse,
          'mean_contact':float(contact.mean()),'speed_m_s':float(np.linalg.norm(coef[1])),
          'point':endpoint.tolist()}
    if rmse>config['anchor_max_rmse_m'] or info['speed_m_s']>config['max_ground_speed_m_s']:
        return None,{**info,'reason':'接地窗口散乱或速度不合理'}
    return endpoint,info


def reconstruct_track(track,events,config,filter_config):
    raw,uv,weights=support_points(track,config)
    air=np.zeros(len(raw),bool)
    for e in events:air[e['a']+1:e['b']]=True
    clean=raw.copy();final_events=[]
    for e in events:
        p0,left=estimate_anchor(raw,track,e['a'],-1,air,config)
        p1,right=estimate_anchor(raw,track,e['b'],1,air,config)
        item={**e,'takeoff':e['a']+track['lo'],'landing':e['b']+track['lo'],
              'takeoff_range':[x+track['lo'] for x in e['takeoff_range']],
              'landing_range':[x+track['lo'] for x in e['landing_range']],
              'pre_anchor':left,'post_anchor':right}
        if p0 is None or p1 is None:
            item['status']='uncertain';clean[e['a']+1:e['b']]=np.nan
        else:
            item['status']='corrected'
            clean[e['a']:e['b']+1]=np.linspace(p0,p1,e['b']-e['a']+1)
        final_events.append(item)
    smooth=smooth_track(clean,track['fps'],filter_config)
    for e in final_events:
        a,b=e['a'],e['b']
        if e['status']=='corrected':smooth[a:b+1]=np.linspace(smooth[a],smooth[b],b-a+1)
        else:smooth[a+1:b]=np.nan
    return {'id':track['id'],'valid_frames':[track['lo'],track['hi']],'fps':track['fps'],
            'events':final_events,'raw':finite_list(raw),'corrected':finite_list(smooth),
            'raw_smooth':finite_list(smooth_track(raw,track['fps'],filter_config)),
            'support_image':finite_list(uv),'foot_image':[x.tolist() if np.isfinite(x).all() else None for x in track['uv']],
            'weights':finite_list(weights),'contact':finite_list(track['contact']),
            'pose_signal':finite_list(track['q']),'segments':track['segment'].tolist(),
            'coverage':int(np.isfinite(raw).all(axis=1).sum())}


def run(root):
    plan=read(root/'plan.json');source=Path(plan['source']);all_results={'protocol':plan['protocol'],'clips':[],'quality_approved':False}
    for clip in plan['clips']:
        data=read(root/'clips'/clip['id']/'projection.json')
        tracks=signals(source,root/'contacts',clip,data)
        if clip.get('track_ids'):
            missing=set(clip['track_ids'])-{t['id'] for t in tracks}
            if missing:raise ValueError(f'指定ID没有可用人体缓存：{sorted(missing)}')
            tracks=[t for t in tracks if t['id'] in clip['track_ids']]
        results=[]
        for tr in tracks:
            events,diagnostic=detect(tr,plan['detector'])
            result=reconstruct_track(tr,events,plan['grounding'],plan['filter']);result['detection_diagnostic']=diagnostic
            results.append(result)
            print(json.dumps({'clip':clip['id'],'id':tr['id'],'events':[(e['takeoff'],e['landing'],e['status']) for e in result['events']]}),flush=True)
        all_results['clips'].append({'id':clip['id'],'fps':clip['fps'],'valid_frames':[clip['start_frame'],clip['end_frame']],'tracks':results})
    write(root/'inference.json',all_results)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--experiment',type=Path,required=True)
    p.add_argument('stage',nargs='?',default='run',choices=['prepare','contacts','run','report','all'])
    p.add_argument('--source',type=Path,help='WHAM-MOT缓存批次')
    p.add_argument('--calibration',type=Path,help='包含clips/<id>/{projection.json,input.mp4}的已有标定批次')
    p.add_argument('--clip',help='选定视频ID；未指定则处理全部')
    p.add_argument('--track-id',type=int,action='append',help='可重复；不指定则处理输入全部候选身份')
    p.add_argument('--contacts',type=Path,help='复用已有contact导出目录，避免重放网络')
    p.add_argument('--reference',type=Path,help='可选：只在report阶段加载D/F参考实验')
    p.add_argument('--gpu',help='需重放网络时指定CUDA_VISIBLE_DEVICES')
    a=p.parse_args();root=a.experiment.resolve()
    if a.stage in ['prepare','all'] and not (root/'plan.json').exists():
        if not a.source or not a.calibration:p.error('prepare/all首次运行需要--source和--calibration')
        prepare(root,a.source.resolve(),a.calibration.resolve(),a.clip,a.track_id)
    elif a.stage=='prepare':p.error('已有plan.json，不能覆盖冻结输入')
    if a.stage in ['contacts','all']:
        plan=read(root/'plan.json');target=root/'contacts'
        if a.contacts:
            source_contacts=a.contacts.resolve()
            if read(source_contacts/'manifest.json')['source']!=plan['source']:raise ValueError('接触缓存来源不同')
            if not target.exists():target.symlink_to(source_contacts,target_is_directory=True)
            elif target.resolve()!=source_contacts:raise ValueError('输出已包含不同的接触目录')
        if not (target/'manifest.json').exists():
            env=os.environ.copy()
            if a.gpu is not None:env['CUDA_VISIBLE_DEVICES']=a.gpu
            subprocess.run([sys.executable,str(ROOT/'pose_motion/runtime/export_wham_contacts.py'),
                            '--source',plan['source'],'--output',str(target)],env=env,check=True)
        manifest=read(target/'manifest.json')
        if manifest['source']!=plan['source']:raise ValueError('接触缓存来源不同')
        if not {c['id'] for c in plan['clips']}<={c['id'] for c in manifest['clips']}:raise ValueError('接触缓存未完成全部视频')
    if a.stage in ['run','all']:run(root)
    if a.stage in ['report','all']:
        from build_auto_grounding_review import build
        build(root,a.reference.resolve() if a.reference else None)
