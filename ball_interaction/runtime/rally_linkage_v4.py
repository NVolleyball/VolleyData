"""只读缓存上的连续回合结构选择、地面求交和有界时刻修正。"""
import argparse
import copy
from datetime import datetime
import itertools
import math
import os
from pathlib import Path
import shutil

import joblib
import numpy as np
from scipy.ndimage import median_filter
from scipy.optimize import least_squares, minimize_scalar

if __package__:
    from . import rally_linkage_v3 as v3, rally_linkage_v3_report as diagnosis
else:
    import rally_linkage_v3 as v3
    import rally_linkage_v3_report as diagnosis

base, read, write = v3.base, v3.read, v3.write
PROTOCOL = 'vnl_rally_human_linkage_v4'
STRUCT, FULL, BASE = 'v4_structure_only', 'v4_full', 'v3_tight'


def prepare(root):
    if (root/'plan.json').exists():
        raise ValueError('配置已冻结')
    archive = Path(os.environ['VOLLEY_DATA_ROOT'])/'Archived/eval/20261203_ball_interaction_rally_linkage_v3'
    root.mkdir(exist_ok=True, parents=True)
    (root/'v3').symlink_to(archive)
    for name in ['annotations.json', 'inference-plan.json', 'calibration.json']:
        shutil.copyfile(archive/name, root/name)
    for c in read(root/'inference-plan.json')['clips']:
        folder = root/'clips'/c['id']
        folder.mkdir(parents=True, exist_ok=True)
        for name in ['input.mp4', 'pose', 'projection.json', 'tracks.txt', 'candidates.json']:
            (folder/name).symlink_to((archive/'clips'/c['id']/name).resolve(strict=True))
    old = read(archive/'plan.json')
    plan = {k:old[k] for k in ['physical','camera','fit','pose','degradation','diagnosis','limitations','fallback_height_m']}
    plan.update(protocol=PROTOCOL, baseline=str(archive), variants=[STRUCT,FULL], default_variant=FULL,
                frozen_at=datetime.now().astimezone().isoformat(), quality_approved=False)
    plan['pose']['ground'] = '髋部距全身最低顶点高度与全身跨度联合判定；有起落标注优先使用稳定两端接地插值。'
    plan['protocol_revision']=2
    plan['low_pose'] = dict(hip_max_m=.60, span_max_m=1.35, reach_m=1.10,
                            heights_m=[.15,.85], wrist_height_sigma_m=.12, ray_sigma_px=4.,
                            height_step_m=.05, flight_sigma_px=16., ray_slack_px=1.)
    plan['floor'] = dict(z_m=.105, window_frames=3., time_sigma_frames=2., pixel_sigma=4.,
                         rebound_window=16, rebound_min_samples=3, minimum_fit_samples=3, rebound_sigma_px=4.,
                         rebound_min_vertical_turn_px_frame=2.)
    plan['net'] = dict(x_m=9., y_range_m=[-.5,9.5], heights_m={'女排':2.24,'男排':2.43},
                       penetration_tolerance_m=.05, touch_z_offsets_m=[-.15,1.25],
                       min_segment_rmse_px=15., post_bias_px=8., min_post_frames=2,
                       playable_y_m=[0.,9.], edge_margin_m=.03, tape_z_above_m=.25,
                       tape_y_shift_m=.8, block_y_shift_m=1.6, tape_y_sigma_m=.20,
                       tape_z_sigma_m=.15, tape_z_center_above_m=.06, block_ground_distance_m=1.8,
                       sparse_frame_radius=4, local_ray_window=6, max_ray_rmse_px=20.,
                       min_gain_px=4., max_side_rmse_px=26., min_serve_impulse_fraction=.22,
                       min_samples_per_side=2, contact_ray_max_gap_frames=16, min_split_sse_gain_fraction=.25)
    plan['select'] = dict(weak_cost_px2=1200., nearby_hand_cost_factor=.8, split_cost_px2=1800., penetration_scale_px2=320., penetration_scale_m=1.,
                          degraded_cost_px2=1200., nearby_hand_px=22., hand_window_frames=2,
                          offsets=[0,-1,1,-2,2], time_cost_px2=32., interpolation_gap_frames=6,
                          timing_sweeps=2, endpoint_exclusion_frames=2, tight_wrist_px=12., tight_time_cost_px2=64.,
                          tight_max_dt=1, timing_gain_px=1., tight_gain_px=2., max_side_loss_px=2.)
    plan['training'] = '结构与时刻以原事件覆盖内清洁偶数帧计分；偏移腕点用偶数帧球观测或两侧插值。独立奇数留出；另锁定v3原留出集合。'
    write(root/'plan.json', plan)


def is_low_pose(hip, span, cfg):
    return hip <= cfg['hip_max_m'] and span <= cfg['span_max_m']


def grounding(root, c, data, rotations, plan, ann):
    """复用已对齐的关节和关键点，按原始顶点重算支撑，不继承 v3 姿态触发区间。"""
    cid = c['id']
    audit = read(root/'v3/clips'/cid/'grounding-audit.json')
    records = {(r['frame'],r['id']):r for r in audit['records']}
    index = {(r['segment_id'],r['local_frame']):r for r in records.values()}
    mesh = joblib.load(root/'clips'/cid/'pose'/cid/'wham_output.pkl')
    for sid, body in mesh.items():
        sequence = []
        for i,k in enumerate(body['frame_ids']):
            r = index.get((sid,int(k)))
            if r is None:
                continue
            f = r['frame']
            verts, rot = body['verts'][i], rotations[f]
            heights = verts @ rot[:,2]
            hip = r['hip_height_relative_m'] - heights.min()
            span = np.ptp(heights)
            low = bool(is_low_pose(hip,span,plan['low_pose']))
            support,uv,source,_ = v3.support_point(verts,rot,r['bbox'][3],low)
            xy = v3.homography_points(np.linalg.inv(data['frames'][f]['h_world_image_960']),[uv])[0]
            r.update(hip_above_mesh_min_m=float(hip), mesh_span_m=float(span), low_pose_support=low,
                     source=source, xy_raw=xy.tolist(), z=0., support_uv=uv.tolist(),
                     support_world_relative=(support@rot).tolist())
            sequence.append(r)
        for run in np.split(np.arange(len(sequence)), np.flatnonzero(np.diff([r['frame'] for r in sequence])!=1)+1):
            if len(run):
                smoothed = median_filter([sequence[j]['xy_raw'] for j in run],size=(3,1),mode='nearest')
                for j,xy in zip(run,smoothed):
                    sequence[j]['xy']=xy.tolist()
    for e in ann['events']:
        if not e.get('jump'):
            continue
        a,b = e['jump']
        mid = e['mot_id']
        anchors, sources = [], []
        for t,fs in [(a,range(a-2,a+1)),(b,range(b,b+3))]:
            rows = [records[f,mid] for f in fs if (f,mid) in records]
            if rows:
                times = np.array([r['frame']-t for r in rows])
                anchors.append(np.linalg.lstsq(np.c_[np.ones(len(rows)),times],[r['xy_raw'] for r in rows],rcond=None)[0][0])
                sources.append('wham')
            else:
                anchors.append(np.array(base.player_at(data,t,mid)['corrected']))
                sources.append('bbox')
        for f in range(a,b+1):
            if (f,mid) in records:
                u = (f-a)/(b-a)
                records[f,mid].update(xy=((1-u)*anchors[0]+u*anchors[1]).tolist(),
                    z=.5*9.81*(f-a)*(b-f)/c['fps']**2, low_pose_support=False,
                    source='wham_jump_ground_anchor_interpolation' if 'bbox' not in sources else 'jump_bbox_fallback_missing_wham')
    players = []
    for f in range(data['valid_frames'][0],data['valid_frames'][1]+1):
        row=[]
        for p in data['frames'][f]['players']:
            r=records.get((f,p['id']))
            row.append(dict(id=p['id'],bbox=p['bbox'],xy=r['xy'] if r else p['corrected'],
                            z=r['z'] if r else 0.,source=r['source'] if r else 'bbox_fallback_missing_wham'))
        players.append(dict(frame=f,players=row))
    write(root/'clips'/cid/'players.json',players)
    return records


def reachable_ray_point(camera,uv,xy,z,reach):
    """固定高度射线若超过伸臂半径，沿可达圆周寻找像面误差最小的位置。"""
    ray=base.at_height(camera,uv,z)
    delta=ray[:2]-xy
    if np.linalg.norm(delta)<=reach:
        return ray
    def point(angle):
        return np.r_[xy+reach*np.array([np.cos(angle),np.sin(angle)]),z]
    def error(angle):
        return np.linalg.norm(base.project(camera,point(angle))[0]-uv)
    angles=np.linspace(-np.pi,np.pi,25)[:-1]
    near=angles[np.argmin([error(t) for t in angles])]
    step=2*np.pi/len(angles)
    return point(minimize_scalar(error,bounds=(near-step,near+step),method='bounded').x)


def low_anchor(camera, uv, xy, wrist, cfg):
    xy,wrist=np.asarray(xy),np.asarray(wrist)
    def point(z):
        return reachable_ray_point(camera,uv,xy,z,cfg['reach_m'])
    def objective(z):
        pix=np.linalg.norm(base.project(camera,point(z))[0]-uv)
        return (pix/cfg['ray_sigma_px'])**2+((z-wrist[2])/cfg['wrist_height_sigma_m'])**2
    lo,hi=cfg['heights_m']
    opt=minimize_scalar(objective,bounds=(lo,hi),method='bounded')
    return point(min([lo,opt.x,hi],key=objective))


def penetration_cost(net,cfg):
    if not net.get('within_width'):
        return 0.
    depth=max(0.,net['net_height_m']-cfg['net']['penetration_tolerance_m']-net['z_net'])
    return cfg['select']['penetration_scale_px2']*(depth/cfg['select']['penetration_scale_m'])**2


def tight_wrist(event,threshold):
    return bool(event.get('pose') and event['pose']['pose_ball_distance_px']<=threshold)


def endpoint(original, records, cams, plan):
    e=v3.make_events({'events':[original]},records,cams,plan)[0]
    f=e['frame']
    r=records.get((f,e['mot_id']))
    if r and r['low_pose_support']:
        ground=np.r_[r['xy'],r['z']]
        raw=(e['pose'] or {}).get('xyz')
        if raw is None:
            raw=(ground+np.mean(np.array(r['joints_relative'])[[9,10]],axis=0)-r['support_world_relative']).tolist()
        p=low_anchor(cams[f],e['uv'],ground[:2],raw,plan['low_pose'])
        e['low_pose']=dict(hip_above_mesh_min_m=r['hip_above_mesh_min_m'],mesh_span_m=r['mesh_span_m'],
                           support_xyz=ground.tolist(),support_uv=r['support_uv'],raw_wrist_xyz=raw,
                           final_xyz=p.tolist(),shift_from_wrist_m=float(np.linalg.norm(p-raw)))
        e['flags'].extend(['low_pose_support','low_pose_deweighted_wrist'])
        e['prior_xyz']=p.tolist()
    elif e['pose']:
        p=v3.bounded_human_fit(e,cams[f],plan['fit'],'tight_human')
    else:
        p=np.array(e['prior_xyz'])
        if e['weak_ground_xyz']:
            # 拒止双腕后只用动作高度范围、身体可达半径和本帧像素。
            bound=plan['fit']['weak_ground_reach_m']/np.sqrt(2)
            lo=np.r_[p[:2]-bound,e['height_bounds'][0]]
            hi=np.r_[p[:2]+bound,e['height_bounds'][1]]
            def residual(x):
                return np.r_[(base.project(cams[f],x)[0]-e['uv'])/plan['fit']['endpoint_sigma_px'],
                             (x-p)/e['sigma']]
            p=least_squares(residual,np.clip(p,lo,hi),bounds=(lo,hi)).x
    e['xyz']=p.tolist()
    return e


def isolated(observations, event_frames, cams, fps, cfg):
    """v3 两侧射线跳跃与孤立三帧创新峰；独立运行训练子集和全量诊断。"""
    fs=sorted(observations)
    pairs={}
    for a,b in zip(fs,fs[1:]):
        gap=diagnosis.ray_gap(cams[a],observations[a],cams[b],observations[b],cfg['max_physical_height_m'])
        margins=[]
        for f in [a,b]:
            for z in [0,cfg['max_physical_height_m']]:
                p=base.at_height(cams[f],observations[f],z)
                for d in [[1,0],[-1,0],[0,1],[0,-1]]:
                    margins.append(np.linalg.norm(base.at_height(cams[f],observations[f]+np.array(d)*cfg['pixel_margin_px'],z)-p))
        margin=2*max(margins)
        pairs[a,b]=(gap>cfg['max_speed_m_s']*(b-a)/fps+margin,margin)
    suspects={}
    for a,f,b in zip(fs,fs[1:],fs[2:]):
        left,ml=pairs[a,f]
        right,mr=pairs[f,b]
        if left and right:
            bridge=diagnosis.ray_gap(cams[a],observations[a],cams[b],observations[b])
            if bridge<=cfg['max_speed_m_s']*(b-a)/fps+max(ml,mr):
                suspects[f]=dict(method='ray_gap',innovation_px=0.,bridge_m=bridge)
        if left or right or max(f-a,b-f)>2 or not event_frames[0]<=f<=event_frames[-1] or any(a-2<=k<=b+2 for k in event_frames):
            continue
        uvs=np.array([observations[k] for k in [a,f,b]])
        innovation=np.linalg.norm(uvs[1]-(uvs[0]*(b-f)+uvs[2]*(f-a))/(b-a))
        if innovation>2*cfg['pixel_margin_px']:
            proof=diagnosis.physical_triplet([cams[k] for k in [a,f,b]],uvs,[a,f,b],fps,cfg['pixel_margin_px'],cfg['max_physical_height_m'])
            if proof['infeasible']:
                suspects[f]=dict(method='physical_triplet',innovation_px=float(innovation),proof=proof)
    return {f:s for f,s in suspects.items() if all(s['innovation_px']>1.5*t['innovation_px'] for k,t in suspects.items() if 0<abs(k-f)<=2)}


def train_pixel(f, train, gap):
    if f in train:
        return train[f], [f]
    left=max((k for k in train if k<f),default=None)
    right=min((k for k in train if k>f),default=None)
    if left is None or right is None or right-left>gap:
        return None,[]
    return (np.asarray(train[left])*(right-f)+np.asarray(train[right])*(f-left))/(right-left),[left,right]


def nearest_hand(e,records,train,plan):
    cfg=plan['select']
    best=None
    for (f,mid),r in records.items():
        if abs(f-e['frame'])>cfg['hand_window_frames']:
            continue
        uv,source=train_pixel(f,train,cfg['interpolation_gap_frames'])
        if f==e['frame']:
            uv,source=e['uv'],[e['frame']]
        if uv is None:
            continue
        for k in [9,10]:
            x,y,conf=r['keypoints'][k]
            if conf<=plan['pose']['confidence_threshold']:
                continue
            dist=float(np.linalg.norm(np.array([x,y])/2-uv))
            if best is None or dist<best['distance_px']:
                best=dict(frame=f,mot_id=mid,wrist=k,distance_px=dist,ball_source_frames=source)
    return dict(nearest_hand=best,has_nearby_player_hand=bool(best and best['distance_px']<=cfg['nearby_hand_px']))


def net_height(clip, cfg):
    matches=[h for token,h in cfg['heights_m'].items() if token in clip['title']]
    if len(matches)!=1:
        raise ValueError('比赛元信息无法唯一确定网高')
    return matches[0]


def crossing(times,positions,start,fps,cfg,height):
    times,positions=np.asarray(times),np.asarray(positions)
    x=positions[:,0]-cfg['x_m']
    if min(x)>1e-8 or max(x)<-1e-8 or np.ptp(x)<1e-8:
        return dict(crosses_plane=False)
    order=np.argsort(x)
    tm=float(np.interp(0,x[order],times[order]))
    y,z=[float(np.interp(tm,times,positions[:,i])) for i in [1,2]]
    inside=cfg['y_range_m'][0]<=y<=cfg['y_range_m'][1]
    return dict(crosses_plane=True,t_net_s=tm,frame_net=start+tm*fps,y_net=y,z_net=z,within_width=inside,
                net_height_m=height,net_penetration=bool(inside and z<height-cfg['penetration_tolerance_m']))


def image_branch(fs, cams, train, frame, z):
    """以地面单应性稳定短窗，拟合像平面二阶曲线。"""
    uv=[base.project(cams[frame],base.at_height(cams[f],train[f],z))[0] for f in fs]
    return np.polynomial.polynomial.polyfit(np.array(fs)-frame,uv,2)


def bounce_branches(before,frame,cams,train,cfg):
    before=[f for f in before if frame-f<=cfg['rebound_window']]
    after=sorted(f for f in train if frame+cfg['window_frames']<f<=frame+cfg['rebound_window'])
    if min(len(before),len(after))<cfg['rebound_min_samples']:
        return before,after,None,None,'insufficient_observations'
    pre,post=[image_branch(fs,cams,train,frame,cfg['z_m']) for fs in [before,after]]
    if pre[1,1]<=0 or post[1,1]>=0 or pre[1,1]-post[1,1]<cfg['rebound_min_vertical_turn_px_frame']:
        return before,after,None,None,'no_resolved_image_reversal'
    return before,after,pre,post,'projected_branches_crosscheck'


def fit_floor(a,b,cams,train,fps,plan):
    """以地面上的 xy 与着地时间参数化三维初速，所有拟合残差来自落地前空中观测。"""
    cfg=plan['floor']
    at,bt=a['frame'],b['original_frame']
    window=cfg['window_frames']
    fs=sorted(f for f in train if at<f<bt-window)
    z=cfg['z_m']
    naive=base.at_height(cams[bt],b['uv'],z)
    if len(fs)<cfg['minimum_fit_samples']:
        raise ValueError('地面交点缺少独立空中训练观测')
    physical=plan['physical']
    _,post_frames,_,post,_=bounce_branches(fs,bt,cams,train,cfg)
    def flight(q):
        return base.shooting_flight(a['xyz'],[*q[:2],z],(q[2]-at)/fps,fps,physical)
    def residual(q):
        fl=flight(q)
        pts=fl.at((np.array(fs)-at)/fps)
        air=np.ravel([base.project(cams[f],p)[0]-train[f] for f,p in zip(fs,pts)])/cfg['pixel_sigma']
        # 有可辨下落/反弹反转时，同时要求地面交点接近反弹支线的反向延拓。
        bounce=[]
        if post is not None:
            pixel=np.polynomial.polynomial.polyval(q[2]-bt,post)
            bounce=(base.project(cams[bt],[*q[:2],z])[0]-pixel)/cfg['rebound_sigma_px']
        return np.r_[air,bounce,(q[2]-bt)/cfg['time_sigma_frames']]
    opt=least_squares(residual,[*naive[:2],bt],bounds=([-np.inf,-np.inf,max(at+1,bt-window)],[np.inf,np.inf,bt+window]))
    if not opt.success:
        raise ValueError(opt.message)
    fl=flight(opt.x)
    if fl.positions[-2,2]<=z:
        raise ValueError('末端非下降穿越')
    t=at+fl.times[-1]*fps
    point=fl.positions[-1].copy()
    point[2]=z
    audit=dict(floor_naive_xy=naive[:2].tolist(),floor_intersection_xy=point[:2].tolist(),
               floor_shift_m=float(np.linalg.norm(point[:2]-naive[:2])),floor_time_offset_frames=t-bt,
               t_land_frame=t,t_land_s=(t-at)/fps,fit_frames=fs,velocity0_m_s=fl.velocity0.tolist(),
               rebound_constraint_frames=post_frames if post is not None else [],
               rms_train_px=float(np.sqrt(np.mean(np.sum((residual(opt.x)[:2*len(fs)].reshape(-1,2)*cfg['pixel_sigma'])**2,axis=1)))),
               search_bound_hit=bool(abs(abs(t-bt)-window)<.01))
    naive_flight=base.shooting_flight(a['xyz'],naive,(bt-at)/fps,fps,physical)
    naive_pixels=[base.project(cams[f],p)[0] for f,p in zip(fs,naive_flight.at((np.array(fs)-at)/fps))]
    audit['naive_rms_same_train_px']=base.stats(naive_pixels,[train[f] for f in fs])['rmse_px']
    return fl,point,audit


def rebound_check(b,audit,cams,train,plan):
    """短窗内两侧独立像平面曲线的最近交会，再按地面反投，报告与物理解的差。"""
    cfg=plan['floor']
    t=b['original_frame']
    before,after,pre,post,status=bounce_branches(audit['fit_frames'],t,cams,train,cfg)
    if post is None:
        return dict(status=status,before=before,after=after)
    val=np.polynomial.polynomial.polyval
    dt=minimize_scalar(lambda h:np.linalg.norm(val(h,pre)-val(h,post)),bounds=(-cfg['window_frames'],cfg['window_frames']),method='bounded').x
    uv=(val(dt,pre)+val(dt,post))/2
    xy=base.at_height(cams[t],uv,cfg['z_m'])[:2]
    return dict(status='projected_branches_crosscheck',before=before,after=after,frame=t+dt,xy=xy.tolist(),
                branch_gap_px=float(np.linalg.norm(val(dt,pre)-val(dt,post))),delta_xy_m=float(np.linalg.norm(xy-audit['floor_intersection_xy'])),
                delta_frames=t+dt-audit['t_land_frame'])


class Selector:
    """候选共享同一训练集合。缓存的键只含决定一段物理边界的量。"""
    def __init__(self, clip, cams, records, train, fit_frames, plan):
        self.clip,self.cams,self.records,self.train,self.plan=clip,cams,records,train,plan
        if any(f%2 for f in train):
            raise ValueError('候选优选器只接收偶数训练球点')
        self.fit_frames=sorted(set(fit_frames)&train.keys())
        self.fps=clip['fps']
        self.height=net_height(clip,plan['net'])
        self.cache={}
        self.weak_cost={}
        self.log=[]

    def segment(self,a,b):
        key=(a['frame'],tuple(a['xyz']),b['frame'],tuple(b['xyz']),b['kind'])
        if key in self.cache:
            return self.cache[key]
        start,end=a['frame'],b['frame']
        floor=None
        fl=None
        reason=None
        raw=None
        if b['kind']=='floor':
            try:
                fl,p,floor=fit_floor(a,b,self.cams,self.train,self.fps,self.plan)
                end=int(math.ceil(floor['t_land_frame']-1e-8))
            except ValueError as exc:
                # 不得把原始单帧反投伪装成着地解。无证据候选不能获选。
                raise ValueError(f'落地段不可解 {exc}') from exc
        elif end-start<=self.plan['degradation']['short_frames']:
            reason='short_net_degraded'
        else:
            try:
                fl=base.shooting_flight(a['xyz'],b['xyz'],(end-start)/self.fps,self.fps,self.plan['physical'])
            except ValueError as exc:
                reason='solver_failure_degraded: '+str(exc)
        if fl is not None:
            raw=float(np.linalg.norm(fl.velocity0))
            peak=max(raw,float(np.max(np.linalg.norm(np.diff(fl.positions,axis=0)/np.diff(fl.times)[:,None],axis=1))))
            if peak>self.plan['degradation']['max_speed_m_s']:
                reason='speed_limit_degraded'
        else:
            peak=None
        fs=list(range(start,end+1))
        times=(np.array(fs)-start)/self.fps
        if floor:
            times[-1]=fl.times[-1]
        if reason:
            positions=np.linspace(a['xyz'],floor['floor_intersection_xy']+[self.plan['floor']['z_m']] if floor else b['xyz'],len(fs))
            trajectory,ts=positions,times
        else:
            positions=fl.at(times)
            positions[0]=a['xyz']
            positions[-1]=floor['floor_intersection_xy']+[self.plan['floor']['z_m']] if floor else b['xyz']
            trajectory,ts=fl.positions,fl.times
        net=crossing(ts,trajectory,start,self.fps,self.plan['net'],self.height)
        matrices=np.array([self.cams[f] for f in fs])
        q=np.einsum('ijk,ik->ij',matrices,np.c_[positions,np.ones(len(fs))])
        uv=q[:,:2]/q[:,2:]
        fit=[f for f in self.fit_frames if start<=f<end]
        errors=np.array([uv[f-start]-self.train[f] for f in fit]).reshape(-1,2)
        sse=float(np.sum(errors**2))
        net['penalty_px2']=penetration_cost(net,self.plan)
        cost=sse+net['penalty_px2']
        if reason:
            cost+=self.plan['select']['degraded_cost_px2']
        seg=dict(frames=fs,xyz=positions.tolist(),uv=uv.tolist(),sample_frame_last=float(start+times[-1]*self.fps),
                 speed0_m_s=None if reason else raw,peak_speed_m_s=None if reason else peak,raw_solver_speed_m_s=raw,
                 degradation=reason,velocity_status='degraded_not_physical' if reason else 'physical',
                 flags=([reason] if reason else [])+(['net_penetration'] if net.get('net_penetration') else []),
                 net=net,floor=floor,train_frames=fit,train_sse_px2=sse,cost=cost)
        self.cache[key]=seg
        return seg

    def score(self,events):
        cfg=self.plan['select']
        segs=[self.segment(a,b) for a,b in zip(events,events[1:])]
        if sum(len(s['train_frames']) for s in segs)!=len(self.fit_frames):
            raise ValueError('训练集合覆盖发生变化')
        weak_cost=sum(self.weak_cost.get(e['id'],cfg['weak_cost_px2']) for e in events[1:-1]
                      if not e['pose'] and e['kind']!='inferred_net_touch')
        inserted=sum(e['kind']=='inferred_net_touch' for e in events)
        time=sum(abs(e['frame']-e['original_frame'])*(cfg['time_cost_px2']+
                 (cfg['tight_time_cost_px2'] if e.get('original_tight_wrist') else 0.)) for e in events)
        return sum(s['cost'] for s in segs)+weak_cost+inserted*cfg['split_cost_px2']+time

    def deletion(self,events):
        weak=[e for e in events[1:-1] if not e['pose'] and e['kind']!='floor']
        evidence={e['id']:nearest_hand(e,self.records,self.train,self.plan) for e in weak}
        cfg=self.plan['select']
        self.weak_cost={eid:cfg['weak_cost_px2']*(cfg['nearby_hand_cost_factor'] if ev['has_nearby_player_hand'] else 1.)
                        for eid,ev in evidence.items()}
        choices=[]
        for mask in itertools.product([False,True],repeat=len(weak)):
            dropped=[e['id'] for e,drop in zip(weak,mask) if drop]
            seq=[e for e in events if e['id'] not in dropped]
            try:
                score=self.score(seq)
            except ValueError as exc:
                choices.append(dict(dropped=dropped,score=None,reason=str(exc)))
                continue
            choices.append(dict(dropped=dropped,score=score))
        best=min((r for r in choices if r['score'] is not None),key=lambda r:r['score'])
        for e in weak:
            self.log.append(dict(action='keep_drop',event=e['id'],frame=e['frame'],**evidence[e['id']],
                                 decision='drop' if e['id'] in best['dropped'] else 'keep',
                                 retained_penalty_px2=self.weak_cost[e['id']],alternatives=choices,selected_score=best['score']))
        return [e for e in events if e['id'] not in best['dropped']]

    def refine_low(self,seq,i):
        e=seq[i]
        if not e.get('low_pose'):
            return
        cfg=self.plan['low_pose']
        info=e['low_pose']
        ground=np.array(info['support_xyz'][:2])
        wrist_z=info['raw_wrist_xyz'][2]
        lo,hi=cfg['heights_m']
        zs=np.unique(np.r_[np.arange(lo,hi,cfg['height_step_m']),hi,np.clip(wrist_z,lo,hi),e['xyz'][2]])
        trials=[]
        for z in zs:
            p=reachable_ray_point(self.cams[e['frame']],e['uv'],ground,z,cfg['reach_m'])
            pix=float(np.linalg.norm(base.project(self.cams[e['frame']],p)[0]-e['uv']))
            node={**e,'xyz':p.tolist()}
            sides=[]
            if i:
                sides.append(self.segment(seq[i-1],node))
            if i+1<len(seq):
                sides.append(self.segment(node,seq[i+1]))
            loss=sum(s['train_sse_px2']/len(s['train_frames']) for s in sides if s['train_frames'])
            score=(pix/cfg['ray_sigma_px'])**2+((z-wrist_z)/cfg['wrist_height_sigma_m'])**2+loss/cfg['flight_sigma_px']**2
            trials.append(dict(xyz=p.tolist(),ray_error_px=pix,score=float(score)))
        limit=min(t['ray_error_px'] for t in trials)+cfg['ray_slack_px']
        best=min((t for t in trials if t['ray_error_px']<=limit),key=lambda t:t['score'])
        e['xyz']=e['prior_xyz']=best['xyz']
        info.update(final_xyz=e['xyz'],height_trials=trials,ray_limit_px=limit,
                    shift_from_wrist_m=float(np.linalg.norm(np.array(e['xyz'])-info['raw_wrist_xyz'])))

    def serve_impulse(self,f,s):
        """在同一相机中比较实测和未切分解在网前、网后的像面速度变化。"""
        cfg=self.plan['net']
        slopes=[]
        for fs in [[k for k in self.train if f-cfg['local_ray_window']<=k<=f],
                   [k for k in self.train if f<=k<=f+cfg['local_ray_window']]]:
            fs=sorted(k for k in fs if s['frames'][0]<k<s['frames'][-1])
            if len(fs)<2:
                return None
            obs=[]
            pred=[]
            for k in fs:
                p=s['xyz'][k-s['frames'][0]]
                observed=base.at_height(self.cams[k],self.train[k],p[2])
                obs.append(base.project(self.cams[f],observed)[0])
                pred.append(base.project(self.cams[f],p)[0])
            design=np.c_[np.array(fs)-f,np.ones(len(fs))]
            slopes.append([np.linalg.lstsq(design,y,rcond=None)[0][0] for y in [obs,pred]])
        left,right=np.asarray(slopes)
        return float(np.linalg.norm((right[0]-left[0])-(right[1]-left[1]))/max(1.,np.linalg.norm(left[0])))

    def insertions(self,events):
        cfg=self.plan['net']
        result=events.copy()
        for a,b in zip(events,events[1:]):
            s=self.segment(a,b)
            net=s['net']
            if not net.get('within_width'):
                continue
            fs=s['train_frames']
            post=[np.array(s['uv'][f-a['frame']])-self.train[f] for f in fs if f>net['frame_net']]
            rmse=math.sqrt(s['train_sse_px2']/len(fs)) if fs else 0.
            bias=float(np.linalg.norm(np.mean(post,axis=0))) if len(post)>=cfg['min_post_frames'] else 0.
            tested=[]
            before=self.score(result)
            entry=dict(action='net_split',between=[a['id'],b['id']],frames=[a['frame'],b['frame']],net=net,
                       unsplit_score=before,unsplit_train_rmse_px=rmse,post_mean_bias_px=bias,trials=tested,decision='uncut')
            self.log.append(entry)
            if rmse<=cfg['min_segment_rmse_px'] or (bias<cfg['post_bias_px'] and not net['net_penetration']):
                entry['reason']='未达到过网残差或系统偏差阈值'
                continue
            best=None
            middle=net['frame_net']
            first,last=math.floor(middle),math.ceil(middle)
            direct=[k for k in self.train if a['frame']<k<b['frame']]
            left_measured=any(first-cfg['local_ray_window']<=k<=first for k in direct)
            if not left_measured:
                # 缺测时未切分解的过网时刻亦不可靠；在同一小窗以实测空中帧比较。
                first-=cfg['sparse_frame_radius']
                last+=cfg['sparse_frame_radius']
            for f in range(first,last+1):
                trial={'frame':f}
                tested.append(trial)
                left=[t for t in fs if t<f]
                right=[t for t in fs if t>=f]
                uv,src=train_pixel(f,self.train,self.plan['select']['interpolation_gap_frames'])
                sparse=uv is None
                local=sorted(k for k in direct if abs(k-f)<=cfg['local_ray_window'])
                trial.update(left_train_frames=left,right_train_frames=right,local_measured_frames=local)
                if (min(f-a['frame'],b['frame']-f)<=2 or len(right)<cfg['min_samples_per_side'] or not local or
                    (len(left)<cfg['min_samples_per_side'] and not (sparse and f-a['frame']<=cfg['contact_ray_max_gap_frames']))):
                    trial['reason']='缺少训练射线、接触端点或两侧物理飞行跨度'
                    continue
                # 拦网证据要求防守方球员在网前，可信手腕贴近实测球像素。
                side=np.sign(b['xyz'][0]-a['xyz'][0])
                hand=None
                for (k,mid),r in self.records.items():
                    if k not in local or abs(k-f)>self.plan['select']['hand_window_frames'] or mid==a['mot_id']:
                        continue
                    if not 0<=side*(r['xy'][0]-cfg['x_m'])<=cfg['block_ground_distance_m']:
                        continue
                    for wrist in (9,10):
                        x,y,conf=r['keypoints'][wrist]
                        distance=np.linalg.norm(np.array([x,y])/2-self.train[k])
                        if conf>self.plan['pose']['confidence_threshold'] and distance<=self.plan['select']['nearby_hand_px'] and (hand is None or distance<hand['distance_px']):
                            hand=dict(frame=k,id=mid,wrist=wrist,distance_px=float(distance))
                bilateral=any(k<f for k in local) and any(k>f for k in local)
                tape=a['kind']=='serve' or hand is None or not bilateral
                dy=cfg['tape_y_shift_m'] if tape else cfg['block_y_shift_m']
                yl=max(cfg['playable_y_m'][0],net['y_net']-dy)
                yh=min(cfg['playable_y_m'][1],net['y_net']+dy)
                zlo=self.height+cfg['touch_z_offsets_m'][0]
                zhi=self.height+(cfg['tape_z_above_m'] if tape else cfg['touch_z_offsets_m'][1])
                trial.update(tape_only=tape,defending_hand=hand,bilateral_measured_rays=bilateral,y_linear=net['y_net'],y_bounds=[yl,yh],z_bounds=[zlo,zhi])
                if yl>=yh:
                    trial['reason']='过网位置超出有效网宽'
                    continue
                if a['kind']=='serve':
                    impulse=self.serve_impulse(f,s)
                    trial['serve_observed_impulse_fraction']=impulse
                    if impulse is None or impulse<cfg['min_serve_impulse_fraction']:
                        trial['reason']='发球两侧训练观测未支持网带偏折'
                        continue
                seed=np.clip([net['y_net'],self.height],[yl,zlo],[yh,zhi])
                node=dict(id=f"net_{a['id']}_{b['id']}",kind='inferred_net_touch',label='推断网口接触',uv=None if sparse else np.asarray(uv).tolist(),
                          uv_source='flight_inferred' if sparse else 'train_ray',ray_frames=local if sparse else src,frame=f,original_frame=f,mot_id=None,pose=None,
                          uncertain=True,wrist_audit=[],flags=['inferred_net_touch'],fallback_reason='网面物理候选，触球人未定',
                          weak_ground_xyz=None, jump=None)
                def residual(yz):
                    node['xyz']=[cfg['x_m'],*map(float,yz)]
                    parts=[]
                    if not sparse:
                        parts.extend((base.project(self.cams[f],node['xyz'])[0]-uv)/self.plan['fit']['endpoint_sigma_px'])
                    # 稀疏侧没有实测切点，用实际观测时刻的射线约束对应飞行段。
                    for start,end in [(a,node),(node,b)]:
                        seg=self.segment(start,end)
                        used=set(seg['train_frames'])|{k for k in local if start['frame']<=k<end['frame']}
                        for t in sorted(used):
                            sigma=self.plan['fit']['endpoint_sigma_px'] if t in local else self.plan['fit']['internal_sigma_px']
                            parts.extend((np.array(seg['uv'][t-start['frame']])-self.train[t])/sigma)
                    if tape:
                        lateral=yz[0]-net['y_net']
                        # 网带接触缺乏主动侧向冲量；以球直径为尺度，越接近横移极限代价越高。
                        fraction=min(abs(lateral)/dy,1.-1e-8)
                        parts.extend([lateral/(cfg['tape_y_sigma_m']*np.sqrt(1.-fraction**2)),
                                      (yz[1]-self.height-cfg['tape_z_center_above_m'])/cfg['tape_z_sigma_m']])
                    return np.ravel(parts)
                opt=least_squares(residual,seed,bounds=([yl,zlo],[yh,zhi]),max_nfev=self.plan['fit']['max_nfev'])
                residual(opt.x)
                node['prior_xyz']=node['xyz'].copy()
                seq=result.copy()
                seq.insert(seq.index(a)+1,node)
                score=self.score(seq)
                segs=[self.segment(a,node),self.segment(node,b)]
                gain=1-sum(t['train_sse_px2'] for t in segs)/max(1e-10,s['train_sse_px2'])
                after=math.sqrt(sum(t['train_sse_px2'] for t in segs)/len(fs))
                projected=base.project(self.cams[f],node['xyz'])[0]
                if sparse:
                    node['uv']=projected.tolist()
                ray_errors=[]
                for k in local:
                    piece=segs[0] if k<f else segs[1]
                    ray_errors.append(float(np.linalg.norm(np.array(piece['uv'][k-piece['frames'][0]])-self.train[k])))
                ray_rmse=float(np.sqrt(np.mean(np.square(ray_errors))))
                ray_sides=[float(np.sqrt(np.mean(np.square([e for k,e in zip(local,ray_errors) if sign*(k-f)>0]))))
                           if any(sign*(k-f)>0 for k in local) else None for sign in (-1,1)]
                side_rmse=[math.sqrt(t['train_sse_px2']/len(t['train_frames'])) if t['train_frames'] else None for t in segs]
                # 无段内样本的一侧只可由原触球端点校验，以独立字段披露。
                start_error=float(np.linalg.norm(base.project(self.cams[a['frame']],a['xyz'])[0]-a['uv']))
                side_ok=all((err if err is not None else start_error)<=cfg['max_side_rmse_px'] for err in side_rmse)
                near_edge=min(node['xyz'][1]-yl,yh-node['xyz'][1])<cfg['edge_margin_m']
                angle_error=None if sparse else float(np.linalg.norm(projected-uv))
                criteria=dict(solver=bool(opt.success),interior_y=not near_edge,side_fit=side_ok,
                              measured_rays=ray_rmse<=cfg['max_ray_rmse_px'],
                              block_rays=tape or all(e is not None and e<=cfg['max_ray_rmse_px'] for e in ray_sides),
                              contact_ray=angle_error is None or angle_error<=cfg['max_ray_rmse_px'],
                              physical=all(not t['degradation'] for t in segs),
                              absolute_gain=rmse-after>=cfg['min_gain_px'],
                              relative_gain=gain>=cfg['min_split_sse_gain_fraction'],total_score=score<before)
                ok=all(criteria.values())
                node.update(tape_only=tape,y_bounds=[yl,yh],z_bounds=[zlo,zhi],defending_hand=hand)
                if sparse:
                    node['endpoint_reprojection_frame']=min(local,key=lambda k:abs(k-f))
                trial.update(xyz=node['xyz'],score=score,sse_gain_fraction=gain,train_rmse_after_px=after,
                             criteria={k:bool(v) for k,v in criteria.items()},ray_sides_rmse_px=ray_sides,
                             train_gain_px=rmse-after,side_rmse_px=side_rmse,start_anchor_error_px=start_error,
                             local_ray_rmse_px=ray_rmse,speeds_m_s=[t['speed0_m_s'] for t in segs],
                             admissible=bool(ok),ray_frames=node['ray_frames'],ray_residual_px=angle_error,
                             y_bound_hit=bool(near_edge),z_bound_hit=bool(min(node['xyz'][2]-zlo,zhi-node['xyz'][2])<.001))
                if ok and (best is None or score<best[0]):
                    best=score,seq,node
            if best:
                result=best[1]
                entry.update(decision='insert',selected_score=best[0],node=best[2])
        return result

    def timing(self,events):
        cfg=self.plan['select']
        result=copy.deepcopy(events)
        originals={e['id']:e for e in events}
        for sweep in range(cfg['timing_sweeps']):
            changes=0
            for i,e in enumerate(result):
                if e['mot_id'] is None:
                    continue
                before=self.score(result)
                best=(before,e)
                trials=[]
                for dt in cfg['offsets']:
                    f=e['original_frame']+dt
                    trial=dict(dt=dt,frame=f)
                    trials.append(trial)
                    if f==e['frame']:
                        trial.update(score=before,reason='当前候选')
                        continue
                    if originals[e['id']]['original_tight_wrist'] and abs(dt)>cfg['tight_max_dt']:
                        trial['reason']='原腕点紧贴球，超出可信时窗'
                        continue
                    if f not in self.cams or (i and f<=result[i-1]['frame']) or (i+1<len(result) and f>=result[i+1]['frame']):
                        trial['reason']='超出时序边界'
                        continue
                    if dt==0:
                        candidate=originals[e['id']]
                        src=[]
                    else:
                        uv,src=train_pixel(f,self.train,cfg['interpolation_gap_frames'])
                        if uv is None or (f,e['mot_id']) not in self.records:
                            trial['reason']='缺少训练球点或该球员同帧 WHAM'
                            continue
                        original={**originals[e['id']],'frame':f,'uv':np.asarray(uv).tolist(),'uv_source':'train_ray'}
                        original.pop('low_pose',None)
                        candidate=endpoint(original,self.records,self.cams,self.plan)
                    row=self.records.get((f,e['mot_id']))
                    trial.update(ray_frames=src,wrist_audit=candidate['wrist_audit'],xyz=candidate['xyz'],
                                 ground=row['xy'] if row else None,low_pose=candidate.get('low_pose'))
                    if e['pose'] and not candidate['pose']:
                        trial['reason']='原可信人体在偏移帧被门控拒止'
                        continue
                    seq=result.copy()
                    seq[i]=candidate
                    if dt and originals[e['id']]['original_tight_wrist'] and (src!=[f] or not tight_wrist(candidate,cfg['tight_wrist_px'])):
                        trial['reason']='偏移帧缺少与原腕点同等可信的直接训练球点'
                        continue
                    if dt and candidate.get('low_pose'):
                        self.refine_low(seq,i)
                        trial['xyz']=candidate['xyz']
                    try:
                        score=self.score(seq)
                    except ValueError as exc:
                        trial['reason']=str(exc)
                        continue
                    trial['score']=score
                    # 在相同的相邻段训练帧上复算纯像素差；不将穿网代价计入增益。
                    edges=range(max(0,i-1),min(len(seq)-1,i+1))
                    prev=[self.segment(result[j],result[j+1]) for j in edges]
                    new=[self.segment(seq[j],seq[j+1]) for j in edges]
                    predicted={f:u for seg in new for f,u in zip(seg['frames'],seg['uv'])}
                    if any(not a['degradation'] and b['degradation'] for a,b in zip(prev,new)):
                        trial['reason']='偏移导致邻段物理解降级'
                        continue
                    losses=[]
                    count=0
                    old_sse=new_sse=0.
                    for seg in prev:
                        frames=seg['train_frames']
                        if not frames:
                            continue
                        delta=sum(np.sum((np.array(predicted[t])-self.train[t])**2) for t in frames)
                        losses.append(math.sqrt(delta/len(frames))-math.sqrt(seg['train_sse_px2']/len(frames)))
                        new_sse+=delta
                        old_sse+=seg['train_sse_px2']
                        count+=len(frames)
                    gain=(math.sqrt(old_sse/count)-math.sqrt(new_sse/count)) if count else 0.
                    trial.update(pure_train_gain_px=gain,side_loss_px=losses)
                    required=cfg['tight_gain_px'] if originals[e['id']]['original_tight_wrist'] else cfg['timing_gain_px']
                    if gain<required or max(losses,default=0.)>cfg['max_side_loss_px']:
                        trial['reason']='相邻段纯训练像素改善不足或一侧显著恶化'
                        continue
                    if score<best[0]-1e-8:
                        best=(score,candidate)
                result[i]=best[1]
                changes+=e['frame']!=result[i]['frame']
                self.log.append(dict(action='timing',event=e['id'],sweep=sweep+1,before=e['frame'],after=result[i]['frame'],
                                     score_before=before,score_after=best[0],trials=trials))
            if not changes:
                break
        return result


def metrics(frames,pred,obs):
    return base.stats([pred[f] for f in frames],[obs[f] for f in frames])


def finalize(engine, events, variant, obs, held, flagged, baseline, camera, valid, warnings):
    events=copy.deepcopy(events)
    segs=[]
    pred={}
    for i,(a,b) in enumerate(zip(events,events[1:])):
        seg=copy.deepcopy(engine.segment(a,b))
        fs=seg['frames']
        if seg['floor']:
            b['frame']=fs[-1]
            b['uv_annotation_frame']=b['original_frame']
            b['xyz']=seg['xyz'][-1]
            info=seg['floor']
            info['rebound']=rebound_check(b,info,engine.cams,engine.train,engine.plan)
            engine.log.append(dict(action='floor_intersection',event=b['id'],**info))
        pred.update(zip(fs,seg['uv']))
        own=[f for f in fs if f%2 and f in obs and fs[0]+2<f<fs[-1]-2]
        repro=[dict(frame=f,model_uv=pred[f],observation_uv=obs[f],residual_px=float(np.linalg.norm(np.array(pred[f])-obs[f]))) for f in fs if f in obs]
        seg.update(index=i,uncertain=bool(a['uncertain'] or b['uncertain']),holdout_frames=own,holdout=metrics(own,pred,obs),
                   train=metrics(seg['train_frames'],pred,obs),reprojection=repro)
        if any(r['residual_px']>15 for r in repro):
            seg['flags'].append('large_reprojection_residual')
        segs.append(seg)
    for e in events:
        delta=np.array(e['xyz'])-e['prior_xyz']
        error=float(np.linalg.norm(base.project(engine.cams[e.get('uv_annotation_frame',e['frame'])],e['xyz'])[0]-e['uv']))
        if e.get('endpoint_reprojection_frame') is not None:
            measured=e['endpoint_reprojection_frame']
            error=float(np.linalg.norm(np.array(pred[measured])-obs[measured]))
        e.update(shift_from_prior_m=float(np.linalg.norm(delta)),shift_xy_m=float(np.linalg.norm(delta[:2])),
                 endpoint_reprojection_px=error,bound_hit=e.get('bound_hit',False))
        if e['kind']=='inferred_net_touch':
            lo,hi=e['z_bounds']
            yl,yh=e['y_bounds']
            e['bound_hit']=bool(min(e['xyz'][2]-lo,hi-e['xyz'][2],e['xyz'][1]-yl,yh-e['xyz'][1])<.001)
        if e.get('low_pose'):
            lo,hi=engine.plan['low_pose']['heights_m']
            reach=np.linalg.norm(np.array(e['xyz'][:2])-e['low_pose']['support_xyz'][:2])
            e['bound_hit']=bool(min(e['xyz'][2]-lo,hi-e['xyz'][2],engine.plan['low_pose']['reach_m']-reach)<.001)
        if e['kind']=='floor':
            e['bound_hit']=segs[-1]['floor']['search_bound_hit']
        if error>15:
            e['flags'].append('large_endpoint_residual')
        if e.get('low_pose'):
            engine.log.append(dict(action='low_pose',event=e['id'],frame=e['frame'],**e['low_pose'],
                                   raw_reprojection_px=float(np.linalg.norm(base.project(engine.cams[e['frame']],e['low_pose']['raw_wrist_xyz'])[0]-e['uv'])),
                                   final_reprojection_px=error,
                                   v3_xyz=next((x['xyz'] for x in baseline['events'] if x['id']==e['id']),None)))
    own=sorted(f for s in segs for f in s['holdout_frames'])
    gaps=[np.linalg.norm(np.array(a['xyz'][-1])-b['xyz'][0]) for a,b in zip(segs,segs[1:])]
    return dict(clip=engine.clip,protocol=PROTOCOL,protocol_revision=engine.plan['protocol_revision'],variant=variant,events=events,segments=segs,
                observations=baseline['observations'],optimizer=dict(success=True,method='弱节点子集穷举，逐段网面试探，有界坐标搜索'),
                camera=camera,valid_frames=valid,warnings=warnings,holdout=metrics(own,pred,obs),
                own_clean_holdout=metrics(sorted(set(own)-flagged),pred,obs),
                common_holdout=dict(frames=held,all=metrics(held,pred,obs),clean=metrics(sorted(set(held)-flagged),pred,obs)),
                summary=dict(events=len(events),segments=len(segs),pose_priors=sum(bool(e['pose']) for e in events),
                             pose_failures=sum(bool(e['mot_id'] and not e['pose']) for e in events),shared_endpoint_max_gap_m=float(max(gaps))))


def run(root):
    plan=read(root/'plan.json')
    ann=read(root/'annotations.json')['clips']
    variants={v:[] for v in [STRUCT,FULL,BASE]}
    logs={}
    for c in read(root/'inference-plan.json')['clips']:
        cid=c['id']
        folder=root/'clips'/cid
        baseline=read(root/'v3/clips'/cid/'result-tight_human.json')
        data=read(folder/'projection.json')
        cams,rots,camdiag=v3.cameras_for(data,plan)
        records=grounding(root,c,data,rots,plan,ann[cid])
        events=[endpoint(dict(e,original_frame=e['frame']),records,cams,plan) for e in ann[cid]['events']]
        frames=[e['frame'] for e in events]
        lo,hi=data['valid_frames']
        obs={o['frame']:[o['best']['x']/2,o['best']['y']/2] for o in read(folder/'candidates.json')
             if o['best'] and lo<=o['frame']<=hi}
        if obs!={o['frame']:o['uv'] for o in baseline['observations']}:
            raise ValueError('当前 WASB 候选与 v3 缓存不同源')
        even={f:v for f,v in obs.items() if f%2==0}
        training_bad=isolated(even,frames,cams,c['fps'],plan['diagnosis'])
        train={f:v for f,v in even.items() if f not in training_bad}
        fit_frames=[f for s in baseline['segments'] for f in s['train_frames']]
        held=sorted(f for s in baseline['segments'] for f in s['holdout_frames'])
        engine=Selector(c,cams,records,train,fit_frames,plan)
        # 共享 v3 的弱高度优化器，只传偶数帧。低姿和人体端点不从该初始化读取。
        init=v3.solve_variant(c,events,cams,train,plan,'tight_human',camdiag,data['valid_frames'],ann[cid]['warnings'])
        if not init['optimizer']['success']:
            raise ValueError(f"弱节点初始化未收敛 {cid} {init['optimizer']}")
        for e,seed in zip(events,init['events']):
            if not e['pose'] and not e.get('low_pose') and e['kind']!='floor':
                e['xyz']=seed['xyz']
                e['bound_hit']=seed['bound_hit']
        for i,e in enumerate(events):
            e['original_tight_wrist']=tight_wrist(e,plan['select']['tight_wrist_px'])
            if e.get('low_pose'):
                engine.refine_low(events,i)
        structure=engine.insertions(engine.deletion(events))
        structural_log=copy.deepcopy(engine.log)
        engine.log=[]
        full=engine.timing(structure)
        timing_log=engine.log
        # 所有选择结束后才读奇数帧像素作诊断和评测。
        all_bad=isolated(obs,frames,cams,c['fps'],plan['diagnosis'])
        write(folder/'isolated.json',dict(train_only=training_bad,all_observations=all_bad))
        logs[cid]={}
        for name,seq,log in [(STRUCT,structure,structural_log),(FULL,full,structural_log+timing_log)]:
            engine.log=copy.deepcopy(log)
            result=finalize(engine,seq,name,obs,held,set(all_bad),baseline,camdiag,data['valid_frames'],ann[cid]['warnings'])
            variants[name].append(result)
            logs[cid][name]=engine.log
            result['optimizer']['initialization']=init['optimizer']
            write(folder/f'result-{name}.json',result)
            print(cid,name,result['common_holdout'],flush=True)
        reference={f:p for s in baseline['segments'] for f,p in zip(s['frames'],s['uv'])}
        baseline.update(variant=BASE,common_holdout=dict(frames=held,all=metrics(held,reference,obs),clean=metrics(sorted(set(held)-set(all_bad)),reference,obs)))
        variants[BASE].append(baseline)
    write(root/'decision_log.json',dict(protocol=PROTOCOL,protocol_revision=plan['protocol_revision'],clips=logs))
    write(root/'results.json',dict(protocol=PROTOCOL,protocol_revision=plan['protocol_revision'],quality_approved=False,default_variant=FULL,variants=variants,clips=variants[FULL]))


def check(root):
    plan=read(root/'plan.json')
    result=read(root/'results.json')
    logs=read(root/'decision_log.json')['clips']
    gate=v3.gate_checks({**result,'variants':{k:result['variants'][k] for k in plan['variants']}})
    checks=gate['checks']
    def add(cid,v,key,ok,value):
        checks.append(dict(clip=cid,variant=v,category=key,passed=bool(ok),value=value))
    import ast
    tree=ast.parse(Path(__file__).read_text())
    add(None,None,'geometry_only_trigger',not any(isinstance(n,ast.Constant) and isinstance(n.value,str) and chr(0x8dea) in n.value for n in ast.walk(tree)),True)
    add(None,None,'annotations_identical',(root/'annotations.json').read_bytes()==(root/'v3/annotations.json').read_bytes(),True)
    for v in plan['variants']:
        for c in result['variants'][v]:
            cid=c['clip']['id']
            log=logs[cid][v]
            old=read(root/'v3/clips'/cid/'result-tight_human.json')
            held=sorted(f for s in old['segments'] for f in s['holdout_frames'])
            add(cid,v,'fixed_holdout',c['common_holdout']['frames']==held and len(held)==c['common_holdout']['all']['n'],len(held))
            for s in c['segments']:
                x=np.array(s['xyz'])[:,0]
                required=min(x)<=plan['net']['x_m']<=max(x) and np.ptp(x)>1e-8
                net=s['net']
                complete=not required or net['crosses_plane'] and all(k in net for k in ['frame_net','z_net','within_width','net_penetration'])
                add(cid,v,'net_audit',complete and (not net.get('net_penetration') or 'net_penetration' in s['flags']),s['frames'][0])
                add(cid,v,'peak_speed',s['degradation'] or s['peak_speed_m_s']<=38,s['peak_speed_m_s'])
                add(cid,v,'train_only',all(f%2==0 and f not in held for f in s['train_frames']),len(s['train_frames']))
            for e in c['events']:
                if e['kind']=='floor':
                    row=next((x for x in log if x['action']=='floor_intersection' and x['event']==e['id']),{})
                    add(cid,v,'floor_intersection',all(k in row for k in ['floor_naive_xy','floor_intersection_xy','floor_shift_m','floor_time_offset_frames','rebound']) and np.allclose(e['xyz'][:2],row['floor_intersection_xy']) and abs(e['xyz'][2]-.105)<1e-7,e['frame'])
                if e.get('low_pose'):
                    reach=np.linalg.norm(np.array(e['xyz'][:2])-e['low_pose']['support_xyz'][:2])
                    add(cid,v,'low_pose_reach',reach<=plan['low_pose']['reach_m']+1e-8 and any(x['action']=='low_pose' and x['event']==e['id'] for x in log),float(reach))
                    add(cid,v,'low_pose_ray',e['endpoint_reprojection_px']<=plan['low_pose']['ray_sigma_px'] and
                        plan['low_pose']['heights_m'][0]<=e['xyz'][2]<=plan['low_pose']['heights_m'][1],e['endpoint_reprojection_px'])
                if e.get('original_tight_wrist') and e['frame']!=e['original_frame']:
                    add(cid,v,'tight_wrist_timing',abs(e['frame']-e['original_frame'])<=plan['select']['tight_max_dt']
                        and e['frame']%2==0 and tight_wrist(e,plan['select']['tight_wrist_px']),e['frame'])
                if v==STRUCT and e['kind'] not in ['floor','inferred_net_touch']:
                    add(cid,v,'fixed_event_time',e['frame']==e['original_frame'],e['frame'])
            struct=next(q for q in result['variants'][STRUCT] if q['clip']['id']==cid)
            selected_splits={x['node']['id'] for x in log if x['action']=='net_split' and x['decision']=='insert'}
            inferred={e['id'] for e in c['events'] if e['kind']=='inferred_net_touch'}
            add(cid,v,'split_log_matches_result',selected_splits==inferred,sorted(inferred))
            # 每个删除或保留候选都须有可比较的两组得分，并与最终节点集合相符。
            selected={e['id'] for e in c['events']}
            for row in log:
                if row['action']=='net_split' and row['decision']=='insert':
                    trial=next(t for t in row['trials'] if t['frame']==row['node']['frame'])
                    add(cid,v,'net_evidence',trial['admissible'] and not trial['y_bound_hit'] and
                        trial['train_gain_px']>=plan['net']['min_gain_px'] and
                        trial['local_ray_rmse_px']<=plan['net']['max_ray_rmse_px'],trial['frame'])
                if row['action']=='keep_drop':
                    sides={row['event'] in t['dropped'] for t in row['alternatives'] if t['score'] is not None}
                    add(cid,v,'weak_candidates',sides=={True,False} and (row['event'] in selected)==(row['decision']=='keep')
                        and row['retained_penalty_px2']>0,row['event'])
                if row['action']=='timing':
                    trials=row['trials']
                    add(cid,v,'timing_candidates',sorted(t['dt'] for t in trials)==sorted(plan['select']['offsets'])
                        and all(f%2==0 for t in trials for f in t.get('ray_frames',[])),row['event'])
            for e in c['events']:
                if e['kind']=='inferred_net_touch':
                    lo,hi=e['z_bounds']
                    yl,yh=e['y_bounds']
                    add(cid,v,'inferred_net_bounds',abs(e['xyz'][0]-plan['net']['x_m'])<1e-8 and lo<=e['xyz'][2]<=hi and yl<e['xyz'][1]<yh,e['xyz'])
            add(cid,v,'structure_preserved',selected=={e['id'] for e in struct['events']},sorted(selected))
            weak={e['id'] for e in old['events'][1:-1] if not e['pose'] and e['kind']!='floor'}
            actions={x['event'] for x in log if x['action']=='keep_drop' and x['alternatives']}
            timing={x['event'] for x in log if x['action']=='timing' and x['trials']}
            required_times={e['id'] for e in c['events'] if e['mot_id'] is not None}
            add(cid,v,'decision_log',weak<=actions and (v!=FULL or required_times==timing),len(log))
    gate['passed']=all(x['passed'] for x in checks)
    gate['counts']=dict(total=len(checks),passed=sum(x['passed'] for x in checks),failed=sum(not x['passed'] for x in checks))
    write(root/'gate_checks.json',gate)
    print(gate['counts'])
    return gate['passed']


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment',type=Path,required=True)
    parser.add_argument('stage',choices=['prepare','run','check','report'])
    args=parser.parse_args()
    root=args.experiment.resolve()
    if args.stage=='check':
        raise SystemExit(0 if check(root) else 1)
    if args.stage=='report':
        if __package__:
            from .rally_linkage_v4_report import report
        else:
            from rally_linkage_v4_report import report
        report(root)
    else:
        {'prepare':prepare,'run':run}[args.stage](root)
