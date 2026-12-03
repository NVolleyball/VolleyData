"""整分网前遮挡分层对照，协议vnl_rally_tracking_v2。

先prepare冻结输入、参数与源码，再features/run/report。所有输出只写experiment；
B0原封装，L1保留MOT分配，L2纯段离线一对一关联，不用人工身份/起落修正。
"""
import argparse
import copy
import json
import os
import shutil
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np

from court_jump import project
from rally_tracking import read, write
from rally_occlusion_features import probe_ocr
from rally_occlusion_algorithms import overlap_flags, detect_gap, reconstruct, split_tracklets, connect_global

ROOT=Path(__file__).resolve().parents[2]
METHODS=['B0','L1','L2A','L2B']


def configuration(protocol='vnl_rally_tracking_v2'):
    cfg = {
        'overlap':{'iou_threshold':.45,'ioa_threshold':.8},
        'features':{'device':'cuda:0','threads':4,'batch_size':64,'regions':[[0,.25],[.2,.6],[.55,1]],
                    'hist_bins':[8,4,4],'texture_grid':[8,8],'hist_weight':.75,'texture_weight':.25,
                    'ocr_stride_frames':10,'jersey_crop':[.18,.2,.82,.62],'ocr_min_width':18,'ocr_min_height':24,
                    'ocr_min_sharpness':40,'ocr_scale':3,'ocr_psm':7,'ocr_max_digits':2,'ocr_min_confidence':.85},
        'detector':{'context_seconds':.2,'min_seconds':.2,'max_seconds':1.2,'min_foot_lift_body':.08,
                    'min_hip_lift_body':.06,'max_lift_body':.85,'max_fit_rmse_body':.06,'min_fit_gain':.35,
                    'contact_threshold':.5,'min_low_contact_fraction':.35,'separation_seconds':.12,
                    'max_gap_frames':5,'min_valid_fraction':.75,'min_context_frames':3,'min_duration_frames':5,
                    'hip_confidence':.3,'score_error_floor':.02},
        'grounding':{'anchor_seconds':.2,'min_ground_frames':3,'contact_mean_min':.35,'contact_peak_min':.55,
                     'contact_frame_min':.3,'min_reid_frames':3,'reid_cosine_max':.28,'anchor_huber_m':.15,
                     'anchor_max_rmse_m':.25,'max_ground_speed_m_s':8,'huber_iterations':3},
        'connector':{'overlap_bridge_frames':2,'split_gap_frames':5,'appearance_window_frames':5,
                     'appearance_split_cosine':.25,'velocity_window_frames':5,'min_velocity_frames':3,
                     'max_speed_m_s':8,'net_x_m':9,'min_link_frames':3,'max_gap_seconds':2.,'max_distance_m':6.,
                     'position_slack_m':.5,'reid_max':.4,'region_hist_dimensions':128,
                     'motion_slack_m':1.,'motion_uncertainty_m_s':3.,'ambiguity_margin':.04,'unmatched_cost':.65,
                     'weights_A':{'reid':1.,'distance':.25,'color':.2,'gap':.1,'local':0.,'motion':0.},
                     'weights_B':{'reid':1.,'distance':.25,'color':.2,'gap':.1,'local':.45,'motion':.25},
                     'ocr_min_confidence':.85,'ocr_min_votes':2,'ocr_vote_fraction':.8,'ocr_agreement_bonus':.12},
        'filter':{'order':5,'cutoff_hz':1.3,'gap_fill_max_frames':0,'edge_pad_frames':20},
        'policy':{'legacy_event_guard':True,'interpolate_unknown_identity':False,'overlap_output_null':True,
                  'reference_annotations_in_inference':False,'link_discard_short_segments':False,
                  'baseline_slots':'沿用B0名额，L2仅第一纯段作为种子；其余无种子链为U编号，不强配名额',
                  'signal_source':'复用自动缓存未修正raw/contact/pose_signal；重新硬门控和重建；WHAM关键点置信来自只读tracking缓存',
                  'candidate_guard':'未被新扫描覆盖的旧事件作为独立保守候选重新门控；全部保留来源，绝不沿用旧corrected位置',
                  'local_feature':'三分区HSV平方根直方图＋归一化灰度空间纹理；不是局部OSNet模型'},
    }


    if protocol=='vnl_rally_tracking_v2_1':
        cfg['overlap'].update(same_side_only=True,net_x_m=9,ioa_threshold=.85,ioa_min_iou=.30,
                              cross_net_extreme_iou=.85,transient_neighbor_frames=2,single_frame_severe_iou=.55)
        cfg['connector'].update(temporal_competition_only=True,max_connect_iterations=8)
        cfg['grounding'].update(contact_policy='broadcast_relative',anchor_search_shift_frames=3,
            contact_mean_floor=.08,contact_peak_floor=.20,relative_contact_lift_min=.03,
            anchor_weight_floor=.1,air_middle_fraction=[.25,.75],landing_return_enabled=True,
            return_min_ground_frames=3,return_min_air_frames=3,return_max_ground_trend_body_s=.25,
            return_peak_quantile=.9,return_amplitude_floor_body=.08,return_step_floor_body=.15,
            return_step_ratio_max=.8,return_min_lift_body=.12,return_fraction_min=.12,
            risk_overlap_run_frames=4,risk_landing_adjacency_frames=2,risk_reid_cosine_max=.18,risk_return_ratio_max=.55)
        for key in ['contact_mean_min','contact_peak_min','contact_frame_min']:cfg['grounding'].pop(key)
        cfg['features']['torso']={'keypoint_min_confidence':.35,'shoulder_ratio_min':.35,'shoulder_ratio_max':1.6,
            'height_bbox_min':.12,'height_bbox_max':.65,'verticality_min':.55,'bbox_margin_fraction':.15,
            'crop_width_fraction':.85,'crop_vertical_fractions':[.12,.85],'min_crop_pixels':4}
        cfg['policy'].update(baseline_slots='沿用B0名额，L2取时间最早且满足min_link_frames的纯段为种子，前置微段与无种子链保留U编号',ambiguity='只比较时间区间重叠的真实前驱/后继，未匹配代价仅作绝对上限',
            same_side='全MOT稳健球场侧别；隔网重叠另记，单帧轻擦阈值不切纯',
            landing='相对/绝对接触支持＋回落基线硬检查＋同侧长遮挡风险下更严ReID/回落检查')
    elif protocol!='vnl_rally_tracking_v2':raise ValueError(protocol)
    return cfg


def prepare(root, paths, previous=None, protocol='vnl_rally_tracking_v2_1'):
    if (root/'plan.json').exists():raise ValueError('已有冻结plan，使用features/run/report续跑')
    for sub in ['inputs','clips','source','features','review','logs']:(root/sub).mkdir(parents=True,exist_ok=True)
    baseline=read(paths['baseline']/'results.json');oldplan=read(paths['baseline']/'plan.json')
    cfg=configuration(protocol);plan={'protocol':protocol,'paths':{k:str(v.resolve()) for k,v in paths.items()},
        'clips':[{k:c[k] for k in ['id','title','fps','frames','main_shot']} for c in baseline['clips']],
        'reid_checkpoint':str(Path(os.environ['VOLLEY_DATA_ROOT'])/'shared_assets/volley3d/models/deep_eiou_sports_osnet.pth.tar-60'),
        'feature_python':str(ROOT/'external-data/volley3d/envs/core/bin/python'),'ocr':probe_ocr(),**cfg,
        'previous_experiment':str(previous.resolve()) if previous else None,
        'methods':METHODS,'quality_approved':False,'repo_head':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
        'metrics':'主镜头分母固定12×帧数；B0/L1名额及L2已锚定名额覆盖，U链另报，不计入12人覆盖。无身份真值，不报告准确率。',
        'source_version':'source/为冻结实现，source-final/为运行及验证实现；修复实现错误保留变更说明，参数不事后调优',
        'audit_only':{'18949_r143':{'net_frames':[147,151,160,170,175,185,194],'jump_window':[135,210],
                                  'focus_slots':['L2','L3'],'focus_original_mot':[8,9],'fragment_frames':[275,285,297,310]},
                      '16121_r001':{'frames':[145,150,160,168,180,200]}},
        'limitations':['两段已见开发数据，无逐帧身份/位置真值','OSNet同队制服外观有限；高重叠拒止可能降低可用覆盖',
                       '框底物理门控受跳跃与相机误差影响','不重跑人体模型，WHAM本身串人无法由ID映射完全消除']}
    if not Path(plan['reid_checkpoint']).is_file():raise FileNotFoundError(plan['reid_checkpoint'])
    for c in baseline['clips']:
        folder=root/'clips'/c['id'];folder.mkdir(exist_ok=True)
        for name in ['input.mp4','tracks.txt']:(folder/name).symlink_to((paths['baseline']/'clips'/c['id']/name).resolve())
        rows=np.loadtxt(folder/'tracks.txt',delimiter=',',ndmin=2);obs=[]
        for r in rows:
            f=int(r[0])-1
            if not c['main_shot'][0]<=f<=c['main_shot'][1] or str(f) not in c['homographies']:continue
            x,y,w,h=r[2:6]/2;xy=project(np.linalg.inv(c['homographies'][str(f)]),[[x+w/2,y+h]])[0]
            obs.append({'frame':f,'mot_id':int(r[1]),'bbox':[x,y,w,h],'xy':xy.tolist(),'feature_index':len(obs)})
        overlap_flags(obs,cfg['overlap'])
        write(root/'inputs'/f'{c["id"]}.json',{'observations':obs,'homographies':c['homographies']})
    write(root/'plan.json',plan)
    for name in ['rally_occlusion_repair.py','rally_occlusion_features.py','rally_occlusion_algorithms.py',
                 'rally_occlusion_report.py','rally_occlusion_repair_review.html','test_rally_occlusion_repair.py',
                 'test_rally_occlusion_repair_review.cjs','test_rally_occlusion_v21.py','verify_rally_occlusion_repair.py','auto_grounding.py','rally_tracking.py','court_jump.py','landing_ablation.py']:
        p=Path(__file__).with_name(name)
        if p.exists():shutil.copyfile(p,root/'source'/name)
    write(root/'logs/ocr-probe.json',plan['ocr'])
    print('已冻结协议、输入、OCR探测和参数',root/'plan.json',flush=True)


def body_cache(root,plan,clip,observations):
    """读取既有脚/髋信号，不读取人工事件；不加载庞大verts或重跑WHAM。"""
    import joblib
    cid=clip['id'];dest=root/'inputs'/f'{cid}-body.npz'
    if dest.exists():return dict(np.load(dest))
    paths={k:Path(v) for k,v in plan['paths'].items()}
    auto=next(c for c in read(paths['grounding']/'inference.json')['clips'] if c['id']==cid)
    front=read(paths['wham']/cid/'frontend.json');tracking=joblib.load(paths['wham']/cid/cid/'tracking_results.pth')
    conf={}
    for s in front['segments']:
        tr=tracking[s['segment_id']]
        for i,kp in zip(tr['frame_id'],tr['keypoints']):conf[s['mot_id'],int(i)]=float(np.min(kp[11:13,2]))
    n=len(observations);raw=np.full((n,2),np.nan);q=raw.copy();contact=np.full((n,4),np.nan);hip_conf=np.zeros(n);height=np.ones(n)
    lookup={t['id']:t for t in auto['tracks']}
    for i,o in enumerate(observations):
        t=lookup.get(o['mot_id'])
        if t is None:continue
        lo,hi=t['valid_frames'];j=o['frame']-lo
        if not 0<=j<=hi-lo:continue
        heights=[v['bbox'][3]*2 for v in observations if v['mot_id']==o['mot_id'] and lo<=v['frame']<=hi]
        height[i]=float(np.median(heights))
        raw[i]=t['raw'][j] if t['raw'][j] else [np.nan]*2
        q[i]=np.array(t['pose_signal'][j] if t['pose_signal'][j] else [np.nan]*2)*height[i]
        contact[i]=t['contact'][j] if t['contact'][j] else [np.nan]*4
        hip_conf[i]=conf.get((o['mot_id'],j),0)
    np.savez_compressed(dest,raw=raw,q=q,contact=contact,hip_conf=hip_conf,height=height)
    return dict(np.load(dest))


def signal_track(rows,features,body,clip,all_observations=None):
    n=clip['frames'];track={'raw':np.full((n,2),np.nan),'q':np.full((n,2),np.nan),'contact':np.full((n,4),np.nan),
                           'features':np.full((n,512),np.nan),'hip_conf':np.zeros(n),'untrusted':np.zeros(n,bool),'same_side_untrusted':np.zeros(n,bool),'fps':clip['fps']}
    track['foreign_subject'] = np.zeros(n,bool)
    heights=[body['height'][o['feature_index']] for o in rows if np.isfinite(body['q'][o['feature_index']]).all()]
    height=float(np.median(heights)) if heights else 1
    for o in rows:
        f,i=o['frame'],o['feature_index']
        track['foreign_subject'][f] = bool(o.get('roster_rejection'))
        track['raw'][f]=body['raw'][i] if np.isfinite(body['raw'][i]).all() else o['xy']
        track['q'][f]=body['q'][i]/height;track['contact'][f]=body['contact'][i]
        track['hip_conf'][f]=body['hip_conf'][i];track['features'][f]=features[i];track['untrusted'][f]=o['untrusted'];track['same_side_untrusted'][f]=o['untrusted'] and o.get('same_side_risk',True)
    if rows and all_observations:
        ordered=sorted(rows,key=lambda o:o['frame']);owned={o['frame'] for o in rows};aliases={o['mot_id'] for o in rows}
        for o in all_observations:
            f=o['frame']
            if ordered[0]['frame']<=f<=ordered[-1]['frame'] and f not in owned and o['mot_id'] in aliases and (o['untrusted'] or o.get('roster_rejection')):
                before=next((x for x in reversed(ordered) if x['frame']<f),None)
                after=next((x for x in ordered if x['frame']>f),None)
                if o['mot_id'] in {x['mot_id'] for x in [before,after] if x}:
                    track['untrusted'][f]=True
                    track['foreign_subject'][f] |= bool(o.get('roster_rejection'))
                    track['same_side_untrusted'][f]|=o.get('same_side_risk',True)
    track['untrusted'] |= track['foreign_subject']
    return track


def legacy_candidates(rows,auto,events):
    """保守地重审旧候选，防止因拒止导致扫描漏掉后将其当作普通地面。"""
    keys={(o['frame'],o['mot_id']) for o in rows};out=[]
    for tr in auto['tracks']:
        for e in tr['events']:
            a,b=e['takeoff'],e['landing'];mid=tr['id']
            if not any((f,mid) in keys for f in range(a,b+1)):continue
            if any(a<s['b'] and b>s['a'] for s in events):continue
            # 纯段链没有覆盖两端时也保留拒绝候选，只有实际观测区间被该链显示。
            out.append({'a':a,'b':b,'score':e.get('score',0),'source':'legacy_safety_candidate','original_mot_id':mid})
    # 同一重连身份可能从不同MOT获得相邻重复候选，按分数做一致的区间去重。
    selected=[]
    for e in sorted(out,key=lambda e:e['score'],reverse=True):
        if not any(e['a']<s['b'] and e['b']>s['a'] for s in selected):selected.append(e)
    return selected


def compile_identity(label,side,rows,features,body,clip,auto,plan,homographies,links,all_observations=None):
    track=signal_track(rows,features,body,clip,all_observations);events,diagnostic=detect_gap(track,plan['detector'])
    if plan['policy']['legacy_event_guard']:events+=legacy_candidates(rows,auto,events)
    events.sort(key=lambda e:e['a']);xy,events,rejected=reconstruct(track,events,plan['grounding'],plan['filter'])
    observations={o['frame']:o for o in rows};states=[];lo,hi=clip['main_shot']
    accepted=np.zeros(clip['frames'],bool)
    for e in events:
        if e['status']=='corrected':accepted[e['a']:e['b']+1]=True
    for f in range(clip['frames']):
        o=observations.get(f);point=xy[f];method='unavailable';status='missing'
        if f<lo or f>hi:status='outside_main_shot';point=np.array([np.nan]*2)
        elif o:
            if o.get('roster_rejection'):status='ground_rejected';method='rejected';point=np.array([np.nan]*2)
            elif o['untrusted']:status='occlusion_untrusted';method='rejected';point=np.array([np.nan]*2)
            elif rejected[f]:status='ground_rejected';method='rejected'
            else:status='observed';method='air' if accepted[f] else ('pose' if np.isfinite(body['raw'][o['feature_index']]).all() else 'bbox')
        elif accepted[f] and np.isfinite(point).all():status='interpolated';method='air_estimate'
        else:point=np.array([np.nan]*2)
        finite=np.isfinite(point).all();uv=project(np.array(homographies[str(f)]),[point])[0].tolist() if finite and str(f) in homographies else None
        i=o['feature_index'] if o else None
        states.append({'frame':f,'status':status,'method':method,'xy':point.tolist() if finite else [None,None],
                       'image_ground':uv,'bbox':o['bbox'] if o else None,'mot_id':o['mot_id'] if o else None,
                       'same_side_iou':o.get('same_side_iou',0) if o else 0,'cross_net_iou':o.get('cross_net_iou',0) if o else 0,
                       'max_iou':o['max_iou'] if o else 0,'max_ioa':o['max_ioa'] if o else 0,'conflicts':o['conflicts'] if o else [],
                       'contact':float(np.max(body['contact'][i])) if i is not None and np.isfinite(body['contact'][i]).all() else None,
                       'pose_signal':track['q'][f].tolist() if np.isfinite(track['q'][f]).all() else None})
    # 帧间外观突变诊断仅用于图表；不改变已冻结的关联。
    window=plan['connector']['appearance_window_frames']
    for f,s in enumerate(states):
        left=track['features'][max(0,f-window):f];right=track['features'][f:min(len(states),f+window)]
        left=left[np.isfinite(left).all(axis=1)];right=right[np.isfinite(right).all(axis=1)]
        from rally_occlusion_features import unit
        s['reid_change']=float(np.clip(1-unit(left.mean(axis=0))@unit(right.mean(axis=0)),0,2)) if len(left) and len(right) else None
    return {'id':label,'side':side,'aliases':sorted({o['mot_id'] for o in rows}),'links':links,'events':events,'states':states,
            'detection_diagnostic':diagnostic,'counts':dict(Counter(s['status'] for s in states[lo:hi+1])),
            'methods':dict(Counter(s['method'] for s in states[lo:hi+1]))}


def summary(result, clip):
    lo,hi=clip['main_shot'];players=result['players'];states=[s for p in players for s in p['states'][lo:hi+1]]
    events=[e for p in players for e in p['events']]
    return {'all_12_observed_frames':sum(all(p['states'][f]['bbox'] is not None for p in players) for f in range(lo,hi+1)),
            'all_12_position_frames':sum(all(p['states'][f]['xy'][0] is not None for p in players) for f in range(lo,hi+1)),
            'minimum_observed_slots':min(sum(p['states'][f]['bbox'] is not None for p in players) for f in range(lo,hi+1)),
            'expected_player_frames':12*(hi-lo+1),'observed_player_frames':sum(s['bbox'] is not None for s in states),
            'position_player_frames':sum(s['xy'][0] is not None for s in states),'overlap_rejected_player_frames':sum(s['status']=='occlusion_untrusted' for s in states),
            'events':len(events),'corrected_events':sum(e['status']=='corrected' for e in events),
            'event_statuses':dict(Counter(e['status'] for e in events)),
            'event_rejection_reasons':dict(Counter(r for e in events for r in e.get('rejection_reasons',[]))),
            'event_sources':dict(Counter(e.get('source','v1') for e in events)),
            'unassigned_chains':len(result.get('unassigned',[])),
            'unassigned_event_statuses':dict(Counter(e['status'] for p in result.get('unassigned',[]) for e in p['events'])),
            'appearance_cuts':len(result.get('appearance_cuts',[])),
            'unassigned_observations':sum(sum(s['bbox'] is not None for s in p['states']) for p in result.get('unassigned',[])),
            'pure_segments':result.get('association',{}).get('pure_segments',0),
            'accepted_links':len(result.get('association',{}).get('accepted',[])),
            'cross_mot_links':sum(e['from_mot']!=e['to_mot'] for e in result.get('association',{}).get('accepted',[])),
            'ambiguity_rejected_links':sum(e['reason']=='ambiguity_rejected' for e in result.get('association',{}).get('rejected',[])),
            'all_removed_overlap_observations':len(result.get('removed_observations',[]))}


def choose_seeds(segments,players,cfg):
    seeds={}
    for p in players:
        candidates=[s for s in segments if s['mot_id']==p['aliases'][0] and s['side']==p['side']]
        if cfg.get('temporal_competition_only'):
            # 小于连接最小观测数的碎片不能占据一个永远无法续接的名额。
            candidates=[s for s in candidates if len(s['observations'])>=cfg['min_link_frames']]
        if candidates:seeds[min(candidates,key=lambda s:s['first'])['id']]=p['id']
    return seeds


def sample_resources(root,stage):
    r=subprocess.run(['nvidia-smi','--query-gpu=index,memory.used,utilization.gpu','--format=csv,noheader,nounits'],capture_output=True,text=True)
    with (root/'resources.jsonl').open('a') as f:f.write(json.dumps({'time':time.strftime('%Y-%m-%d %H:%M:%S'),'stage':stage,'loadavg':os.getloadavg(),'gpu':r.stdout.strip().splitlines()})+'\n')


def run(root):
    plan=read(root/'plan.json');base=read(Path(plan['paths']['baseline'])/'results.json')
    auto_all=read(Path(plan['paths']['grounding'])/'inference.json');results={'protocol':plan['protocol'],'clips':[],'quality_approved':False}
    last_sample=time.monotonic();sample_resources(root,'run_start')
    for clip in plan['clips']:
        cid=clip['id'];b=copy.deepcopy(next(c for c in base['clips'] if c['id']==cid));inp=read(root/'inputs'/f'{cid}.json');obs=inp['observations']
        features=np.load(root/'features'/f'{cid}.npz');emb=features['global_reid'];regions=features['regions']
        assert np.array_equal(features['keys'],[[o['frame'],o['mot_id']] for o in obs])
        body=body_cache(root,plan,clip,obs);auto=next(c for c in auto_all['clips'] if c['id']==cid);variants={}
        # B0 逐状态/事件不改；诊断放旁路，不覆写原基线字段。
        variants['B0']={'players':copy.deepcopy(b['players']),'unassigned':[],'source_protocol':'vnl_rally_tracking_v1'}
        variants['B0']['summary']=summary(variants['B0'],clip)
        players=[]
        for p in b['players']:
            rows=[o for o in obs if any(s['frame']==o['frame'] and s['mot_id']==o['mot_id'] for s in p['states'])]
            players.append(compile_identity(p['id'],p['side'],rows,emb,body,clip,auto,plan,inp['homographies'],p['links'],obs))
        variants['L1']={'players':players,'unassigned':[]};variants['L1']['summary']=summary(variants['L1'],clip)
        jersey=read(root/'features'/f'{cid}-jersey.json')
        segments,split=split_tracklets(obs,emb,regions,jersey,plan['connector'],clip['fps'])
        seeds=choose_seeds(segments,b['players'],plan['connector'])
        for method in ['L2A','L2B']:
            chains,association=connect_global(segments,clip['fps'],plan['connector'],method=='L2B',seeds)
            players=[];unassigned=[];chain_log=[]
            for k,ids in enumerate(chains):
                labels=[seeds[i] for i in ids if i in seeds];label=labels[0] if labels else f'U{k+1:03d}'
                rows=sorted([o for i in ids for o in segments[i]['observations']],key=lambda o:o['frame'])
                assert len({o['frame'] for o in rows})==len(rows)
                links=[e for e in association['accepted'] if e['from'] in ids]
                player=compile_identity(label,segments[ids[0]]['side'],rows,emb,body,clip,auto,plan,inp['homographies'],links,obs)
                (players if labels else unassigned).append(player)
                chain_log.append({'id':label,'segments':ids,'first':rows[0]['frame'],'last':rows[-1]['frame']})
            # 首段不存在时保留空名额；没有把U链自动挂回旧MOT名额。
            for p in b['players']:
                if not any(x['id']==p['id'] for x in players):
                    players.append(compile_identity(p['id'],p['side'],[],emb,body,clip,auto,plan,inp['homographies'],[],obs))
            players.sort(key=lambda p:p['id']);association['pure_segments']=len(segments);association['chains']=chain_log
            association['segments']=[{key:(value.tolist() if isinstance(value,np.ndarray) else value) for key,value in s.items() if key not in ['observations','embedding','regions']} for s in segments]
            variants[method]={'players':players,'unassigned':unassigned,'association':association,
                              'removed_observations':split['removed_observations'],'appearance_cuts':split['appearance_cuts']}
            variants[method]['summary']=summary(variants[method],clip)
        result={**clip,'variants':variants,'observations':obs,'homographies':inp['homographies']}
        write(root/'clips'/cid/'result.json',result);results['clips'].append(result)
        for method,v in variants.items():print(json.dumps({'clip':cid,'method':method,**v['summary']},ensure_ascii=False),flush=True)
        if time.monotonic()-last_sample>=300:sample_resources(root,cid);last_sample=time.monotonic()
    write(root/'results.json',results);sample_resources(root,'run_complete')
    validate(root,results,base)


def validate(root,results,baseline):
    checks=[]
    for c in results['clips']:
        b=next(x for x in baseline['clips'] if x['id']==c['id'])
        assert c['variants']['B0']['players']==b['players'];checks.append(f'{c["id"]}: B0逐状态及事件与归档一致')
        for name,v in c['variants'].items():
            assert len(v['players'])==12
            owned={}
            for p in v['players']+v.get('unassigned',[]):
                assert len(p['states'])==c['frames']
                for s in p['states']:
                    if s['bbox'] is not None:
                        key=s['frame'],s['mot_id'];assert key not in owned,(key,p['id'],owned.get(key));owned[key]=p['id']
                    if s['status'] in ['occlusion_untrusted','ground_rejected','outside_main_shot']:
                        assert s['xy']==[None,None],(name,p['id'],s)
                if name!='B0':
                    for e in p['events']:
                        if e['status']=='corrected':
                            assert e['reid_distance']<=read(root/'plan.json')['grounding']['reid_cosine_max']
                            assert not e['rejection_reasons']
            if name in ['L2A','L2B']:
                removed={(o['frame'],o['mot_id']) for o in v['removed_observations']}
                original={(o['frame'],o['mot_id']) for o in c['observations']}
                assert not removed&set(owned);assert removed|set(owned)==original
            checks.append(f'{c["id"]}/{name}: 全片状态长度、观测唯一归属、拒止空值、纯段分区守恒通过')
    write(root/'validation.json',{'checks':checks,'quality_approved':False})


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--experiment',type=Path,required=True)
    p.add_argument('stage',choices=['prepare','features','run','report'])
    for name in ['baseline','grounding','wham','calibration']:p.add_argument('--'+name,type=Path)
    p.add_argument('--previous',type=Path,help='只读复用首轮特征并生成协议间对照')
    a=p.parse_args();root=a.experiment.resolve();root.relative_to(ROOT/'experiments')
    os.environ['TMPDIR']=os.environ['VOLLEY_TMP_ROOT']
    if (root/'plan.json').exists() and read(root/'plan.json')['protocol']!='vnl_rally_tracking_v2_1':
        raise ValueError('旧协议实验只读保留；请使用对应Git版本在另一个输出目录复现，不在原目录运行新版入口')
    if a.stage=='prepare':
        archive=Path(os.environ['VOLLEY_DATA_ROOT'])/'Archived/eval'
        names={'baseline':'20261202_game_state_rally_tracking','grounding':'20261202_game_state_auto_grounding',
               'wham':'20261202_pose_motion_wham_mot','calibration':'20261201_game_state_court_jump'}
        previous=(a.previous or ROOT/'experiments/20261203_game_state_rally_occlusion_repair').resolve()
        if root==previous:raise ValueError('新输出目录必须不同于首轮只读目录')
        prepare(root,{k:(getattr(a,k) or archive/n).resolve() for k,n in names.items()},previous)
    elif a.stage=='features':
        plan=read(root/'plan.json');sample_resources(root,'features_start')
        # core只负责图像处理；WHAM解释器导出已有关键点为轻量npz，不向core安装joblib。
        from rally_occlusion_features import keypoint_lookup
        for clip in plan['clips']:
            cache=root/'inputs'/f'{clip["id"]}-keypoints.npz'
            if not cache.exists():
                values=keypoint_lookup(plan,clip);keys=sorted(values)
                np.savez_compressed(cache,keys=np.array(keys),keypoints=np.array([values[k] for k in keys]))
        subprocess.run([plan['feature_python'],str(Path(__file__).with_name('rally_occlusion_features.py')),'--experiment',str(root)],check=True)
        sample_resources(root,'features_complete')
    elif a.stage=='run':run(root)
    else:
        from rally_occlusion_report import report
        report(root)


if __name__=='__main__':main()
