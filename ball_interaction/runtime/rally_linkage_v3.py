"""联动2 v3：只读缓存、统一网格接地、可信人体边界和显式诊断。"""
import argparse
import copy
from datetime import datetime
import os
from pathlib import Path
import shutil
import subprocess
import time
import cv2
import joblib
import numpy as np
from scipy.ndimage import median_filter
from scipy.optimize import least_squares
if __package__:
    from . import rally_linkage as base
else:
    import rally_linkage as base
read, write, project = base.read, base.write, base.project
REPO = base.REPO
FOOT_IDS = [3216, 3387, 6617, 6787]


def project_camera(xyz):
    """与联动1 pose_linkage.project_camera 相同的 WHAM 像素相机。"""
    xyz = np.asarray(xyz)
    if not np.isfinite(xyz).all() or np.any(xyz[..., 2] <= 0):
        raise ValueError('WHAM相机支撑点无效')
    return xyz[..., :2]/xyz[..., 2:]*np.hypot(1920,1080)+[960,540]


def homography_points(h, xy):
    q = np.c_[np.atleast_2d(xy), np.ones(len(np.atleast_2d(xy)))] @ np.asarray(h).T
    return q[:,:2]/q[:,2:]


def support_point(verts, rotation, bbox_height, kneeling=False):
    """最低脚 Soft-Pitch；特殊姿态用全身最低支撑面，保留其相机及相对3D位置。"""
    if kneeling:
        heights = verts @ rotation[:,2]
        ids = np.flatnonzero(heights <= heights.min()+.025)
        camera = verts[ids].mean(axis=0)
        return camera, project_camera(camera)/2, 'wham_lowest_body_support', ids.tolist()
    feet = verts[FOOT_IDS]
    uv = project_camera(feet)/2
    idx = [int(np.argmax(uv[:2,1])), 2+int(np.argmax(uv[2:,1]))]
    y = uv[idx,1]
    weight = np.exp(20*(y-y.max())/max(bbox_height,1)); weight /= weight.sum()
    camera = np.sum(feet[idx]*weight[:,None],axis=0)
    return camera, project_camera(camera)/2, 'wham_soft_pitch_feet', [FOOT_IDS[i] for i in idx]


def cameras_for(data, plan):
    lo,hi=data['valid_frames'];center=plan['camera']['principal_point']
    raw=np.array([base.focal_from_h(data['frames'][f]['h_world_image_960'],center) or np.nan for f in range(lo,hi+1)])
    good=np.isfinite(raw)&(raw>0)
    if not good.any():raise ValueError('无有效相机焦距')
    focals=median_filter(np.interp(np.arange(len(raw)),np.flatnonzero(good),raw[good]),size=31,mode='nearest')
    cameras={};rotations={};diags=[]
    for f,fl in zip(range(lo,hi+1),focals):
        cameras[f],diag=base.camera_from_h(data['frames'][f]['h_world_image_960'],fl,center)
        rotations[f]=base.camera_rotation(cameras[f],fl,center);diags.append(diag)
    return cameras,rotations,{'focal_px_range':[float(focals.min()),float(focals.max())], 'max_ground_fit_rmse_px':max(x['ground_fit_rmse_px'] for x in diags)}


def prepare(root):
    if (root/'plan.json').exists():raise ValueError('配置已冻结，请使用现有运行入口')
    archive=Path(os.environ['VOLLEY_DATA_ROOT'])/'Archived/eval'
    old=archive/'20261202_ball_interaction_rally_linkage'
    root.mkdir(parents=True,exist_ok=True)
    for name in ['inference-plan.json','calibration.json']:
        shutil.copyfile(old/name,root/name)
    (root/'v2').symlink_to(old,target_is_directory=True)
    for c in read(root/'inference-plan.json')['clips']:
        d=root/'clips'/c['id'];d.mkdir(parents=True,exist_ok=True)
        for name in ['pose','input.mp4','projection.json','candidates.json','tracks.txt']:
            (d/name).symlink_to((old/'clips'/c['id']/name).resolve())
    (root/'evidence').symlink_to(old/'evidence',target_is_directory=True)
    ann=read(old/'annotations.json');ann['protocol']='vnl_rally_events_v3'
    ann['note']='v3人工候选：接地修订见annotation_diff；仍需人类验收，不将曲线或图像解释冒充真值。'
    changes=[]
    for cid,eid,value,reason in [('18949_r035', 'e1', [61, 81], '足/髋稳定相机曲线在78仍下降，79–81恢复支撑；第6张原片支持落地后移，首次触地约79–81。'), ('18949_r035', 'e4', [148, 173], 'f148足点仍稳定，149起持续上移；169仍下降，172–174回支撑。遮挡存在，采用173候选±2帧。'), ('18949_r035', 'e7', [187, 205], 'f187为蹬伸起点附近，188足/髋共同升起；203仍下降，204–206趋稳，205为接地候选。'), ('18949_r035', 'e10', [279, 302], 'f279足点仍接近地面，280起足/髋共同升高，282明显腾空；299仍下降，301–303恢复支撑，采用302候选。'), ('16121_r049', 'e2', None, 'f100/106/113原片显示跨步接球且存在支撑脚，不是完整双脚腾空；撤销抛物线高度。'), ('16121_r049', 'e4', [198, 223], 'f219仍有跨腿与遮挡，223下降支撑、226转入地面调整；落地候选扩至219–226，采用223代表帧而非精确真值。')]:
        e=next(e for e in ann['clips'][cid]['events'] if e['id']==eid)
        changes.append({'clip':cid,'event':eid,'field':'jump','before':e['jump'],'after':value,'basis':reason,'evidence':'visual_audit/boundaries-women.jpg' if eid=='e2' else 'visual_audit/boundary-refinement.jpg','human_approved':False})
        e['jump']=value
    ann['boundary_review']={'definition': '起落为最后支撑/落地恢复支撑附近的人工候选，不是精确首次离地/触地真值。稳定接地窗用于平面锚点，抛物线高度对约±2–3帧边界敏感；女D9落地不确定区间219–226。', 'contact_frames': '71/72与215/214保留原71/215事件，邻帧作为审阅探针；153不是触球节点。', 'source': '6张紧凑拼图、WHAM足/髋相机稳定曲线与独立视觉子代理复核；人类未验收。'}
    write(root/'annotations.json',ann)
    write(root/'annotation_diff.json',{'protocol':'vnl_rally_events_v3','baseline':'vnl_rally_events_v2','changes':changes,'unchanged_contact_frames':True,'review_notes':ann['boundary_review']})
    plan=read(old/'plan.json');plan.update(protocol='vnl_rally_human_linkage_v3',frozen_at=datetime.now().astimezone().isoformat(),baseline=str(old),quality_approved=False)
    plan['variants']=['tight_human','fixed_human'];plan['default_variant']='tight_human'
    plan['fit'].update(prior_sigma_m=[.12,.12,.20],maximum_endpoint_shift_m=[.25/np.sqrt(2),.25/np.sqrt(2),.30],maximum_height_shift_m=.30,maximum_shift_xy_m=.25,weak_ground_reach_m=1.,endpoint_sigma_px=4.,trusted_endpoint_sigma_px=40.,max_nfev=100)
    plan['fit']['parameterization']='紧人体仅先验+低权重自身端点像素；段内像素对可信人体停止梯度，仅更新弱节点。固定人体从优化变量中剔除。'
    plan['pose'].update(ground='全部缓存人体用WHAM最低脚Soft-Pitch+连续段3帧中值；明确跳跃用接地侧3帧稳健线性锚点插值；跪地用全身最低支撑顶点。',wrist_max_distance_px=30.,wrist_max_distance_body=.35,minimum_height_m={'serve':2.0,'attack':2.0,'block':2.0},support_foot_ids=FOOT_IDS)
    plan['degradation']={'short_frames':2,'all_short_segments_degraded':True,'max_speed_m_s':38.,'method':'线性共享端点；不输出物理速度；原求解速度仅诊断'}
    plan['diagnosis']={'large_residual_px':15.,'max_physical_height_m':12.,'court_volume_xy_m':[[-8,26],[-8,17]],'max_speed_m_s':38.,'pixel_margin_px':8.,'rule':'相邻候选射线在x∈[-8,26],y∈[-8,17],z∈[0,12]比赛空间的线段最短距离超过38m/s×帧间隔（像素8px容差）且前后两跳均不可达，标孤立误检。仅诊断剔除，不改变拟合或原始候选。'}
    plan['diagnosis']['triplet_rule']='非触球邻域，左右相邻间隔均≤2帧，像素偏离邻点插值>16px；在8px像素锥、比赛空间和38m/s逐轴速度及(9.81+0.035×38²)m/s²逐轴加速度松弛下，三帧LP无解才标孤立不可达。独立于拟合残差，不从训练/留出删除。仅在事件覆盖范围内判定；一次坏点会污染相邻三帧检验，只保留±2帧内创新量超过邻域嫌疑点1.5倍的孤立峰，其余邻帧保持原样。'
    plan['pose']['proxy']='逐腕检查置信度、30px/0.35框高距离与动作高度；另一腕可通过则替代，两腕均通过的接发/传球取均值。双拒止仅用弱高度与独立接地可达范围。'
    plan['pose']['weak_ground']='双腕拒止时保持弱节点；以独立WHAM接地位置为粗先验，水平可达半径≤1m，发/扣/拦高度2–4.5m；不把拒止手腕提升成可信节点。'
    plan['repo_head']=subprocess.check_output(['git','rev-parse','HEAD'],text=True,cwd=REPO).strip()
    write(root/'plan.json',plan)


def extract_grounding(root,c,data,rotations,plan,ann):
    cid=c['id'];folder=root/'clips'/cid/'pose';cache_dir=folder/cid
    mapping=read(folder/'frontend.json')['segments'];tracking=joblib.load(cache_dir/'tracking_results.pth');outputs=joblib.load(cache_dir/'wham_output.pkl')
    records={};lo,hi=data['valid_frames']
    kneel=[(e['mot_id'],e['frame']-10,e['frame']+10) for e in ann['events'] if '跪' in e['label']]
    for s in mapping:
        sid=s['segment_id'];mid=s['mot_id'];v=outputs[sid];tr=tracking[sid]
        jf=np.load(cache_dir/f'joints-camera-{sid}.npz')
        if not np.array_equal(v['frame_ids'],tr['frame_id']) or not np.array_equal(v['frame_ids'],jf['frame_ids']):raise ValueError('WHAM帧对齐不一致')
        for i,local in enumerate(v['frame_ids']):
            f=int(local)+c['pose_start_frame']
            if f not in rotations:continue
            p=next((x for x in data['frames'][f]['players'] if x['id']==mid),None)
            if p is None or p['bbox'] is None:continue
            rot=rotations[f];verts=np.asarray(v['verts'][i]);is_kneeling=any(m==mid and a<=f<=b for m,a,b in kneel)
            support,uv,source,ids=support_point(verts,rot,p['bbox'][3],is_kneeling)
            xy=homography_points(np.linalg.inv(data['frames'][f]['h_world_image_960']),[uv])[0]
            joints=jf['joints'][i]@rot;feet=verts[FOOT_IDS]@rot
            feet_uv=project_camera(verts[FOOT_IDS])/2;kp=tr['keypoints'][i]
            # 相机运动稳定后的图像升降曲线，供边界复核；不可当作绝对世界高度。
            href=data['frames'][(lo+hi)//2]['h_world_image_960'];hinv=np.linalg.inv(data['frames'][f]['h_world_image_960'])
            stable=homography_points(href,homography_points(hinv,np.vstack([uv,kp[11:13,:2].mean(axis=0)/2])))
            records[(f,mid)]={'frame':f,'id':mid,'segment_id':sid,'local_frame':int(local),'xy_raw':xy.tolist(),'xy':xy.tolist(),'z':0.,'source':source,'support_uv':uv.tolist(),'support_vertex_ids':ids,'support_world_relative':(support@rot).tolist(),'joints_relative':joints.tolist(),'keypoints':kp.tolist(),'feet_uv':feet_uv.tolist(),'foot_height_relative_m':float(feet[:,2].min()),'hip_height_relative_m':float(joints[11:13,2].mean()),'stable_foot_hip_y_px':stable[:,1].tolist(),'bbox':p['bbox']}
    del outputs,tracking
    # 平滑限定同一人体段，不跨缺失/串段填充。
    for sid in {r['segment_id'] for r in records.values()}:
        seq=sorted([r for r in records.values() if r['segment_id']==sid],key=lambda r:r['frame'])
        for run in np.split(np.arange(len(seq)),np.flatnonzero(np.diff([r['frame'] for r in seq])>1)+1):
            if len(run):
                values=median_filter(np.array([seq[i]['xy_raw'] for i in run]),size=(3,1),mode='nearest')
                for i,xy in zip(run,values):seq[i]['xy']=xy.tolist()
    jumps=[]
    for e in ann['events']:
        if not e.get('jump'):continue
        a,b=e['jump'];mid=e['mot_id'];ends=[];details=[]
        for boundary,side in [(a,-1),(b,1)]:
            fs=list(range(boundary-2,boundary+1)) if side<0 else list(range(boundary,boundary+3))
            rows=[records[(f,mid)] for f in fs if (f,mid) in records]
            if rows:
                t=np.array([r['frame']-boundary for r in rows]);xy=np.array([r['xy_raw'] for r in rows]);anchor=np.linalg.lstsq(np.c_[np.ones(len(t)),t],xy,rcond=None)[0][0]
                ends.append(anchor);details.append({'frames':[r['frame'] for r in rows],'xy':anchor.tolist(),'source':'wham_support_ground_side_linear_anchor'})
            else:
                ends.append(np.array(base.player_at(data,boundary,mid)['corrected']));details.append({'frames':[boundary],'xy':ends[-1].tolist(),'source':'bbox_fallback_missing_wham'})
        for f in range(a,b+1):
            if (f,mid) not in records:continue
            q=(f-a)/(b-a);r=records[(f,mid)];r['xy']=((1-q)*ends[0]+q*ends[1]).tolist();r['z']=.5*9.81*(f-a)*(b-f)/c['fps']**2;r['source']='wham_jump_ground_anchor_interpolation' if all('wham' in x['source'] for x in details) else 'jump_bbox_fallback_missing_wham'
        jumps.append({'event':e['id'],'frame':e['frame'],'mot_id':mid,'jump':[a,b],'anchors':details,'uncertainty_frames':3,'review_status':'候选，待人类边界验收','curve':[ {k:r[k] for k in ['frame','support_uv','feet_uv','stable_foot_hip_y_px','foot_height_relative_m','hip_height_relative_m']} for f in range(max(lo,a-5),min(hi,b+5)+1) if (r:=records.get((f,mid))) is not None]})
    players=[]
    for f in range(lo,hi+1):
        rows=[]
        for p in data['frames'][f]['players']:
            r=records.get((f,p['id']))
            rows.append({'id':p['id'],'xy':r['xy'] if r else p['corrected'],'z':r['z'] if r else 0.,'bbox':p['bbox'],'source':r['source'] if r else 'bbox_fallback_missing_wham','support_uv':r['support_uv'] if r else None})
        players.append({'frame':f,'players':rows})
    write(root/'clips'/cid/'players-v3.json',players)
    write(root/'clips'/cid/'grounding-audit.json',{'jumps':jumps,'records':list(records.values()),'fallback_count':sum('fallback' in p['source'] for row in players for p in row['players'])})
    return records,players


def wrist_gate(kp, joints, support, ground, event, bbox_height, config):
    tested=[]
    for k in [9,10]:
        xyz=ground+joints[k]-support;distance=float(np.linalg.norm(kp[k,:2]/2-event['uv']));reasons=[]
        if kp[k,2]<=config['confidence_threshold']:reasons.append('wrist_low_confidence')
        if distance>config['wrist_max_distance_px'] or distance/max(bbox_height,1)>config['wrist_max_distance_body']:reasons.append('wrist_ball_distance')
        if xyz[2]<config['minimum_height_m'].get(event['kind'],.1):reasons.append('wrist_implausible_action_height')
        tested.append({'wrist':k,'confidence':float(kp[k,2]),'distance_px':distance,'distance_body':distance/max(bbox_height,1),'uv':(kp[k,:2]/2).tolist(),'xyz':xyz.tolist(),'reasons':reasons,'accepted':not reasons})
    good=[x for x in tested if x['accepted']]
    if not good:return None,tested
    chosen=sorted(good,key=lambda x:x['distance_px'])[:1] if event['kind'] in ['serve','attack','block'] else good
    return chosen,tested


def make_events(ann,records,cameras,plan):
    events=[]
    for original in ann['events']:
        e=copy.deepcopy(original);f=e['frame'];r=records.get((f,e['mot_id']));e.update(pose=None,fallback_reason=None,wrist_audit=[],flags=[],weak_ground_xyz=None)
        if e['mot_id'] is not None:
            if r is None:e['fallback_reason']='missing_wham_frame'
            else:
                ground=np.r_[r['xy'],r['z']];support=np.array(r['support_world_relative']);joints=np.array(r['joints_relative']);kp=np.array(r['keypoints'])
                chosen,tested=wrist_gate(kp,joints,support,ground,e,r['bbox'][3],plan['pose']);e['wrist_audit']=tested
                if any(not x['accepted'] for x in tested):e['flags'].append('wrist_rejected')
                if chosen is None:e['fallback_reason']='wrist_rejected: '+','.join(sorted({s for x in tested for s in x['reasons']}))
                else:
                    xyz=np.mean([x['xyz'] for x in chosen],axis=0)
                    e['pose']={'xyz':xyz.tolist(),'ground_xyz':ground.tolist(),'source':r['source'],'wrists':[x['wrist'] for x in chosen],'wrist_confidence':[x['confidence'] for x in chosen],'wrist_uv':[(kp[x['wrist'],:2]/2).tolist() for x in chosen],'pose_ball_distance_px':float(np.linalg.norm(np.mean([kp[x['wrist'],:2]/2 for x in chosen],axis=0)-e['uv'])),'segment_id':r['segment_id'],'local_frame':r['local_frame'],'trusted':True}
        if e['pose']:
            prior=np.array(e['pose']['xyz']);sigma=plan['fit']['prior_sigma_m'];bounds=[max(.05,prior[2]-.30),prior[2]+.30]
        else:
            prior=base.at_height(cameras[f],e['uv'],plan['fallback_height_m'][e['kind']]);sigma=[1.5,1.5,1.];bounds=[.05,4.5]
            if e['kind']=='net':bounds=[2.1,3.8]
            if e['kind']=='floor':bounds=[.105-1e-7,.105+1e-7];sigma=[.5,.5,.001]
            if r is not None and e['mot_id'] is not None:
                e['weak_ground_xyz']=[*r['xy'],r['z']];prior[:2]=r['xy'];sigma=[.6,.6,.8]
                if e['kind'] in ['serve','attack','block']:bounds=[2.,4.5]
                e['flags'].append('weak_ground_reach_bound')
            e['flags'].append('weak_height_node')
        e.update(prior_xyz=prior.tolist(),sigma=sigma,height_bounds=bounds)
        events.append(e)
    return events


def bounded_human_fit(event,camera,fit,variant):
    prior=np.array(event['prior_xyz'])
    if variant=='fixed_human':return prior
    bound=np.array(fit['maximum_endpoint_shift_m'])
    lower=prior-bound;lower[2]=max(.05,lower[2])
    def residual(p):return np.r_[(p-prior)/fit['prior_sigma_m'],(project(camera,p)[0]-event['uv'])/fit['trusted_endpoint_sigma_px']]
    return least_squares(residual,prior,bounds=(lower,prior+bound)).x


def flight_segment(p0,p1,fs,fps,physical,observed):
    duration=(fs[-1]-fs[0])/fps;short=len(fs)-1<=2
    raw_speed=None;fl=None;reason=None
    if short:reason='short_net_degraded'
    else:
        try:
            fl=base.shooting_flight(p0,p1,duration,fps,physical);raw_speed=float(np.linalg.norm(fl.velocity0))
            if raw_speed>38:reason='short_net_degraded' if len(fs)-1<=2 else 'speed_limit_degraded'
        except ValueError as exc:reason='solver_failure_degraded: '+str(exc)
    if reason:
        xyz=np.linspace(p0,p1,len(fs));return xyz,None,0.,reason,raw_speed
    xyz=fl.at((np.array(fs)-fs[0])/fps);xyz[0]=p0;xyz[-1]=p1
    return xyz,raw_speed,fl.endpoint_residual,None,raw_speed


def solve_variant(c,events,cameras,obs,plan,variant,camdiag,valid_frames,warnings):
    start=time.time();events=copy.deepcopy(events);points=np.array([e['prior_xyz'] for e in events]);free=[]
    for i,e in enumerate(events):
        if e['pose']:points[i]=bounded_human_fit(e,cameras[e['frame']],plan['fit'],variant)
        else:free.append(i)
    segments=[]
    for i,(a,b) in enumerate(zip(events,events[1:])):
        fs=list(range(a['frame'],b['frame']+1));internal=[f for f in fs if a['frame']+2<f<b['frame']-2 and f in obs]
        segments.append({'index':i,'frames':fs,'train_frames':[f for f in internal if f%2==0],'holdout_frames':[f for f in internal if f%2], 'uncertain':a['uncertain'] or b['uncertain'] or len(fs)<=3})
    initial=points.copy();lower=[];upper=[]
    for i in free:
        p=points[i];e=events[i];xy_bound=plan['fit']['weak_ground_reach_m']/np.sqrt(2) if e.get('weak_ground_xyz') else 3.
        lower.append([p[0]-xy_bound,p[1]-xy_bound,e['height_bounds'][0]]);upper.append([p[0]+xy_bound,p[1]+xy_bound,e['height_bounds'][1]])
    memo={}
    def evaluate(pts,i):
        key=(i,*pts[i],*pts[i+1])
        if key not in memo:
            s=segments[i];xyz,speed,err,reason,raw=flight_segment(pts[i],pts[i+1],s['frames'],c['fps'],plan['physical'],obs)
            uv=np.array([project(cameras[f],x)[0] for f,x in zip(s['frames'],xyz)])
            memo[key]=(xyz,uv,speed,err,reason,raw)
        return memo[key]
    def residual(z):
        pts=points.copy();pts[free]=z.reshape(-1,3);parts=[]
        for i in free:
            e=events[i];parts.extend([((pts[i]-e['prior_xyz'])/e['sigma']).ravel(),(project(cameras[e['frame']],pts[i])[0]-e['uv'])/plan['fit']['endpoint_sigma_px']])
        for i,s in enumerate(segments):
            if i not in free and i+1 not in free:continue
            fs=s['train_frames']
            if fs:
                _,uv,*_=evaluate(pts,i);parts.append(((uv[np.array(fs)-s['frames'][0]]-np.array([obs[f] for f in fs]))/plan['fit']['internal_sigma_px']*np.sqrt(min(1,20/len(fs)))).ravel())
        return np.concatenate(parts)
    if free:
        opt=least_squares(residual,np.clip(points[free],np.array(lower)+1e-9,np.array(upper)-1e-9).ravel(),bounds=(np.array(lower).ravel(),np.array(upper).ravel()),max_nfev=plan['fit']['max_nfev'],diff_step=.001,ftol=1e-6)
        points[free]=opt.x.reshape(-1,3);optimizer={'success':bool(opt.success),'message':opt.message,'evaluations':opt.nfev}
    else:optimizer={'success':True,'message':'全部固定人体边界，无弱节点待拟合','evaluations':0}
    allpred=[];allobs=[]
    for i,s in enumerate(segments):
        xyz,uv,speed,err,reason,raw=evaluate(points,i);x0,u0,*_=evaluate(initial,i)
        s.update(xyz=xyz.tolist(),uv=uv.tolist(),prior_xyz=x0.tolist(),prior_uv=u0.tolist(),speed0_m_s=speed,raw_solver_speed_m_s=raw,endpoint_residual_m=err,degradation=reason,velocity_status='degraded_not_physical' if reason else 'physical',flags=[reason] if reason else [])
        if s['uncertain']:s['flags'].append('event_uncertain')
        s['reprojection']=[{'frame':f,'residual_px':float(np.linalg.norm(u-obs[f])),'observation_uv':obs[f],'model_uv':u.tolist()} for f,u in zip(s['frames'],uv) if f in obs]
        for name in ['train','holdout']:
            fs=s[name+'_frames'];pred=uv[np.array(fs,dtype=int)-s['frames'][0]];truth=np.array([obs[f] for f in fs]);s[name]=base.stats(pred,truth)
            if name=='holdout':allpred.extend(pred);allobs.extend(truth)
        if any(x['residual_px']>15 for x in s['reprojection']):s['flags'].append('large_reprojection_residual')
        if min(xyz[:,2])<0:s['flags'].append('underground_trajectory')
    for i,e in enumerate(events):
        shift=points[i]-e['prior_xyz'];error=float(np.linalg.norm(project(cameras[e['frame']],points[i])[0]-e['uv']))
        e.update(xyz=points[i].tolist(),optimized_height=float(points[i,2]),shift_from_prior_m=float(np.linalg.norm(shift)),shift_xy_m=float(np.linalg.norm(shift[:2])),endpoint_reprojection_px=error,bound_hit=bool(e['pose'] and np.any(np.abs(shift)>=np.array(plan['fit']['maximum_endpoint_shift_m'])-.002)))
        if i in free and e['kind']!='floor':
            k=free.index(i);e['bound_hit']=bool(min(np.min(points[i]-lower[k]),np.min(upper[k]-points[i]))<.02)
            if e['bound_hit']:e['flags'].append('weak_node_bound_hit')
        if error>15:e['flags'].append('large_endpoint_residual')
    return {'clip':c,'protocol':plan['protocol'],'variant':variant,'events':events,'segments':segments,'observations':[{'frame':f,'uv':uv} for f,uv in obs.items() if valid_frames[0]<=f<=valid_frames[1]],'optimizer':optimizer,'holdout':base.stats(allpred,allobs),'camera':camdiag,'valid_frames':valid_frames,'warnings':warnings,'seconds':time.time()-start,'summary':{'events':len(events),'segments':len(segments),'pose_priors':sum(bool(e['pose']) for e in events),'pose_failures':sum(e['fallback_reason'] is not None for e in events),'ball_frames':events[-1]['frame']-events[0]['frame']+1,'shared_endpoint_max_gap_m':max(float(np.linalg.norm(np.array(a['xyz'][-1])-b['xyz'][0])) for a,b in zip(segments,segments[1:]))}}


def gate_checks(results):
    checks=[]
    def check(variant,cid,category,item,passed,value):checks.append({'variant':variant,'clip':cid,'category':category,'item':item,'passed':bool(passed),'value':value})
    for variant,clips in results['variants'].items():
        for c in clips:
            cid=c['clip']['id']
            for e in c['events']:
                if e['pose']:
                    chosen=e['pose']['wrists'];check(variant,cid,'trusted_wrist_gate',e['frame'],all(any(x['wrist']==k and x['accepted'] for x in e['wrist_audit']) for k in chosen),chosen)
                    limit=0. if variant=='fixed_human' else .25
                    check(variant,cid,'human_separation',e['frame'],np.linalg.norm((np.array(e['xyz'])-e['prior_xyz'])[:2])<=limit+1e-10,float(np.linalg.norm((np.array(e['xyz'])-e['prior_xyz'])[:2])))
                    check(variant,cid,'vertical_bound',e['frame'],abs(e['xyz'][2]-e['prior_xyz'][2])<=.30+1e-10,abs(e['xyz'][2]-e['prior_xyz'][2]))
                if e.get('weak_ground_xyz'):
                    reach=float(np.linalg.norm((np.array(e['xyz'])-e['weak_ground_xyz'])[:2]));check(variant,cid,'weak_ground_reach',e['frame'],reach<=1.+1e-10,reach)
                rejected=any(not x['accepted'] for x in e['wrist_audit'])
                check(variant,cid,'wrist_disclosure',e['frame'],not rejected or 'wrist_rejected' in e['flags'],e['flags'])
                if e['mot_id'] is not None and not e['pose']:check(variant,cid,'fallback_disclosure',e['frame'],bool(e['fallback_reason']),e['fallback_reason'])
                if e['endpoint_reprojection_px']>15:check(variant,cid,'endpoint_disclosure',e['frame'],'large_endpoint_residual' in e['flags'],e['endpoint_reprojection_px'])
            for i,s in enumerate(c['segments']):
                item=[s['frames'][0],s['frames'][-1]]
                check(variant,cid,'above_ground',item,min(p[2] for p in s['xyz'])>=0,min(p[2] for p in s['xyz']))
                if not s['degradation']:check(variant,cid,'physical_speed',item,s['speed0_m_s'] is not None and s['speed0_m_s']<=38,s['speed0_m_s'])
                else:check(variant,cid,'degradation_disclosure',item,s['velocity_status']=='degraded_not_physical' and s['speed0_m_s'] is None and s['degradation'] in s['flags'],s['degradation'])
                short=item[1]-item[0]<=2
                if short:check(variant,cid,'short_net_disclosure',item,s['degradation']=='short_net_degraded',s['degradation'])
                if any(x['residual_px']>15 for x in s['reprojection']):check(variant,cid,'residual_disclosure',item,'large_reprojection_residual' in s['flags'],s['flags'])
                gap=max(np.linalg.norm(np.array(s['xyz'][0])-c['events'][i]['xyz']),np.linalg.norm(np.array(s['xyz'][-1])-c['events'][i+1]['xyz']))
                check(variant,cid,'node_continuity',item,gap<1e-3,float(gap))
                if i:check(variant,cid,'shared_continuity',item,np.linalg.norm(np.array(s['xyz'][0])-c['segments'][i-1]['xyz'][-1])<1e-3,float(np.linalg.norm(np.array(s['xyz'][0])-c['segments'][i-1]['xyz'][-1])))
    return {'protocol':results['protocol'],'passed':all(c['passed'] for c in checks),'counts':{'total':len(checks),'passed':sum(c['passed'] for c in checks),'failed':sum(not c['passed'] for c in checks)},'quality_approved':False,'meaning':'硬约束与异常披露通过不代表定位、动作归属或视觉质量通过。','checks':checks}


def run(root):
    plan=read(root/'plan.json');annotations=read(root/'annotations.json');variants={v:[] for v in plan['variants']}
    for c in read(root/'inference-plan.json')['clips']:
        cid=c['id'];data=read(root/'clips'/cid/'projection.json');cameras,rotations,camdiag=cameras_for(data,plan);ann=annotations['clips'][cid]
        records,players=extract_grounding(root,c,data,rotations,plan,ann);events=make_events(ann,records,cameras,plan)
        obs={o['frame']:[o['best']['x']/2,o['best']['y']/2] for o in read(root/'clips'/cid/'candidates.json') if o['best']}
        for variant in variants:
            path=root/'clips'/cid/f'result-{variant}.json'
            result=solve_variant(c,events,cameras,obs,plan,variant,camdiag,data['valid_frames'],ann['warnings'])
            write(path,result);variants[variant].append(result)
            print(cid,variant,result['holdout'],result['summary'],flush=True)
    result={'protocol':plan['protocol'],'quality_approved':False,'default_variant':'tight_human','clips':variants['tight_human'],'variants':variants}
    write(root/'results.json',result);write(root/'gate_checks.json',gate_checks(result))


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--experiment',type=Path,required=True);ap.add_argument('stage',choices=['prepare','run','check','report'])
    args=ap.parse_args();root=args.experiment.resolve()
    if args.stage=='prepare':prepare(root)
    elif args.stage=='run':run(root)
    elif args.stage=='check':
        checks=gate_checks(read(root/'results.json'));write(root/'gate_checks.json',checks);print(checks['counts']);raise SystemExit(0 if checks['passed'] else 1)
    else:
        if __package__:from .rally_linkage_v3_report import report
        else:from rally_linkage_v3_report import report
        report(root)
