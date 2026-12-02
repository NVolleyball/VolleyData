"""复用 VNL 人体与场地缓存，诊断人手约束下的球场平面球路。"""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import time

import cv2
import joblib
import numpy as np
from scipy.optimize import least_squares

if __package__:
    from .vnl_physics import read, write, project, camera_from_h, stats
    from .physics_solver import fit_flight
else:
    from vnl_physics import read, write, project, camera_from_h, stats
    from physics_solver import fit_flight

REPO = Path(__file__).resolve().parents[2]


def camera_rotation(matrix, focal, center):
    k = np.array([[focal, 0, center[0]], [0, focal, center[1]], [0, 0, 1.]])
    rotation = np.linalg.solve(k, matrix[:, :3])
    if not np.allclose(rotation @ rotation.T, np.eye(3), atol=1e-6):
        raise ValueError('相机旋转不是正交矩阵')
    return rotation


def ray_fuse(matrix, uv, prior, sigma):
    """沿球像素射线寻找最接近独立人体先验的位置，无场地裁剪。"""
    from_height = []
    for z in [0., 1.]:
        rows = np.array([matrix[0]-uv[0]*matrix[2], matrix[1]-uv[1]*matrix[2]])
        xy = np.linalg.solve(rows[:, :2], -rows[:, 2]*z-rows[:, 3])
        from_height.append(np.r_[xy, z])
    origin, direction = from_height[0], from_height[1]-from_height[0]
    w = 1/np.asarray(sigma)**2
    z = np.sum(w*direction*(prior-origin))/np.sum(w*direction**2)
    return origin+z*direction


def prepare(root):
    root.mkdir(parents=True, exist_ok=True)
    if (root/'plan.json').exists():
        raise ValueError('配置已冻结；更改实验请使用新目录与协议版本')
    archive = Path(os.environ['VOLLEY_DATA_ROOT'])/'Archived/eval'
    sources = {'ball': archive/'20261202_ball_interaction_vnl_physics',
               'court': archive/'20261202_game_state_landing_ablation',
               'pose': archive/'20261202_pose_motion_wham_mot'}
    plan = {
        'protocol': 'vnl_human_linkage_v1',
        'question': '固定两段自由飞行，用球员地面轨迹和人体相对手部位置能否改善平面球路合理性？',
        'frozen_at': datetime.now().astimezone().isoformat(),
        'repo_head': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=REPO, text=True).strip(),
        'sources': {k: str(v) for k, v in sources.items()},
        'selection': '沿用原实验两个完整自由飞行区间，不按输出质量删改片段',
        'physical': {'gravity': 9.81, 'drag': .035, 'substeps': 16},
        'camera': {'principal_point': [480, 270], 'focal': '完全沿用旧实验段内焦距与逐帧PnP'},
        'pose': {'contact_proxy': '左右手腕均值；是接触代理，不是实测球心',
                 'support_proxy': '两脚踝水平位置均值与人体网格最低高度；相对向量转入球场坐标',
                 'missing_policy': '触球端点缺失或手腕置信度<=0.3则标为不可用，不补造姿态',
                 'confidence_threshold': .3},
        'fit': {'prior_sigma_m': [.5, .5, .3], 'endpoint_sigma_px': 4.,
                'internal_sigma_px': 8., 'maximum_endpoint_shift_m': [1., 1., .6],
                'maximum_evaluations': 60,
                'split': '复用旧实验偶数帧拟合、奇数帧留出；同源一致性，非真实精度'},
        'sensitivity': {'height_offsets_m': [-.3, .3], 'timing_offsets_frames': [-1, 1],
                        'meaning': '固定空间端点，仅扰动时长/单端高度；不是重新检测触球'},
        'quality_approved': False,
        'limitations': ['人工触球帧、触球人、球场标定、起落边界仍存在',
                       '左右手腕均值不等于球心或前臂接触点',
                       'WHAM相对尺度/深度与相机标定未获独立验证',
                       '无3D或逐帧球场真值；场内不等于正确；不强制球在场内',
                       '两端重力阻力模型的水平路径本身为直线，不能验证侧旋弯曲球路',
                       '灰色球员为既有候选MOT背景，不等于球员名单或所有人的精确位置'],
    }
    annotations = read(sources['ball']/'annotations.json')
    annotations['contact_people'] = {'women_receive_set': [13, 5], 'men_dig_set': [1, 3]}
    annotations['additional_jump'] = {
        'clip': '16121_r001', 'mot_id': 5, 'takeoff': 138, 'landing': 156,
        'uncertainty_frames': 2, 'author': 'assistant_visual', 'human_approved': False,
        'reason': '女排二传在腾空，原game_state未标注此事件；依据137–161序列冻结，边界约±2帧',
        'ground_path': '原game_state接地边界raw位置线性插值；不是人工鞋底坐标真值',
        'evidence': ['evidence/women-set-jump.jpg', 'evidence/women-set-boundaries.jpg']}
    write(root/'plan.json', plan)
    write(root/'annotations.json', annotations)
    for name, source in sources.items():
        (root/name).symlink_to(source, target_is_directory=True)
    snapshot = root/'source'; snapshot.mkdir()
    for name in ['human_linkage.py', 'human_linkage_review.html', 'physics_solver.py', 'vnl_physics.py',
                 'test_human_linkage.py', 'test_human_linkage_review.cjs']:
        path = Path(__file__).with_name(name)
        if path.exists(): shutil.copy(path, snapshot/name)
    write(root/'environment.json', {'python': os.sys.version, 'numpy': np.__version__, 'opencv': cv2.__version__})


def player_at(data, frame, mid):
    return next(p for p in data['frames'][frame]['players'] if p['id'] == mid)


def ground_anchor(data, events, extra, frame, mid):
    """D组仅修正已标注人物；新增跳传先隔离腾空，再插值接地边界。"""
    row = player_at(data, frame, mid)
    for e in events:
        if e['clip'] == data['clip']['id'] and e['track_id'] == mid:
            xy = e['methods']['D'][frame-e['valid_frames'][0]]
            a, b = e['reviewed']['takeoff'], e['reviewed']['landing']
            z = .5*9.81*(frame-a)*(b-frame)/data['clip']['fps']**2 if a < frame < b else 0.
            return np.r_[xy, z], 'game_state D组（含人工鞋底/起落）'
    if extra['clip'] == data['clip']['id'] and extra['mot_id'] == mid:
        a, b = extra['takeoff'], extra['landing']
        if a <= frame <= b:
            t = (frame-a)/(b-a)
            xy = (1-t)*np.array(player_at(data, a, mid)['raw'])+t*np.array(player_at(data, b, mid)['raw'])
            z = .5*9.81*(frame-a)*(b-frame)/data['clip']['fps']**2
            return np.r_[xy, z], '新增人工起落 + game_state边界位置插值'
    return np.r_[row['corrected'], 0.], 'game_state既有地面轨迹（无新增脚点）'


def extract_endpoint(root, segment, side, mid, data, events, extra, p, focal, plan, pose_cache):
    cid = segment['clip']; frame = segment[side]['frame']
    clip = next(c for c in read(root/'pose/plan.json')['clips'] if c['id'] == cid)
    local = frame-clip['start_frame']
    mapping, tracking, outputs = pose_cache
    entry = next((s for s in mapping if s['mot_id'] == mid and local in s['frames']), None)
    if entry is None:
        raise ValueError(f'{cid} D{mid} f{frame}缺少姿态端点')
    sid = entry['segment_id']
    joints_file = np.load(root/'pose'/cid/cid/f'joints-camera-{sid}.npz')
    matches = np.flatnonzero(joints_file['frame_ids'] == local)
    if len(matches) != 1: raise ValueError('人体帧号映射不唯一')
    i = int(matches[0]); kp = tracking[sid]['keypoints'][i]
    if int(tracking[sid]['frame_id'][i]) != local or int(outputs[sid]['frame_ids'][i]) != local:
        raise ValueError('人体缓存帧号不一致')
    if np.min(kp[[9, 10], 2]) <= plan['pose']['confidence_threshold']:
        raise ValueError(f'{cid} D{mid} f{frame}手腕置信不足')
    rotation = camera_rotation(p, focal, plan['camera']['principal_point'])
    # 行向量相机→世界相对位置：乘R；平移在相减时消除。
    joints = joints_file['joints'][i] @ rotation
    vertices = outputs[sid]['verts'][i] @ rotation
    floor = float(vertices[:, 2].min())
    support = np.r_[joints[[15, 16], :2].mean(axis=0), floor]
    delta = joints[[9, 10]].mean(axis=0)-support
    ground, source = ground_anchor(data, events, extra, frame, mid)
    endpoint = ground+delta
    wrist_uv = kp[[9, 10], :2]/2
    near = []
    box = np.array(player_at(data, frame, mid)['bbox']); a0=box[:2]; a1=a0+box[2:]
    for person in data['frames'][frame]['players']:
        if person['id'] == mid: continue
        b = np.array(person['bbox']); b0=b[:2]; b1=b0+b[2:]
        intersection = np.prod(np.maximum(0, np.minimum(a1,b1)-np.maximum(a0,b0)))
        overlap = intersection/min(np.prod(box[2:]),np.prod(b[2:]))
        if overlap > .25: near.append({'id':person['id'],'smaller_box_overlap':float(overlap)})
    return {'side': side, 'frame': frame, 'mot_id': mid, 'segment_id': sid,
            'pose_local_frame': local, 'ground_xyz': ground.tolist(), 'ground_source': source,
            'hand_relative_world_m': delta.tolist(), 'xyz': endpoint.tolist(),
            'wrists_uv': wrist_uv.tolist(), 'wrist_confidence': kp[[9,10],2].tolist(),
            'pose_ball_distance_px': float(np.linalg.norm(wrist_uv.mean(axis=0)-segment[side]['uv'])),
            'projected_uv': project(p, endpoint)[0].tolist(),
            'ball_uv': segment[side]['uv'], 'overlapping_people': near,
            'reliability': 'overlap_warning' if near else 'unvalidated_pose_prior'}


def solve_case(points, frames, fps, cameras, observed, train, holdout, physical):
    lo, hi = frames[0], frames[-1]
    flight = fit_flight(points[0], points[1], (hi-lo)/fps, fps=fps, **physical)
    if not flight.optimizer_success or flight.endpoint_residual > 1e-4:
        raise ValueError('物理端点求解未收敛')
    xyz = flight.at((np.array(frames)-lo)/fps)
    uv = np.array([project(cameras[f], x)[0] for f, x in zip(frames, xyz)])
    lookup = dict(zip(frames, uv))
    scores = {}
    for name, fs in [('train', train), ('holdout', holdout)]:
        use = [f for f in fs if f in lookup]
        scores[name] = stats(np.array([lookup[f] for f in use]), np.array([observed[f] for f in use]))
    return {'frames': frames, 'xyz': xyz.tolist(), 'uv': uv.tolist(), **scores,
            'heights_m': xyz[[0,-1],2].tolist(), 'peak_z_m': float(xyz[:,2].max()),
            'endpoint_residual_m': flight.endpoint_residual,
            'endpoint_outside_court': [bool(x[0]<0 or x[0]>18 or x[1]<0 or x[1]>9) for x in xyz[[0,-1]]],
            'speed0_m_s': float(np.linalg.norm(flight.velocity0))}


def run(root):
    if (root/'results.json').exists():
        print('已有完整结果；不覆盖冻结实验。'); return
    started = time.time(); cv2.setNumThreads(2)
    plan, ann = read(root/'plan.json'), read(root/'annotations.json')
    previous = read(root/'ball/results.json'); events = read(root/'court/results.json')['events']
    output = {'protocol':plan['protocol'], 'quality_approved':False, 'segments':[],
              'limitations':plan['limitations'], 'failures':[]}
    for segment in ann['segments']:
        cid = segment['clip']; sid=segment['id']; print(sid, flush=True)
        try:
            old = next(s for s in previous['segments'] if s['segment']['id']==sid)
            data = read(root/'court/clips'/cid/'projection.json')
            focal, fps = old['focal_px'], data['clip']['fps']
            lo,hi = segment['start']['frame'],segment['end']['frame']
            frames=list(range(lo,hi+1))
            cameras={f:camera_from_h(data['frames'][f]['h_world_image_960'],focal,plan['camera']['principal_point'])[0]
                     for f in range(lo-1,hi+2)}
            observed={o['frame']:o['uv'] for o in old['observations']}
            train, holdout = old['train_frames'],old['holdout_frames']
            folder=root/'pose'/cid
            pose_cache=(read(folder/'frontend.json')['segments'],
                        joblib.load(folder/cid/'tracking_results.pth'),
                        joblib.load(folder/cid/'wham_output.pkl'))
            ends=[extract_endpoint(root,segment,side,mid,data,events,ann['additional_jump'],
                                   cameras[segment[side]['frame']],focal,plan,pose_cache)
                  for side,mid in zip(['start','end'],ann['contact_people'][sid])]
            del pose_cache
            prior=np.array([e['xyz'] for e in ends]); sigma=np.array(plan['fit']['prior_sigma_m'])
            def evaluate(points, fs=frames):
                return solve_case(points,fs,fps,cameras,observed,train,holdout,plan['physical'])
            variants=[]
            legacy=dict(next(v for v in old['variants'] if v['id']=='fitted'))
            legacy.update(id='legacy',label='旧版：仅重投影拟合高度',source_protocol=previous['protocol'])
            variants.append(legacy)
            direct=evaluate(prior);direct.update(id='direct',label='直接使用人手端点');variants.append(direct)
            fused=np.array([ray_fuse(cameras[e['frame']],e['ball_uv'],p,sigma) for e,p in zip(ends,prior)])
            ray=evaluate(fused);ray.update(id='ray',label='人体先验 + 触球像素射线');variants.append(ray)
            def residual(flat):
                points=flat.reshape(2,3); result=evaluate(points); uv=np.array(result['uv'])
                endpoint_error=(uv[[0,-1]]-np.array([e['ball_uv'] for e in ends]))/plan['fit']['endpoint_sigma_px']
                internal=(uv[np.array(train)-lo]-np.array([observed[f] for f in train]))/plan['fit']['internal_sigma_px']
                return np.r_[((points-prior)/sigma).ravel(),endpoint_error.ravel(),internal.ravel()]
            bound=np.array(plan['fit']['maximum_endpoint_shift_m']);lower=prior-bound;upper=prior+bound
            # 正高度只是物理有效域，无场内位置限制。
            lower[:,2]=np.maximum(lower[:,2],.05)
            opt=least_squares(residual,prior.ravel(),bounds=(lower.ravel(),upper.ravel()),
                              diff_step=.001,max_nfev=plan['fit']['maximum_evaluations'],ftol=1e-6,xtol=1e-6,gtol=1e-5)
            points=opt.x.reshape(2,3);fit=evaluate(points)
            fit.update(id='constrained',label='人手约束 + 段内球点',optimizer_success=bool(opt.success),
                       evaluations=int(opt.nfev),optimizer_message=opt.message,
                       endpoint_shift_from_prior_m=(points-prior).tolist(),
                       prior_bound_hit=bool(np.min(np.minimum(points-lower,upper-points))<.02))
            variants.append(fit)
            for v in variants:
                vp=np.array(v['xyz'])[[0,-1]]
                v['endpoint_distance_to_hand_prior_m']=np.linalg.norm(vp-prior,axis=1).tolist()
                v['endpoint_reprojection_px']=np.linalg.norm(np.array(v['uv'])[[0,-1]]-np.array([e['ball_uv'] for e in ends]),axis=1).tolist()
            sensitivity=[]
            for side in range(2):
                for dz in plan['sensitivity']['height_offsets_m']:
                    pts=points.copy();pts[side,2]+=dz
                    v=evaluate(pts);v.update(id=f'height_{side}_{dz}',label=f'端点{side+1}高度{dz:+.1f}m')
                    sensitivity.append(v)
                for dt in plan['sensitivity']['timing_offsets_frames']:
                    a,b=lo,hi
                    if side==0:a+=dt
                    else:b+=dt
                    v=evaluate(points,list(range(a,b+1)));v.update(id=f'time_{side}_{dt}',label=f'端点{side+1}时刻{dt:+d}帧')
                    sensitivity.append(v)
            base=dict(zip(frames,fit['xyz']))
            for v in sensitivity:
                common=[(f,x) for f,x in zip(v['frames'],v['xyz']) if f in base]
                d=np.array([np.array(x)-base[f] for f,x in common])
                v['xy_difference_rmse_m']=float(np.sqrt(np.mean(np.sum(d[:,:2]**2,axis=1))))
                v['xyz_difference_rmse_m']=float(np.sqrt(np.mean(np.sum(d**2,axis=1))))
            players=[]
            for f in frames:
                rows=[]
                for p in data['frames'][f]['players']:
                    xyz,source=ground_anchor(data,events,ann['additional_jump'],f,p['id'])
                    rows.append({'id':p['id'],'xy':xyz[:2].tolist(),'air_height_m':float(xyz[2]),'bbox':p['bbox']})
                players.append({'frame':f,'players':rows})
            result={'segment':segment,'fps':fps,'focal_px':focal,'endpoints':ends,'variants':variants,
                    'sensitivity':sensitivity,'observations':old['observations'],'players':players,
                    'missing_frames':old['missing_frames'],'train_frames':train,'holdout_frames':holdout}
            write(root/'segments'/f'{sid}.json',result);output['segments'].append(result)
            print(json.dumps({'id':sid,'endpoints':ends,'variants':[{k:v[k] for k in ['id','holdout','heights_m','endpoint_reprojection_px']} for v in variants]},ensure_ascii=False),flush=True)
        except (ValueError, StopIteration, KeyError) as exc:
            failure={'id':sid,'error':str(exc)};output['failures'].append(failure);print(failure,flush=True)
        write(root/'partial-results.json',output)
    output['elapsed_seconds']=time.time()-started
    write(root/'results.json',output)
    write(root/'resources.json',{'cpu_only':True,'elapsed_seconds':output['elapsed_seconds'],
                                 'loadavg_end':os.getloadavg(),'model_inference_reused':True})


def report(root):
    results=read(root/'results.json');review=root/'review';review.mkdir(exist_ok=True)
    shutil.copy(Path(__file__).with_name('human_linkage_review.html'),review/'index.html')
    shutil.copy(REPO/'review_tools/client.js',review/'review-client.js')
    if not (review/'approval.json').exists():
        write(review/'approval.json',{'status':'pending','quality_approved':False,'notes':'',
                                     'segments':{s['segment']['id']:{'status':'pending','notes':''} for s in results['segments']}})
    for result in results['segments']:
        s=result['segment'];directory=review/'frames'/s['id'];directory.mkdir(parents=True,exist_ok=True)
        cap=cv2.VideoCapture(str(root/'ball/clips'/s['clip']/'input.mp4'))
        lo,hi=s['start']['frame']-1,s['end']['frame']+1;cap.set(cv2.CAP_PROP_POS_FRAMES,lo)
        for f in range(lo,hi+1):
            ok,im=cap.read()
            if not ok: raise ValueError(f'解码失败 {s["id"]} f{f}')
            cv2.imwrite(str(directory/f'{f}.jpg'),cv2.resize(im,(960,540)))
        cap.release()
    write(root/'report-status.json',{'status':'completed' if not results['failures'] else 'partial',
                                    'segments':len(results['segments']),'failures':results['failures'],
                                    'quality_approved':False})


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--experiment',type=Path,required=True)
    ap.add_argument('stage',choices=['prepare','run','report'])
    args=ap.parse_args();globals()[args.stage](args.experiment.resolve())
