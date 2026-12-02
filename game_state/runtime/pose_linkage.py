"""联动1：只读复用WHAM-MOT缓存，固定边界脚点对照与脚速探针。"""
import argparse
import json
import shutil
import subprocess
from pathlib import Path

import cv2
import joblib
import numpy as np
from scipy.ndimage import median_filter

from court_jump import project
from landing_ablation import read, write, reconstruct, linear_points, finite_list, smooth_track


def project_camera(xyz, width=1920, height=1080):
    if not np.isfinite(xyz).all() or np.any(xyz[..., 2] <= 0):
        raise ValueError('相机空间足点无效')
    return xyz[..., :2] / xyz[..., 2:] * np.hypot(width, height) + [width/2, height/2]


def speed_candidates(feet_world, fps, config):
    """全窗扫描；两脚的最小速度持续过阈值才候选，不使用人工事件边界。

    这是地平面虚投影速度（空中无物理意义），不是WHAM接触概率。
    缺帧断开；不把窗口边缘不完整区间当作完整起落。
    """
    velocity = np.full(feet_world.shape[:2], np.nan)
    velocity[1:] = np.linalg.norm(np.diff(feet_world, axis=0), axis=2)*fps
    score = np.min(velocity, axis=1)
    filtered = np.full_like(score, np.nan)
    valid = np.flatnonzero(np.isfinite(score))
    for run in np.split(valid, np.where(np.diff(valid) > 1)[0]+1):
        if len(run):
            filtered[run] = median_filter(score[run], size=config['median_frames'], mode='nearest')
    active = np.flatnonzero(filtered > config['threshold_m_s'])
    candidates, rejected = [], []
    for run in np.split(active, np.where(np.diff(active) > 1)[0]+1):
        if not len(run):
            continue
        a, b = int(run[0]-1), int(run[-1]+1)
        duration = (b-a)/fps
        reason = None
        if a < 0 or b >= len(score) or not np.isfinite(filtered[[a,b]]).all():
            reason = '缺帧或边缘，无完整端点'
        elif not config['min_seconds'] <= duration <= config['max_seconds']:
            reason = '持续时长超出冻结范围'
        item = {'takeoff_local': a, 'landing_local': b, 'duration_seconds': duration}
        (rejected if reason else candidates).append({**item, **({'reason':reason} if reason else {})})
    return filtered, candidates, rejected


def prepare(root, landing, wham):
    if (root/'plan.json').exists():
        raise ValueError('实验已冻结；改参数必须新建目录及协议版本')
    for name in ['source', 'review', 'evidence', 'clips']:
        (root/name).mkdir(parents=True, exist_ok=True)
    for cid in ['16121_r001', '18949_r143']:
        (root/'clips'/cid).symlink_to((landing/'clips'/cid).resolve(), target_is_directory=True)
    base = read(landing/'plan.json')
    write(root/'plan.json', {
        'protocol':'vnl_pose_game_linkage_v1', 'landing_source':str(landing), 'wham_source':str(wham),
        'repo_head':subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),
        'selection':'沿用全部3事件与两段主镜头，不依输出效果选例；无训练/阈值搜索',
        'filter':base['filter'], 'keypoint_confidence':0.3,
        'foot_vertex_ids':np.argmax(np.load(Path(__file__).resolve().parents[2]/'external-data/volley3d/runtime/WHAM/dataset/body_models/J_regressor_feet.npy'),axis=1).tolist(),
        'methods':{'D':'原D：人工边界+17个拟合脚点',
                   'E':'同边界/同17帧/同插值，改为置信度通过的最低二维踝点，无鞋底补偿',
                   'F':'同边界/同17帧/同插值，改为WHAM四个足部顶点中图像最低点',
                   'G':'全主镜头逐帧足部最低点+脚速候选区间；不使用人工脚点或起落，组合探针'},
        'detector':{'threshold_m_s':1.5,'median_frames':3,'min_seconds':0.16,'max_seconds':1.2},
        'contact_probability_available':False,
        'scope':'固定边界自动脚点受控对照；脚速为降级探针，未实现WHAM接触概率方案',
        'metrics':'统一原共同落地窗口速度突变量、14个奇数帧脚参考点差异；不是三维精度',
        'quality_approved':False})
    shutil.copyfile(landing/'annotations.json',root/'annotations.json')
    for f in ['pose_linkage.py','pose_linkage_review.html','landing_ablation.py','court_jump.py']:
        shutil.copyfile(Path(__file__).with_name(f),root/'source'/f)


def extract(wham, cid, track_id, lo, hi, plan):
    front = read(wham/cid/'frontend.json')
    cache = wham/cid/cid
    tracks = joblib.load(cache/'tracking_results.pth')
    output = joblib.load(cache/'wham_output.pkl')
    count = hi-lo+1
    ankle, mesh = np.full((count,2),np.nan), np.full((count,2),np.nan)
    feet = np.full((count,2,2),np.nan)
    segments = np.full(count,-1)
    for seg in front['segments']:
        if seg['mot_id'] != track_id:
            continue
        sid = seg['segment_id']
        val, tr = output[sid], tracks[sid]
        assert np.array_equal(val['frame_ids'], tr['frame_id'])
        for i, local in enumerate(val['frame_ids']):
            # 缓存局部零基 + wham plan原片起帧 == 投影原片零基。
            assert 0 <= local < count and segments[local] == -1
            kp = np.asarray(tr['keypoints'][i])[15:17]
            good = kp[:,2] > plan['keypoint_confidence']
            if good.any():
                kept = kp[good,:2]
                ankle[local] = kept[np.argmax(kept[:,1])]
            uv = project_camera(val['verts'][i,plan['foot_vertex_ids']])
            mesh[local] = uv[np.argmax(uv[:,1])]
            # 官方接触通道顺序：左足两点、右足两点；各足图像最低点。
            feet[local] = [p[np.argmax(p[:,1])] for p in (uv[:2],uv[2:])]
            segments[local] = sid
    return ankle, mesh, feet, segments


def to_world(points, data, lo):
    result = np.full_like(points,np.nan)
    for i, p in enumerate(points):
        if np.isfinite(p).all():
            result[i] = project(np.linalg.inv(data['frames'][lo+i]['h_world_image_960']),np.atleast_2d(p)/2).reshape(p.shape)
    return result


def fixed_replacement(raw, points_world, ann, lo, fps, config):
    replacement = raw.copy()
    for side in ['pre','post']:
        pts = [p for p in ann['points'] if (p['frame']<=ann['takeoff'] if side=='pre' else p['frame']>=ann['landing'])]
        fit = [p['frame'] for p in pts if p['role']=='fit']
        xy = points_world[np.array(fit)-lo]
        if not np.isfinite(xy).all():
            return None, '指定拟合帧脚点缺失，不使用人工点补齐'
        frames = np.arange(min(p['frame'] for p in pts),max(p['frame'] for p in pts)+1)
        replacement[frames-lo] = linear_points(fit,xy,frames)
    return reconstruct(replacement,ann['takeoff']-lo,ann['landing']-lo,fps,config), None


def automatic_track(raw, candidates, fps, config):
    clean = raw.copy()
    for c in candidates:
        a,b = c['takeoff_local'], c['landing_local']
        clean[a:b+1] = np.linspace(raw[a],raw[b],b-a+1)
    result = smooth_track(clean,fps,config)
    for c in candidates:
        a,b = c['takeoff_local'],c['landing_local']
        result[a:b+1] = np.linspace(result[a],result[b],b-a+1)
    return result


def evidence(root, event, data):
    cap = cv2.VideoCapture(str(root/'clips'/event['clip']/'input.mp4'))
    a,b = event['reviewed']['takeoff'],event['reviewed']['landing']
    frames = [a-2,a,(a+b)//2,b-2,b,b+2]
    tiles=[]
    for f in frames:
        cap.set(cv2.CAP_PROP_POS_FRAMES,f)
        ok, im = cap.read()
        if not ok: raise ValueError(f'无法读取{f}')
        p=next(p for p in data['frames'][f]['players'] if p['id']==event['track_id'])
        x,y,w,h = np.array(p['bbox'])*2
        x0,y0=max(0,int(x+w/2)-150),max(0,int(y+h)-180)
        crop=im[y0:y0+240,x0:x0+300].copy()
        for key,color in [('E',(100,220,100)),('F',(255,210,70))]:
            point=event['auto_image'][key][f-event['valid_frames'][0]]
            if point:
                loc=tuple((np.array(point)-[x0,y0]).astype(int))
                cv2.drawMarker(crop,loc,color,cv2.MARKER_CROSS,16,2)
        obs=next((o for o in event['observations'] if o['frame']==f),None)
        if obs:
            cv2.circle(crop,tuple((np.array(obs['image_1920'])-[x0,y0]).astype(int)),6,(230,130,240),2)
        crop=cv2.copyMakeBorder(crop,28,0,0,0,cv2.BORDER_CONSTANT)
        cv2.putText(crop,f'f{f}  E:ankle F:foot',(6,20),cv2.FONT_HERSHEY_SIMPLEX,.5,(255,255,255),1)
        tiles.append(crop)
    cap.release()
    cv2.imwrite(str(root/'evidence'/f'{event["id"]}.jpg'),cv2.vconcat([cv2.hconcat(tiles[:3]),cv2.hconcat(tiles[3:])]))


def run(root):
    plan=read(root/'plan.json')
    baseline=read(Path(plan['landing_source'])/'results.json')
    wham=Path(plan['wham_source'])
    wplan=read(wham/'plan.json')
    result={'protocol':plan['protocol'],'quality_approved':False,'contact_probability_available':False,'events':[]}
    for base in baseline['events']:
        cid=base['clip']; lo,hi=base['valid_frames']; fps=base['fps']
        wp=next(c for c in wplan['clips'] if c['id']==cid)
        assert [wp['start_frame'],wp['end_frame']]==[lo,hi]
        data=read(root/'clips'/cid/'projection.json');ann=base['reviewed']
        ankle,mesh,feet,segments=extract(wham,cid,base['track_id'],lo,hi,plan)
        ew,fw,feetw=[to_world(p,data,lo) for p in [ankle,mesh,feet]]
        # 不跨MOT连续段求脚速。
        feet_speed_input=feetw.copy()
        feet_speed_input[np.r_[False,np.diff(segments)!=0]]=np.nan
        speed,candidates,rejected=speed_candidates(feet_speed_input,fps,plan['detector'])
        raw=np.array([p if p else [np.nan,np.nan] for p in base['raw']])
        methods={'D':np.array([p if p else [np.nan,np.nan] for p in base['methods']['D']])}; failures={}
        for key,points in [('E',ew),('F',fw)]:
            xy,error=fixed_replacement(raw,points,ann,lo,fps,plan['filter'])
            if error: failures[key]=error
            else: methods[key]=xy
        methods['G']=automatic_track(fw,candidates,fps,plan['filter'])
        scores={}
        start,end=base['scores']['D']['common_landing_window']['frames']
        for key,xy in methods.items():
            errors=[float(np.linalg.norm(xy[p['frame']-lo]-p['world'])) for p in base['observations'] if p['role']=='holdout']
            scores[key]={'holdout_contact_proxy':{'count':len(errors),'mean_m':float(np.mean(errors))},
                         'common_landing_window':{'frames':[start,end], 'max_velocity_change_m_s':float(np.linalg.norm(np.diff(xy[start-lo:end-lo+1],n=2,axis=0)*fps,axis=1).max())},
                         'holdout_errors_m':errors}
        assert abs(scores['D']['holdout_contact_proxy']['mean_m']-base['scores']['D']['holdout_contact_proxy']['mean_m'])<1e-9
        det=[]
        for c in candidates:
            a,b=c['takeoff_local']+lo,c['landing_local']+lo
            overlap=max(0,min(b,ann['landing'])-max(a,ann['takeoff']))
            det.append({**c,'takeoff':a,'landing':b,'overlaps_reviewed_event':overlap>0,
                        'takeoff_difference_frames':a-ann['takeoff'],'landing_difference_frames':b-ann['landing']})
        event={**base,'methods':{k:finite_list(v) for k,v in methods.items()},'scores':scores,
               'auto_image':{'E':finite_list(ankle),'F':finite_list(mesh)},
               'speed_proxy':[float(s) if np.isfinite(s) else None for s in speed],
               'candidates':det,'rejected_candidates':rejected,'failures':failures,
               'coverage':{'frames':hi-lo+1,'ankle':int(np.isfinite(ankle[:,0]).sum()),'mesh':int(np.isfinite(mesh[:,0]).sum())}}
        result['events'].append(event);evidence(root,event,data)
        print(json.dumps({'id':base['id'],'scores':scores,'candidates':det},ensure_ascii=False),flush=True)
    write(root/'results.json',result)
    shutil.copyfile(Path(__file__).with_name('pose_linkage_review.html'),root/'review/index.html')
    shutil.copyfile(Path(__file__).resolve().parents[2]/'review_tools/client.js',root/'review/client.js')
    if not (root/'review/approval.json').exists():
        write(root/'review/approval.json',{'status':'pending','human_approved':False,'expansion_decision':'pending',
              'events':{e['id']:{'decision':'pending','notes':''} for e in result['events']}})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment',type=Path,required=True)
    parser.add_argument('--landing',type=Path)
    parser.add_argument('--wham',type=Path)
    parser.add_argument('stage',choices=['prepare','run'])
    args=parser.parse_args()
    if args.stage=='prepare': prepare(args.experiment.resolve(),args.landing.resolve(),args.wham.resolve())
    else: run(args.experiment.resolve())
