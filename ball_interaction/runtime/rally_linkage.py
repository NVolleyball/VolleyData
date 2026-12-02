"""连续回合人球联动：复用检测缓存，显式事件分段，共享触球端点与远程审阅。"""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import cv2
import numpy as np
import joblib
from scipy.optimize import least_squares, root as find_root
from scipy.ndimage import median_filter

if __package__:
    from .vnl_physics import project, camera_from_h, focal_from_h, at_height, stats
    from .human_linkage import camera_rotation, ray_fuse, player_at, ground_anchor
    from .physics_solver import Flight, ballistic_velocity, step_sizes, integrate
else:
    from vnl_physics import project, camera_from_h, focal_from_h, at_height, stats
    from human_linkage import camera_rotation, ray_fuse, player_at, ground_anchor
    from physics_solver import Flight, ballistic_velocity, step_sizes, integrate

REPO = Path(__file__).resolve().parents[2]


def read(path):
    return json.loads(Path(path).read_text())


def write(path, value):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+'\n')


def prepare_inference(root):
    """先固定新样本、完整主镜头与人体设置；触球/球场标注随后独立冻结。"""
    if (root/'inference-plan.json').exists():
        raise ValueError('人体推理配置已冻结')
    root.mkdir(parents=True, exist_ok=True)
    archive=Path(os.environ['VOLLEY_DATA_ROOT'])/'Archived/eval'
    source=archive/'20261201_game_state_vnl_dual_baseline'
    clips=read(source/'results.json')['clips']
    specs=[('16121_r001',75,240,None),('18949_r143',72,312,None),
           ('16121_r049',50,405,list(range(1,17))),('18949_r035',25,355,list(range(1,13)))]
    config={'visibility_threshold':.3,'minimum_joints':6,'minimum_segment_frames':2,
            'mode':'local','flip_eval':True,'smplify':False}
    plan={'protocol':'vnl_rally_pose_inputs_v1','frozen_at':datetime.now().astimezone().isoformat(),
          'selection':'原两例扩展，加同一已冻结八回合批次中的女排第二局第49回合与男排第一局第35回合；依据视频主镜头及连续攻防长度选取，不根据新结果换片',
          'source_baseline':str(source),'source_pose':str(archive/'20261202_pose_motion_wham_mot'),
          'configuration':config,'clips':[],
          'repo_head':subprocess.check_output(['git','rev-parse','HEAD'],cwd=REPO,text=True).strip()}
    for cid,lo,hi,ids in specs:
        c=next(c for c in clips if c['id']==cid)
        plan['clips'].append({**c,'view_frames':[lo,hi],'pose_start_frame':lo,'pose_frames':hi-lo+1,
                              'reuse_pose':ids is None,'target_ids':ids})
    write(root/'inference-plan.json',plan)
    for name,p in [('baseline',source),('old_pose',archive/'20261202_pose_motion_wham_mot'),
                   ('old_court',archive/'20261202_game_state_landing_ablation'),
                   ('old_linkage',archive/'20261202_ball_interaction_human_linkage')]:
        (root/name).symlink_to(p,target_is_directory=True)
    snap=root/'source/inference';snap.mkdir(parents=True)
    for path in [Path(__file__),REPO/'pose_motion/runtime/run_wham.py',REPO/'pose_motion/runtime/mot_frontend.py']:
        shutil.copyfile(path,snap/path.name)
    for c in plan['clips']:
        cid=c['id'];d=root/'clips'/cid;d.mkdir(parents=True)
        for name,p in [('input.mp4',source/'clips'/cid/'input.mp4'),
                       ('tracks.txt',source/'clips'/cid/'deep-eiou/tracks.txt'),
                       ('candidates.json',source/'clips'/cid/'wasb/candidates.json')]:
            if not p.exists():raise FileNotFoundError(p)
            (d/name).symlink_to(p)
        if c['reuse_pose']:
            (d/'pose').symlink_to(archive/'20261202_pose_motion_wham_mot'/cid,target_is_directory=True)
            (d/'projection.json').symlink_to(archive/'20261202_game_state_landing_ablation/clips'/cid/'projection.json')
            continue
        lo,hi=c['view_frames'];video=d/f'{cid}.mp4'
        subprocess.run(['ffmpeg','-v','error','-nostdin','-i',str(d/'input.mp4'),'-vf',
                        f'trim=start_frame={lo}:end_frame={hi+1},setpts=PTS-STARTPTS',
                        '-an','-c:v','libx264','-crf','18','-pix_fmt','yuv420p','-threads','4',
                        '-movflags','+faststart',str(video)],check=True)
        cap=cv2.VideoCapture(str(video));assert int(cap.get(7))==hi-lo+1;cap.release()
        rows=np.loadtxt(d/'tracks.txt',delimiter=',',ndmin=2)
        rows=rows[(rows[:,0]>=lo+1)&(rows[:,0]<=hi+1)]
        obs=[{'frame':int(r[0])-1-lo,'mot_id':int(r[1]),
              'bbox_xyxy':[float(r[2]),float(r[3]),float(r[2]+r[4]),float(r[3]+r[5])]} for r in rows]
        write(d/'mot-input.json',{**config,'frames':hi-lo+1,'target_ids':c['target_ids'],
                                 'roster_source':'assistant_visual_candidate','human_confirmed':False,'observations':obs})


def infer(root, clip, gpu):
    c=next(c for c in read(root/'inference-plan.json')['clips'] if c['id']==clip)
    if c['reuse_pose']:return
    d=root/'clips'/clip;out=d/'pose';out.mkdir(exist_ok=True)
    if (out/'run.json').exists() and read(out/'run.json')['status']=='completed':return
    with (out/'run.log').open('a') as log:
        subprocess.run([str(REPO/'external-data/volley3d/envs/wham/bin/python'),'-u',
                        str(REPO/'pose_motion/runtime/run_wham.py'),'--video',str(d/f'{clip}.mp4'),
                        '--output',str(out),'--mot-input',str(d/'mot-input.json')],
                       env=dict(os.environ,CUDA_VISIBLE_DEVICES=str(gpu)),stdout=log,stderr=subprocess.STDOUT,check=True)


def calibrate(root):
    sys.path.insert(0,str(REPO))
    from game_state.runtime.court_jump import build_camera, filtered_tracks, homography, project
    calibration=read(root/'calibration.json');plan=read(root/'inference-plan.json')
    cv2.setNumThreads(2);cv2.setRNGSeed(0)
    for c in plan['clips']:
        if c['reuse_pose']:continue
        d=root/'clips'/c['id'];out=d/'projection.json'
        if out.exists():raise ValueError('场地结果已存在；修改标注须另设版本，禁止覆盖')
        ann=calibration['clips'][c['id']];canonical=calibration['world_quad']
        fit=[]
        for a in ann['fit']:
            h=homography(a['world_quad'],a['image_quad'])
            fit.append({'frame':a['frame'],'image_quad':project(h,canonical).tolist()})
        hs,linear,rows,motion=build_camera(root,c,{'fit':fit,'valid_frames':ann['valid_frames']},canonical,calibration['motion'])
        tr=filtered_tracks(rows,hs,c['fps'],calibration['filter']);lo,hi=ann['valid_frames'];frames=[]
        for f in range(c['frames']):
            rec={'frame':f,'valid':f in hs,'players':[]}
            if f in hs:
                rec['h_world_image_960']=hs[f].tolist()
                for mid,t in tr.items():
                    i=f-lo
                    if not np.isfinite(t['smooth'][i]).all():continue
                    rr=rows[f][rows[f][:,1]==mid]
                    rec['players'].append({'id':mid,'bbox':(rr[0,2:6]/2).tolist() if len(rr) else None,
                        'raw':t['raw'][i].tolist() if np.isfinite(t['raw'][i]).all() else None,
                        'smooth':t['smooth'][i].tolist(),'corrected':t['smooth'][i].tolist(),
                        'z_prior':0.,'gap_interpolated':not len(rr)})
            frames.append(rec)
        write(out,{'clip':c,'valid_frames':[lo,hi],'frames':frames,'motion':motion,'annotation':ann})
        cap=cv2.VideoCapture(str(d/'input.mp4'));audit=[]
        for f in sorted(set(a['frame'] for a in ann['fit'])|set((a['frame']+b['frame'])//2 for a,b in zip(ann['fit'][:-1],ann['fit'][1:]))):
            cap.set(1,f);ok,im=cap.read();assert ok;im=cv2.resize(im,(960,540))
            for x in [0,6,9,12,18]:
                points=project(hs[f],[[x,0],[x,9]]).astype(int);cv2.line(im,tuple(points[0]),tuple(points[1]),(0,255,255),2)
            for y in [0,9]:
                points=project(hs[f],[[0,y],[18,y]]).astype(int);cv2.line(im,tuple(points[0]),tuple(points[1]),(0,255,255),2)
            path=root/'evidence'/f"{c['id']}-calibrated-{f}.jpg";cv2.imwrite(str(path),im);audit.append(str(path.relative_to(root)))
        cap.release();write(d/'calibration-audit.json',{'images':audit,'fallback_intervals':motion['fallback_intervals']})
        print(c['id'],'标定完成','回退区间',motion['fallback_intervals'],flush=True)


def freeze(root):
    if (root/'plan.json').exists():
        raise ValueError('配置已冻结')
    if not (root/'annotations.json').exists():raise ValueError('须先冻结人工事件输入')
    plan={'protocol':'vnl_rally_human_linkage_v2',
          'frozen_at':datetime.now().astimezone().isoformat(),
          'question':'四个连续回合内，人手先验与球点能否组成连续、可审阅的球场平面轨迹？',
          'physical':{'gravity':9.81,'drag':.035,'substeps':16},
          'camera':{'principal_point':[480,270],'focal_median_window':31,
                    'method':'逐帧单应性估计焦距，正值插值后31帧中值滤波；逐帧PnP，保留误差'},
          'fit':{'prior_sigma_m':[.5,.5,.3],'internal_sigma_px':8.,'endpoint_sigma_px':4.,
                 'maximum_endpoint_shift_m':[1.,1.,.6],
                 'maximum_height_shift_m':.8,'max_nfev':80,
                 'split':'每段去除端点±2帧，偶数帧拟合、奇数帧同源留出；端点不计分',
                 'parameterization':'共享三维触球节点；人体先验、端点像素与段内球点联合拟合，节点偏移有界，触球时允许速度不连续',
                 'observation_weight':'每段拟合项乘sqrt(min(1,20/n_train))，保留全部观测'},
          'pose':{'confidence_threshold':.3,'proxy':'接发/传球取双腕均值，发球/扣球选离球像素最近的可信手腕；均不是实测球心',
                  'ground':'复用已有D组；其他已标跳跃将起落边界raw地面位置线性插值，未跳者沿用平滑bbox底',
                  'missing':'保留失败原因并明确降级为弱高度假设，不冒充人体约束'},
          'fallback_height_m':{'serve':2.8,'receive':1.0,'set':2.3,'attack':2.8,'block':2.8,'dig':.9,'net':2.7,'entry':2.8,'exit':.6,'floor':.105},
          'quality_approved':False,
          'limitations':['人工触球时刻/归属、网口分段、起落与场地读点；不是自动完整回合恢复',
                         '单目深度/人体尺度/相机高度没有独立真值，留出像素一致性不等于3D精度',
                         '网口1–2帧的短段和疑似擦拦只能看作分段假设',
                         '出画后不外推落点；死球后不继续物理连线；背景MOT不是实名或完整球员名单',
                         '端点像素参与拟合，不计入留出指标；端点偏差单独报告']}
    write(root/'plan.json',plan)
    snapshot=root/'source/solver';snapshot.mkdir(parents=True,exist_ok=True)
    for name in ['rally_linkage.py','rally_linkage_review.html','physics_solver.py','human_linkage.py','vnl_physics.py','test_rally_linkage.py']:
        p=Path(__file__).with_name(name)
        if p.exists():shutil.copyfile(p,snapshot/name)


def shooting_flight(p0,p1,duration,fps,physical):
    """同一离散物理模型，3维根求解加速；端点误差仍须小于0.1毫米。"""
    p0,p1=np.asarray(p0,float),np.asarray(p1,float)
    steps=step_sizes(duration,fps,physical['substeps'])
    def residual(v):
        return integrate(p0,v,steps,physical['drag'],physical['gravity'],False)-p1
    opt=find_root(residual,ballistic_velocity(p0,p1,duration,physical['gravity']),tol=1e-8)
    err=float(np.linalg.norm(residual(opt.x)))
    if not opt.success or err>1e-4:
        raise ValueError(f'物理边界求解失败：{opt.message}，误差{err}')
    xyz=integrate(p0,opt.x,steps,physical['drag'],physical['gravity'])
    ts=np.r_[0,np.cumsum(steps)];ts[-1]=duration
    return Flight(ts,xyz,opt.x,True,err,int(opt.nfev),str(opt.message))


def pose_prior(root,c,event,data,p,focal,plan,cache):
    """返回原始人体先验；缺失直接抛错，由调用者显式记录降级。"""
    mapping,tracking,outputs=cache;mid=event['mot_id'];f=event['frame']
    local=f-c['pose_start_frame'];s=next((x for x in mapping if x['mot_id']==mid and local in x['frames']),None)
    if s is None:raise ValueError('该触球人/帧缺少人体段')
    sid=s['segment_id'];jfile=np.load(root/'clips'/c['id']/'pose'/c['id']/f'joints-camera-{sid}.npz')
    matches=np.flatnonzero(jfile['frame_ids']==local)
    if len(matches)!=1:raise ValueError('人体帧号不唯一')
    i=int(matches[0]);track=tracking[sid]
    if int(track['frame_id'][i])!=local or int(outputs[sid]['frame_ids'][i])!=local:raise ValueError('人体帧号不一致')
    kp=track['keypoints'][i];wrists=[9,10]
    if event['kind'] in ['serve','attack']:
        wrists=[k for k in wrists if kp[k,2]>plan['pose']['confidence_threshold']]
        if not wrists:raise ValueError('两手腕均低置信')
        wrists=[min(wrists,key=lambda k:np.linalg.norm(kp[k,:2]/2-event['uv']))]
    if np.min(kp[wrists,2])<=plan['pose']['confidence_threshold']:raise ValueError('双腕代理至少一腕低置信')
    rot=camera_rotation(p,focal,plan['camera']['principal_point'])
    joints=jfile['joints'][i]@rot;vertices=outputs[sid]['verts'][i]@rot
    support=np.r_[joints[[15,16],:2].mean(axis=0),vertices[:,2].min()]
    delta=joints[wrists].mean(axis=0)-support
    if c['reuse_pose']:
        old_events=read(root/'old_court/results.json')['events']
        extra=read(root/'old_linkage/annotations.json')['additional_jump']
        ground,source=ground_anchor(data,old_events,extra,f,mid)
        inherited=any(e['clip']==c['id'] and e['track_id']==mid for e in old_events) or (extra['clip']==c['id'] and extra['mot_id']==mid)
    else:
        ground=np.r_[player_at(data,f,mid)['corrected'],0.];source='平滑bbox底地面轨迹';inherited=False
    if event.get('jump') and not inherited:
        a,b=event['jump'];q=(f-a)/(b-a)
        if not a<=f<=b:raise ValueError('触球不在所标起落内')
        ends=[player_at(data,t,mid)['raw'] for t in [a,b]]
        if any(x is None for x in ends):raise ValueError('起落边界地面位置缺失')
        ground=np.r_[(1-q)*np.array(ends[0])+q*np.array(ends[1]),.5*9.81*(f-a)*(b-f)/c['fps']**2]
        source='人工起落候选＋边界bbox底插值'
    prior=ground+delta
    if not np.isfinite(prior).all() or prior[2]<.1:raise ValueError('人体高度先验无效')
    return {'xyz':prior.tolist(),'ground_xyz':ground.tolist(),'source':source,'wrists':wrists,
            'wrist_confidence':kp[wrists,2].tolist(),'wrist_uv':(kp[wrists,:2]/2).tolist(),
            'pose_ball_distance_px':float(np.linalg.norm(kp[wrists,:2].mean(axis=0)/2-event['uv'])),
            'segment_id':sid,'local_frame':local}


def run_clip(root,c):
    cid=c['id'];out=root/'clips'/cid/'result.json'
    if out.exists():
        existing=read(out)
        if existing['protocol']!=read(root/'plan.json')['protocol']:raise ValueError('结果协议与配置不符；须保留旧版并重评')
        return existing
    start=time.time();plan=read(root/'plan.json');ann=read(root/'annotations.json')['clips'][cid]
    data=read(root/'clips'/cid/'projection.json');lo,hi=data['valid_frames']
    raw=np.array([focal_from_h(data['frames'][f]['h_world_image_960'],[480,270]) or np.nan for f in range(lo,hi+1)])
    valid=np.isfinite(raw)&(raw>0)
    if not valid.any():raise ValueError('无正焦距')
    focals=median_filter(np.interp(np.arange(len(raw)),np.flatnonzero(valid),raw[valid]),size=plan['camera']['focal_median_window'],mode='nearest')
    cameras={};diags=[]
    for f,focal in zip(range(lo,hi+1),focals):
        cameras[f],diag=camera_from_h(data['frames'][f]['h_world_image_960'],focal,[480,270]);diags.append(diag)
    folder=root/'clips'/cid/'pose';cache=(read(folder/'frontend.json')['segments'],joblib.load(folder/cid/'tracking_results.pth'),joblib.load(folder/cid/'wham_output.pkl'))
    events=[]
    for event in ann['events']:
        e=dict(event);f=e['frame'];e['pose']=None;e['fallback_reason']=None
        if e['mot_id'] is not None:
            try:e['pose']=pose_prior(root,c,e,data,cameras[f],focals[f-lo],plan,cache)
            except (ValueError,StopIteration,KeyError,IndexError) as exc:e['fallback_reason']=str(exc) or type(exc).__name__
        if e['pose']:
            prior=np.array(e['pose']['xyz']);sigma=np.array(plan['fit']['prior_sigma_m'])
            lower=max(.05,prior[2]-plan['fit']['maximum_height_shift_m']);upper=prior[2]+plan['fit']['maximum_height_shift_m']
        else:
            h=plan['fallback_height_m'][e['kind']];prior=at_height(cameras[f],e['uv'],h)
            sigma=np.array([1.5,1.5,1.]);lower,upper=.05,4.5
            if e['kind']=='net':lower,upper=2.1,3.8
            if e['kind']=='floor':lower,upper=.105-1e-7,.105+1e-7;sigma=np.array([.5,.5,.001])
        fused=ray_fuse(cameras[f],e['uv'],prior,sigma)
        e.update(prior_xyz=prior.tolist(),sigma=sigma.tolist(),height_bounds=[float(lower),float(upper)],initial_height=float(np.clip(fused[2],lower+1e-9,upper-1e-9)))
        events.append(e)
    del cache
    write(root/'clips'/cid/'endpoint-audit.json',{'events':events})
    obs={o['frame']:[o['best']['x']/2,o['best']['y']/2] for o in read(root/'clips'/cid/'candidates.json') if o['best']}
    segments=[]
    for i,(a,b) in enumerate(zip(events[:-1],events[1:])):
        if b['frame']<=a['frame']:raise ValueError('事件时间须严格递增')
        fs=list(range(a['frame'],b['frame']+1));internal=[f for f in fs if a['frame']+2<f<b['frame']-2 and f in obs]
        segments.append({'index':i,'frames':fs,'train_frames':[f for f in internal if f%2==0],
                         'holdout_frames':[f for f in internal if f%2==1],
                         'uncertain':a['uncertain'] or b['uncertain'] or len(fs)<=4})
    xyz_mode='maximum_endpoint_shift_m' in plan['fit']
    def nodes(z):
        return z.reshape(-1,3) if xyz_mode else np.array([at_height(cameras[e['frame']],e['uv'],h) for e,h in zip(events,z)])
    memo={}
    def evaluate(points,i):
        key=(i,*points[i],*points[i+1])
        if key in memo:return memo[key]
        s=segments[i];fs=s['frames']
        try:fl=shooting_flight(points[i],points[i+1],(fs[-1]-fs[0])/c['fps'],c['fps'],plan['physical'])
        except ValueError as exc:raise ValueError(f'{cid} f{fs[0]}–{fs[-1]} {points[i]} → {points[i+1]}: {exc}') from exc
        xyz=fl.at((np.array(fs)-fs[0])/c['fps']);xyz[0]=points[i];xyz[-1]=points[i+1]
        uv=np.array([project(cameras[f],x)[0] for f,x in zip(fs,xyz)])
        value=(xyz,uv,fl);memo[key]=value
        return value
    def residual(z):
        pts=nodes(z);parts=[((pts-np.array([e['prior_xyz'] for e in events]))/np.array([e['sigma'] for e in events])).ravel()]
        if xyz_mode:
            parts.append(np.array([(project(cameras[e['frame']],p)[0]-e['uv'])/plan['fit']['endpoint_sigma_px'] for e,p in zip(events,pts)]).ravel())
        for i,s in enumerate(segments):
            fs=s['train_frames']
            if not fs:continue
            xyz,uv,fl=evaluate(pts,i);weight=np.sqrt(min(1,20/len(fs)))
            parts.append(((uv[np.array(fs)-s['frames'][0]]-np.array([obs[f] for f in fs]))/plan['fit']['internal_sigma_px']*weight).ravel())
        return np.concatenate(parts)
    if xyz_mode:
        prior=np.array([e['prior_xyz'] for e in events]);bound=np.array(plan['fit']['maximum_endpoint_shift_m'])
        lower=prior-bound;upper=prior+bound;lower[:,2]=np.maximum(.05,lower[:,2])
        for i,e in enumerate(events):
            if not e['pose']:
                lower[i]=prior[i]-[3.,3.,1.5];upper[i]=prior[i]+[3.,3.,1.5]
                lower[i,2],upper[i,2]=e['height_bounds']
            if e['kind']=='floor':lower[i,2],upper[i,2]=.105-1e-7,.105+1e-7
        z0=np.clip(prior,lower+1e-9,upper-1e-9).ravel();bounds=(lower.ravel(),upper.ravel())
    else:
        z0=np.array([e['initial_height'] for e in events]);bounds=np.array([e['height_bounds'] for e in events]).T
    opt=least_squares(residual,z0,bounds=bounds,diff_step=.001,max_nfev=plan['fit']['max_nfev'],ftol=1e-6,xtol=1e-6,gtol=1e-5)
    pts=nodes(opt.x);initial=nodes(z0);totalpred=[];totalobs=[]
    for i,s in enumerate(segments):
        xyz,uv,fl=evaluate(pts,i);x0,u0,_=evaluate(initial,i)
        s.update(xyz=xyz.tolist(),uv=uv.tolist(),prior_xyz=x0.tolist(),prior_uv=u0.tolist(),speed0_m_s=float(np.linalg.norm(fl.velocity0)),endpoint_residual_m=fl.endpoint_residual)
        for name in ['train','holdout']:
            fs=s[name+'_frames'];pred=uv[np.array(fs,dtype=int)-s['frames'][0]];truth=np.array([obs[f] for f in fs]);s[name]=stats(pred,truth)
            if name=='holdout':totalpred.extend(pred);totalobs.extend(truth)
        s['flags']=[]
        if s['uncertain']:s['flags'].append('事件或极短段待确认')
        if len(s['train_frames'])<3:s['flags'].append('内部拟合观测不足')
        if s['holdout']['rmse_px'] is not None and s['holdout']['rmse_px']>15:s['flags'].append('投影偏差较大')
        if min(xyz[:,2])<0:s['flags'].append('出现地下轨迹')
    for i,e in enumerate(events):
        gap=np.minimum(pts[i]-lower[i],upper[i]-pts[i]) if xyz_mode else np.array([opt.x[i]-bounds[0,i],bounds[1,i]-opt.x[i]])
        e.update(xyz=pts[i].tolist(),optimized_height=float(pts[i,2]),bound_hit=bool(gap.min()<.02 and e['kind']!='floor'),
                 endpoint_reprojection_px=float(np.linalg.norm(project(cameras[e['frame']],pts[i])[0]-e['uv'])),
                 shift_from_prior_m=float(np.linalg.norm(pts[i]-e['prior_xyz'])))
    result={'clip':c,'protocol':plan['protocol'],'events':events,'segments':segments,'observations':[{'frame':f,'uv':uv} for f,uv in obs.items() if lo<=f<=hi],
            'optimizer':{'success':bool(opt.success),'message':opt.message,'evaluations':opt.nfev},'holdout':stats(totalpred,totalobs),
            'camera':{'focal_px_range':[float(focals.min()),float(focals.max())],'max_ground_fit_rmse_px':max(d['ground_fit_rmse_px'] for d in diags)},
            'valid_frames':[lo,hi],'warnings':ann['warnings'],'seconds':time.time()-start,
            'summary':{'events':len(events),'segments':len(segments),'pose_priors':sum(e['pose'] is not None for e in events),
                       'pose_failures':sum(e['fallback_reason'] is not None for e in events),'ball_frames':events[-1]['frame']-events[0]['frame']+1,
                       'shared_endpoint_max_gap_m':max(float(np.linalg.norm(np.array(a['xyz'][-1])-b['xyz'][0])) for a,b in zip(segments[:-1],segments[1:]))}}
    write(out,result);print(cid,result['summary'],result['holdout'],flush=True);return result


def run(root,clip=None):
    cv2.setNumThreads(2)
    clips=read(root/'inference-plan.json')['clips']
    if clip:clips=[c for c in clips if c['id']==clip]
    results=[run_clip(root,c) for c in clips]
    if not clip:write(root/'results.json',{'protocol':read(root/'plan.json')['protocol'],'quality_approved':False,'clips':results})


def report(root):
    results=read(root/'results.json');plan=read(root/'plan.json');review=root/'review';review.mkdir(exist_ok=True)
    if results['protocol']!=plan['protocol']:raise ValueError('结果协议与配置不符')
    payload={'protocol':plan['protocol'],'limitations':plan['limitations'],'clips':[]}
    for r in results['clips']:
        cid=r['clip']['id'];d=review/cid;d.mkdir(exist_ok=True)
        lo,hi=r['valid_frames'];fps=r['clip']['fps'];video=d/'video.mp4'
        if not video.exists():
            subprocess.run(['ffmpeg','-v','error','-nostdin','-i',str(root/'clips'/cid/'input.mp4'),'-vf',
                            f'trim=start_frame={lo}:end_frame={hi+1},setpts=PTS-STARTPTS,scale=960:540',
                            '-an','-c:v','libx264','-crf','19','-pix_fmt','yuv420p','-threads','4','-movflags','+faststart',str(video)],check=True)
        cap=cv2.VideoCapture(str(video));assert int(cap.get(7))==hi-lo+1;cap.release()
        projection=read(root/'clips'/cid/'projection.json')
        players=[{'frame':f,'players':[{'id':p['id'],'xy':p['corrected'],'bbox':p['bbox']} for p in projection['frames'][f]['players']]} for f in range(lo,hi+1)]
        # 仅修正本批明确给出起落的触球人；其余背景候选保留原始现态。
        for event in r['events']:
            if not event.get('jump') or not event.get('pose'):continue
            a,b=event['jump'];mid=event['mot_id']
            try:ends=[player_at(projection,t,mid)['raw'] for t in [a,b]]
            except StopIteration:continue
            if any(x is None for x in ends):continue
            for f in range(max(a,lo),min(b,hi)+1):
                p=next((x for x in players[f-lo]['players'] if x['id']==mid),None)
                if p:p['xy']=((1-(f-a)/(b-a))*np.array(ends[0])+(f-a)/(b-a)*np.array(ends[1])).tolist()
        title={'16121_r001':'女排 · 原例扩展','18949_r143':'男排 · 原例扩展','16121_r049':'女排 · 新增连续攻防','18949_r035':'男排 · 新增多次攻防'}[cid]
        payload['clips'].append({**r,'title':title,'players':players,'video':f'{cid}/video.mp4','duration_s':(hi-lo+1)/fps})
    write(review/'data.json',payload)
    shutil.copyfile(Path(__file__).with_name('rally_linkage_review.html'),review/'index.html')
    shutil.copyfile(REPO/'review_tools/client.js',review/'review-client.js')
    approval=review/'approval.json'
    if not approval.exists():write(approval,{'protocol':plan['protocol'],'status':'pending','quality_approved':False,'notes':'','clips':{r['clip']['id']:{'status':'pending','notes':''} for r in results['clips']}})
    snapshot=root/'source/delivered';snapshot.mkdir(parents=True,exist_ok=True)
    for name in ['rally_linkage.py','rally_linkage_review.html','test_rally_linkage.py','test_rally_linkage_review.cjs']:
        p=Path(__file__).with_name(name)
        if p.exists():shutil.copyfile(p,snapshot/name)
    print('连续回合审阅已生成',review,flush=True)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--experiment',type=Path,required=True)
    ap.add_argument('--clip');ap.add_argument('--gpu',type=int,default=3)
    ap.add_argument('stage',choices=['prepare-inference','infer','calibrate','freeze','run','report'])
    args=ap.parse_args();root=args.experiment.resolve()
    if args.stage=='prepare-inference':prepare_inference(root)
    elif args.stage=='infer':infer(root,args.clip,args.gpu)
    elif args.stage=='calibrate':calibrate(root)
    elif args.stage=='freeze':freeze(root)
    elif args.stage=='run':run(root,args.clip)
    elif args.stage=='report':report(root)
