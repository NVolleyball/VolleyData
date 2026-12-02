"""整分全员轨迹：复用MOT/标定/自动脚点，固定每侧6身份并显式保留缺失状态。

prepare冻结输入与协议；run自动扩展同一主镜头、选择名额、关联碎片、汇总；
report生成全片视频、全场图、逐帧状态和远程审阅。不把12个名额当作12个观测。
"""
import argparse
import json
import shutil
import subprocess
from collections import Counter
from pathlib import Path

import cv2
import numpy as np
from scipy.optimize import linear_sum_assignment

from court_jump import camera_motion, project
from landing_ablation import finite_list, smooth_track

ROOT = Path(__file__).resolve().parents[2]


def read(p):
    return json.loads(p.read_text())


def write(p, value):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def prepare(root, source, grounding):
    if (root / 'plan.json').exists():
        raise ValueError('配置已存在；续跑run，或使用新目录prepare')
    original = read(source / 'plan.json')
    auto = read(grounding / 'inference.json')
    clips = [c for c in original['clips'] if c['id'] in {x['id'] for x in auto['clips']}]
    plan = {'protocol': 'vnl_rally_tracking_v1', 'source': str(source), 'grounding': str(grounding),
            'clips': clips, 'repo_head': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
            'question': '完整一分内可否维持双方各6个身份、全场同步轨迹；缺失发生在哪里？',
            'selection': '沿用原两片全部原片帧，不按结果替换；人物名额由时长和球场位置自动筛选',
            'config': {'cut_mad_96x54': 40, 'side_slots': 6, 'min_roster_fraction': .15,
                       'court_margin_m': 3, 'link_max_seconds': 1.2, 'link_max_speed_m_s': 6,
                       'link_max_distance_m': 4, 'link_histogram_max_distance': .6,
                       'link_ambiguity_margin': .2, 'fill_max_seconds': .8, 'fill_max_speed_m_s': 8,
                       'pose_bbox_discrepancy_warning_m': 1.5},
            'filter': original['filter'], 'motion': original['motion'],
            'limits': ['无逐帧身份/位置真值；覆盖不是准确率', '原标定仍含人工锚点；前端缓存仍可能串人',
                       '切镜不关联特写人物；未知位置保留空值', '6人约束是排球先验，名额筛选未经过跨视频验证',
                       '旧人体缓存外自动回退框底，明确标记，不声称每帧都有网格足点'],
            'quality_approved': False}
    write(root / 'plan.json', plan)
    for c in clips:
        folder = root / 'clips' / c['id']; folder.mkdir(parents=True, exist_ok=True)
        for name in ['input.mp4', 'tracks.txt']:
            (folder / name).symlink_to((source / 'clips' / c['id'] / name).resolve())
    snap = root / 'source'; snap.mkdir()
    for name in ['rally_tracking.py', 'rally_tracking_review.html', 'court_jump.py', 'landing_ablation.py']:
        shutil.copyfile(Path(__file__).with_name(name), snap / name)


def load_video(path):
    cap = cv2.VideoCapture(str(path)); images = []
    while True:
        ok, im = cap.read()
        if not ok: break
        images.append(cv2.resize(im, (960, 540)))
    cap.release()
    return images


def shot_bounds(images, known, threshold):
    small = [cv2.resize(im, (96, 54)).astype(np.float32) for im in images]
    scores = [0.] + [float(np.abs(a-b).mean()) for a, b in zip(small[1:], small[:-1])]
    cuts = [i for i, d in enumerate(scores) if d > threshold]
    lo, hi = known
    if any(lo < f <= hi for f in cuts):
        raise ValueError('原标定范围内检测到切镜，拒绝跨镜头传播')
    start = max([0] + [f for f in cuts if f <= lo])
    end = min([len(images)] + [f for f in cuts if f > hi])-1
    return start, end, {'cuts': cuts, 'scores': scores}


def extend_camera(images, rows, projection, bounds, config):
    lo, hi = projection['valid_frames']; start, end = bounds
    hs = {f: np.asarray(projection['frames'][f]['h_world_image_960']) for f in range(lo, hi+1)}
    diagnostics = []
    # 只从已知标定向同一镜头的边缘传播；一步失败后余下范围保持缺失。
    for indices, prev in [(range(lo-1, start-1, -1), lo), (range(hi+1, end+1), hi)]:
        for f in indices:
            g0, g1 = [cv2.cvtColor(images[i], cv2.COLOR_BGR2GRAY) for i in [prev, f]]
            m, info = camera_motion(g0, g1, hs[prev], rows[rows[:, 0] == prev+1], rows[rows[:, 0] == f+1], config)
            diagnostics.append({'frame': f, 'valid': m is not None, **info})
            if m is None: break
            hs[f] = m @ hs[prev]; hs[f] /= hs[f][2, 2]; prev = f
    return hs, diagnostics


def tracklets(rows, hs, images, bounds):
    start, end = bounds; output = []
    for mid in sorted(set(rows[:, 1].astype(int))):
        mid = int(mid)
        observations = {}; histograms = []
        for r in rows[rows[:, 1] == mid]:
            f = int(r[0])-1
            if not (start <= f <= end) or f not in hs: continue
            x, y, w, h = r[2:6]/2
            xy = project(np.linalg.inv(hs[f]), [[x+w/2, y+h]])[0]
            observations[f] = {'frame': f, 'bbox': [x,y,w,h], 'xy': xy.tolist(), 'mot_id': mid}
            if f % 5 == 0:
                # 框中央上身颜色，只辅助拒绝碎片拼接；不是ReID准确率证据。
                u0,u1 = np.clip([x+.2*w,x+.8*w],0,960).astype(int)
                v0,v1 = np.clip([y+.2*h,y+.55*h],0,540).astype(int)
                crop = images[f][v0:v1,u0:u1]
                if crop.size:
                    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
                    hist = cv2.calcHist([hsv],[0,1,2],None,[12,4,4],[0,180,0,256,0,256]).ravel()
                    histograms.append(hist / max(hist.sum(),1))
        if observations:
            xy = np.array([o['xy'] for o in observations.values()]); med = np.median(xy,axis=0)
            hist = np.mean(histograms,axis=0) if histograms else np.zeros(192)
            output.append({'mot_id': mid, 'observations': observations, 'median': med,
                           'side': 'L' if med[0] < 9 else 'R', 'histogram': hist,
                           'first': min(observations), 'last': max(observations)})
    return output


def choose_roster(tracklets_, frames, cfg):
    roster, unused = [], []
    for side in ['L','R']:
        candidates = []
        for t in tracklets_:
            p=t['median']; margin=cfg['court_margin_m']
            if t['side'] == side and -margin <= p[0] <= 18+margin and -margin <= p[1] <= 9+margin and len(t['observations']) >= frames*cfg['min_roster_fraction']:
                candidates.append(t)
        chosen = sorted(candidates,key=lambda t:(-len(t['observations']),t['mot_id']))[:cfg['side_slots']]
        if len(chosen) != cfg['side_slots']:
            raise ValueError(f'{side}侧只有{len(chosen)}个稳定候选，不能宣称已确定6人')
        for i,t in enumerate(sorted(chosen,key=lambda t:t['mot_id'])):
            roster.append({**t, 'player_id': f'{side}{i+1}', 'aliases': [t['mot_id']], 'links': []})
    selected = {t['mot_id'] for t in roster}
    unused = [t for t in tracklets_ if t['mot_id'] not in selected]
    return roster, unused


def link_cost(a, b, fps, cfg):
    if a['side'] != b['side']: return None
    first, second = sorted([a,b],key=lambda t:t['first'])
    gap = second['first']-first['last']
    if gap <= 0 or gap/fps > cfg['link_max_seconds']: return None
    p = first['observations'][first['last']]['xy']; q = second['observations'][second['first']]['xy']
    distance = float(np.linalg.norm(np.array(q)-p))
    color = float(cv2.compareHist(a['histogram'].astype('float32'),b['histogram'].astype('float32'),cv2.HISTCMP_BHATTACHARYYA))
    if distance > min(cfg['link_max_distance_m'], .5+cfg['link_max_speed_m_s']*gap/fps) or color > cfg['link_histogram_max_distance']: return None
    return {'cost': distance/4+color, 'gap_frames': gap-1, 'distance_m': distance, 'color_distance': color,
            'from': first['mot_id'], 'to': second['mot_id'], 'status': 'automatic_candidate_not_human_confirmed'}


def associate_fragments(roster, unused, fps, cfg):
    # 同时计算所有代价，一对一匹配；双向歧义时拒绝，绝不因缺名额强拼。
    costs = np.full((len(roster),len(unused)),1e6); details = {}
    for i,a in enumerate(roster):
        for j,b in enumerate(unused):
            info=link_cost(a,b,fps,cfg)
            if info: costs[i,j]=info['cost']; details[i,j]=info
    accepted=[]
    if costs.size:
        ii,jj=linear_sum_assignment(costs)
        for i,j in zip(ii,jj):
            if costs[i,j]>=1e6:continue
            row=np.delete(costs[i],j);col=np.delete(costs[:,j],i)
            alternative=min(row.min(initial=1e6),col.min(initial=1e6))
            if alternative-costs[i,j] < cfg['link_ambiguity_margin']:continue
            a,b=roster[i],unused[j];a['observations'].update(b['observations']);a['aliases'].append(b['mot_id']);a['links'].append(details[i,j]);accepted.append(b['mot_id'])
    return [t for t in unused if t['mot_id'] not in accepted]


def fill_short_gaps(xy, fps, cfg):
    out=xy.copy();filled=np.zeros(len(xy),bool)
    valid=np.flatnonzero(np.isfinite(xy).all(axis=1))
    for a,b in zip(valid[:-1],valid[1:]):
        if b-a<=1 or (b-a-1)/fps>cfg['fill_max_seconds']:continue
        if np.linalg.norm(xy[b]-xy[a])/((b-a)/fps)>cfg['fill_max_speed_m_s']:continue
        for f in range(a+1,b):
            out[f]=xy[a]+(xy[b]-xy[a])*(f-a)/(b-a);filled[f]=True
    return out,filled


def compile_player(t, auto, hs, bounds, total, fps, plan):
    start,end=bounds;cfg=plan['config'];xy=np.full((total,2),np.nan);bbox_xy=xy.copy()
    methods=['unavailable']*total;events=[];pose_warnings=set();rejected_air=set()
    for f,o in t['observations'].items():
        xy[f]=o['xy'];bbox_xy[f]=o['xy'];methods[f]='bbox'
    for mid in t['aliases']:
        cached=next((x for x in auto['tracks'] if x['id']==mid),None)
        if not cached:continue
        lo,hi=cached['valid_frames'];corrected=np.array([p if p is not None else [np.nan,np.nan] for p in cached['corrected']],float)
        for i,p in enumerate(corrected):
            f=lo+i
            if f not in t['observations'] or not np.isfinite(p).all():continue
            xy[f]=p;methods[f]='pose'
            if np.linalg.norm(p-bbox_xy[f])>cfg['pose_bbox_discrepancy_warning_m']:pose_warnings.add(f)
        for e in cached['events']:
            events.append({**e,'mot_id':mid,'player_id':t['player_id']})
            if e['status']=='corrected':
                for f in range(e['takeoff'],e['landing']+1):
                    if np.isfinite(xy[f]).all() and methods[f]=='pose':methods[f]='air'
            else:
                # 不将被拒绝的腾空轨迹冒充可靠框底地面轨迹。
                rejected_air.update(range(e['takeoff'],e['landing']+1))
                xy[e['takeoff']:e['landing']+1]=np.nan
                for f in range(e['takeoff'],e['landing']+1):methods[f]='ground_rejected'
    filled,interpolated=fill_short_gaps(xy[start:end+1],fps,cfg)
    # 拒绝事件不能被通用缺帧插值重新填上。
    for f in rejected_air:
        if start<=f<=end:filled[f-start]=np.nan;interpolated[f-start]=False
    conf=plan['filter'].copy();conf['gap_fill_max_frames']=0
    smoothed=smooth_track(filled,fps,conf)
    # 已通过自动起落端点的轨迹沿用原结果，避免二次滤波污染腾空端点。
    for f in range(start,end+1):
        if methods[f] in ['pose','air'] and np.isfinite(xy[f]).all():smoothed[f-start]=xy[f]
    states=[]
    for f in range(total):
        point=smoothed[f-start] if start<=f<=end else np.array([np.nan,np.nan])
        obs=t['observations'].get(f);status='unavailable';method=methods[f]
        if not start<=f<=end:status='outside_main_shot'
        elif obs:status='observed' if np.isfinite(point).all() else 'ground_rejected'
        elif interpolated[f-start]:status='interpolated';method='interpolated'
        else:status='missing'
        image_point=project(hs[f],[point])[0] if f in hs and np.isfinite(point).all() else None
        if status=='interpolated' and image_point is not None and not (0<=image_point[0]<960 and 0<=image_point[1]<540):status='offscreen_estimate'
        states.append({'frame':f,'status':status,'method':method,'xy':finite_list(point),
                       'image_ground':finite_list(image_point) if image_point is not None else None,
                       'bbox':obs['bbox'] if obs else None,'mot_id':obs['mot_id'] if obs else None,
                       'warning':f in pose_warnings,'linked_identity':bool(t['links'])})
    return {'id':t['player_id'],'side':t['side'],'aliases':t['aliases'],'links':t['links'],
            'events':events,'states':states,'counts':dict(Counter(s['status'] for s in states[start:end+1])),
            'methods':dict(Counter(s['method'] for s in states[start:end+1]))}


def run(root):
    plan=read(root/'plan.json');source=Path(plan['source']);cached=read(Path(plan['grounding'])/'inference.json')
    results=[]
    for clip in plan['clips']:
        cid=clip['id'];folder=root/'clips'/cid;images=load_video(folder/'input.mp4');assert len(images)==clip['frames']
        rows=np.loadtxt(folder/'tracks.txt',delimiter=',',ndmin=2)
        projection=read(source/'clips'/cid/'projection.json')
        start,end,cuts=shot_bounds(images,projection['valid_frames'],plan['config']['cut_mad_96x54'])
        hs,log=extend_camera(images,rows,projection,(start,end),plan['motion'])
        candidates=tracklets(rows,hs,images,(start,end))
        roster,unused=choose_roster(candidates,end-start+1,plan['config'])
        unused=associate_fragments(roster,unused,clip['fps'],plan['config'])
        auto=next(x for x in cached['clips'] if x['id']==cid)
        players=[compile_player(t,auto,hs,(start,end),len(images),clip['fps'],plan) for t in roster]
        counts=[]
        for f in range(len(images)):
            counts.append(dict(Counter(p['states'][f]['status'] for p in players)))
        n=end-start+1;observed=sum(c.get('observed',0)+c.get('ground_rejected',0) for c in counts[start:end+1])
        unavailable=sum(c.get('missing',0)+c.get('ground_rejected',0) for c in counts[start:end+1])
        result={'id':cid,'title':clip['title'],'fps':clip['fps'],'frames':len(images), 'main_shot':[start,end],
                'serve_frame_interval':[(s-clip['start_seconds'])*clip['fps'] for s in clip['serve_interval']],
                'players':players,'counts':counts,'summary':{'slots':len(players),'main_frames':n,'observed_player_frames':observed,
                'expected_player_frames':12*n,'observed_fraction':observed/(12*n),'missing_ground_player_frames':unavailable,
                'all_12_observed_frames':sum(c.get('observed',0)+c.get('ground_rejected',0)==12 for c in counts[start:end+1]),
                'all_12_ground_frames':sum(c.get('missing',0)+c.get('ground_rejected',0)==0 for c in counts[start:end+1]),
                'links':sum(len(p['links']) for p in players),'events':sum(len(p['events']) for p in players)},
                'excluded_tracklets':[{'mot_id':t['mot_id'],'first':t['first'],'last':t['last'],'observations':len(t['observations'])} for t in unused],
                'camera':{'inherited_frames':projection['valid_frames'],'extended':log,'missing':[f for f in range(start,end+1) if f not in hs]},
                'shot_detection':cuts,'homographies':{str(f):h.tolist() for f,h in hs.items()},'quality_approved':False}
        write(folder/'result.json',result);results.append(result)
        print(cid,json.dumps(result['summary'],ensure_ascii=False),flush=True)
    write(root/'results.json',{'protocol':plan['protocol'],'clips':results,'quality_approved':False})


def draw_frame(im,c,f):
    im=im.copy();panel=np.full((540,500,3),(31,26,21),np.uint8)
    def pos(p):return tuple(np.round([30+(p[0]+2)*20,350-(p[1]+2)*20]).astype(int))
    cv2.rectangle(panel,pos([0,9]),pos([18,0]),(160,170,170),2)
    for x in [6,9,12]:cv2.line(panel,pos([x,0]),pos([x,9]),(180,180,180) if x==9 else (70,80,85),2)
    counts=c['counts'][f];cv2.putText(panel,f"frame {f} | observed {counts.get('observed',0)+counts.get('ground_rejected',0)}/12",(20,35),0,.55,(245,245,245),1)
    cv2.putText(panel,'solid: observed  ring: estimated',(20,62),0,.5,(200,210,210),1)
    if not c['main_shot'][0]<=f<=c['main_shot'][1]:
        cv2.putText(panel,'Outside court camera: 12 unknown',(20,210),0,.6,(60,180,255),1)
    for p in c['players']:
        s=p['states'][f];color=(90,190,255) if p['side']=='L' else (230,210,80);bb=s['bbox']
        if bb:
            x,y,w,h=map(int,bb);cv2.rectangle(im,(x,y),(x+w,y+h),color,1)
            cv2.putText(im,p['id'],(x,max(15,y-4)),0,.55,color,2)
        if s['xy'][0] is not None:
            trail=[q['xy'] for q in p['states'][max(c['main_shot'][0],f-round(c['fps'])):f+1]]
            for a,b in zip(trail,trail[1:]):
                if a[0] is not None and b[0] is not None:cv2.line(panel,pos(a),pos(b),color,1)
            cv2.circle(panel,pos(s['xy']),5,color,-1 if s['status']=='observed' else 1)
            cv2.putText(panel,p['id'],tuple(np.array(pos(s['xy']))+[7,-5]),0,.42,color,1)
            uv=s['image_ground']
            if uv:cv2.drawMarker(im,tuple(np.round(uv).astype(int)),color,cv2.MARKER_CROSS,12,2)
    cv2.putText(panel,'L/R = stable slots, not jersey numbers',(20,470),0,.5,(210,210,210),1)
    cv2.putText(panel,'Pose / flight / bbox fallback in report',(20,497),0,.5,(210,210,210),1)
    return np.hstack([im,panel])


def report(root):
    import imageio.v2 as imageio
    data=read(root/'results.json');review=root/'review';review.mkdir(exist_ok=True)
    for c in data['clips']:
        images=load_video(root/'clips'/c['id']/'input.mp4')
        writer=imageio.get_writer(str(review/f"{c['id']}-all.mp4"),fps=c['fps'],codec='libx264',pixelformat='yuv420p',macro_block_size=1,
                                 ffmpeg_params=['-crf','20','-movflags','+faststart'])
        snapshots={c['main_shot'][0],round(sum(c['main_shot'])/2),c['main_shot'][1]}
        for f,im in enumerate(images):
            canvas=draw_frame(im,c,f);writer.append_data(canvas[:,:,::-1])
            if f in snapshots:cv2.imwrite(str(review/f"{c['id']}-{f}.jpg"),canvas)
        writer.close()
    shutil.copyfile(Path(__file__).with_name('rally_tracking_review.html'),review/'index.html')
    shutil.copyfile(ROOT/'review_tools/client.js',review/'client.js')
    if not (review/'approval.json').exists():write(review/'approval.json',{'status':'pending','quality_approved':False,'clips':{}})


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--experiment',type=Path,required=True)
    ap.add_argument('--source',type=Path);ap.add_argument('--grounding',type=Path);ap.add_argument('stage',choices=['prepare','run','report'])
    a=ap.parse_args();root=a.experiment.resolve()
    if a.stage=='prepare':
        if not a.source or not a.grounding:ap.error('prepare须传入source标定批次和grounding自动脚点批次')
        prepare(root,a.source.resolve(),a.grounding.resolve())
    elif a.stage=='run':run(root)
    else:report(root)
