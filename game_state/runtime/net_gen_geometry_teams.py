"""用持续的互换半场和相反队服证据识别成对跨网 MOT 交换。"""
from collections import defaultdict

import cv2
import numpy as np


def shirt(image, bbox):
    x,y,w,h=bbox
    a,b=np.clip(np.rint([x+.29*w,x+.71*w]).astype(int),0,image.shape[1])
    c,d=np.clip(np.rint([y+.20*h,y+.49*h]).astype(int),0,image.shape[0])
    if a>=b or c>=d:
        return None
    hue,sat,val=cv2.split(cv2.cvtColor(image[c:d,a:b],cv2.COLOR_BGR2HSV))
    # 黑、白等无彩球衣与易混的深蓝/红色分开统计。
    index=2+((hue.astype(int)+9)%180)//18
    index[(val<66)|((sat<80)&(val<123))]=0
    index[(sat<73)&(val>=123)]=1
    counts=np.bincount(index.ravel(),minlength=12)
    return counts/max(1,counts.sum())


def active_runs(indices):
    result=[]
    for f in indices:
        if result and f==result[-1][-1]+1:
            result[-1].append(f)
        else:
            result.append([f])
    return result


def detect_switch(left, right, fps):
    """相竞争的是同一对名额，两人都有己侧/异侧球衣参照时才作双射。"""
    common=sorted(left.keys()&right.keys())
    if not common:
        return []
    profiles=[]
    for track,direction in ((left,-1),(right,1)):
        pure=[v[1] for v in track.values() if (v[0]-9)*direction>.5 and v[1] is not None]
        if len(pure)<round(.65*fps):
            return []
        profiles.append(np.mean(pure,axis=0))
    lc,rc=profiles
    if np.linalg.norm(lc-rc)<.22:
        return []
    n=common[-1]+1
    geom=np.full(n,np.nan); color=np.full(n,np.nan)
    for f in common:
        (lx,ls),(rx,rs)=left[f],right[f]
        if ls is None or rs is None:
            continue
        geom[f]=min(lx-9,9-rx)
        unchanged=np.linalg.norm(ls-lc)+np.linalg.norm(rs-rc)
        swapped=np.linalg.norm(ls-rc)+np.linalg.norm(rs-lc)
        color[f]=unchanged-swapped
    # 镜头两端缺一人时保留同一已确认分支，画面同时可见时可复查其成对性。
    known=np.flatnonzero(np.isfinite(geom))
    if len(known)<2:
        return []
    gap=round(.55*fps)
    interp_geom=geom.copy(); interp_color=color.copy()
    for a,b in zip(known[:-1],known[1:]):
        if 1<b-a<=gap:
            interp_geom[a:b]=np.linspace(geom[a],geom[b],b-a,endpoint=False)
            interp_color[a:b]=np.linspace(color[a],color[b],b-a,endpoint=False)
    score=np.nan_to_num(np.clip(interp_geom,-1.2,1.2) + np.clip(interp_color,-1,1)*1.25)
    k=max(3,round(fps*.35))
    smooth=np.convolve(score,np.ones(k)/k,mode='same')
    # 只有持续、独立的几何和外观证据均成立才准入，避免把网口单次起跳当作换队。
    positives=np.flatnonzero((smooth>.04)&np.isfinite(interp_geom))
    accepted=[]
    for run in active_runs(positives):
        clean=[f for f in run if np.isfinite(geom[f])]
        if len(clean)<max(12,round(1.*fps)):
            continue
        cross=(geom[clean]>.18)&(color[clean]>.10)
        if cross.sum()<max(10,round(.65*fps)) or np.median(color[clean])<.16 or np.quantile(geom[clean],.75)<.45:
            continue
        accepted.append({'start':int(run[0]),'end':int(run[-1]),'paired_support':int(cross.sum()),
                         'median_palette_gain':float(np.median(color[clean])),
                         'p75_opposite_depth_m':float(np.quantile(geom[clean],.75))})
    return accepted


def official_excursions(track, fps):
    """隔离原始MOT突然跳到网柱场外且球衣明显不符的一段，保留其余观测。"""
    candidates=[f for f,(xy,_) in track.items()
                if abs(xy[0]-9)<1.6 and (xy[1]<-1. or xy[1]>10.)]
    result=[]
    context=max(4,round(.32*fps))
    for run in active_runs(sorted(candidates)):
        a,b=run[0],run[-1]
        left=[k for k in range(a-context,a) if k in track]
        right=[k for k in range(b+1,b+context+1) if k in track]
        context_windows=[]
        for at,neighbors,tail in ((a,left,True),(b,right,False)):
            if len(neighbors)<3:
                continue
            edge=neighbors[-1] if tail else neighbors[0]
            gap=abs(edge-at)
            if gap>max(3,round(.14*fps)):
                continue
            distance=np.linalg.norm(np.asarray(track[edge][0])-track[at][0])
            if distance>1.3+11*gap/fps:
                context_windows.append((neighbors,float(distance)))
        if not context_windows:
            continue
        xy=np.array([track[f][0] for f in run])
        if len(context_windows)!=2:
            # 片尾截断时，须在场外网柱旁稳定停留，避免抹去真实救球/绕柱移动。
            if len(run)<round(.65*fps) or np.linalg.norm(np.ptp(xy,axis=0))>.9:
                continue
        dists=[]
        for neighbors,_ in context_windows:
            before=[track[f][1] for f in neighbors if track[f][1] is not None]
            inside=[track[f][1] for f in run if track[f][1] is not None]
            if len(before)<3 or not inside:
                break
            palette=np.mean(before,axis=0)
            dists.append(float(np.median([np.linalg.norm(s-palette) for s in inside])))
        if len(dists)==len(context_windows) and min(dists)>.62:
            result.append({'start':int(a),'end':int(b),'frames':[int(f) for f in run],
                           'palette_l2':min(dists),'min_boundary_displacement_m':min(x[1] for x in context_windows)})
    return result


def correct_sides(obs, images, fps):
    tracks=defaultdict(dict)
    by_mot=defaultdict(dict)
    for o in obs:
        slot=o['slot']
        if slot:
            palette=shirt(images[o['frame']],o['bbox'])
            tracks[slot][o['frame']]=(o['xy'][0],palette)
            by_mot[o['mot_id']][o['frame']]=(o['xy'],palette)
    intervals=[]
    for left,la in tracks.items():
        if left[0]!='L':
            continue
        for right,rb in tracks.items():
            if right[0]!='R':
                continue
            for event in detect_switch(la,rb,fps):
                intervals.append(dict(left=left,right=right,**event))
    mapping=defaultdict(dict)
    used=defaultdict(set)
    for event in sorted(intervals,key=lambda e:-e['paired_support']):
        a,b=event['left'],event['right']
        affected=range(event['start'],event['end']+1)
        if any(a in used[f] or b in used[f] for f in affected):
            event['applied']=False
            continue
        for f in affected:
            used[f].update((a,b))
            mapping[f].update({a:b,b:a})
        event['applied']=True
    officials=[]
    rejected=set()
    for mid,track in by_mot.items():
        for event in official_excursions(track,fps):
            officials.append(dict(mot_id=mid,**event))
            rejected.update((f,mid) for f in event['frames'])
    for o in obs:
        if (o['frame'],o['mot_id']) in rejected:
            o['rejected_roster_slot']=o['slot']
            o['slot']=None
            o['roster_rejection']='foreign_shirt_at_offcourt_net_post'
        if o['slot'] in mapping[o['frame']]:
            o['slot']=mapping[o['frame']][o['slot']]
        if o['slot']:
            o['roster_side']=o['slot'][0]
    return intervals,officials
