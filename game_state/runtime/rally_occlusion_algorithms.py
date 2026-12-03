"""与视频/身份编号无关的遮挡拒止、短缺口起落及离线纯段全局关联。"""
from collections import Counter
import copy

import numpy as np
from scipy.optimize import linear_sum_assignment

from rally_occlusion_features import unit
from landing_ablation import smooth_track


def overlap_flags(observations, cfg):
    groups={}
    for o in observations:
        o.update(max_iou=0.,max_ioa=0.,conflicts=[],untrusted=False)
        groups.setdefault(o['frame'],[]).append(o)
    for rows in groups.values():
        for i,a in enumerate(rows):
            ax,ay,aw,ah=a['bbox']
            for b in rows[i+1:]:
                bx,by,bw,bh=b['bbox']
                intersection=max(0,min(ax+aw,bx+bw)-max(ax,bx))*max(0,min(ay+ah,by+bh)-max(ay,by))
                iou=intersection/max(aw*ah+bw*bh-intersection,1e-12)
                ioa=intersection/max(min(aw*ah,bw*bh),1e-12)
                for x,y in [(a,b),(b,a)]:
                    x['max_iou']=max(x['max_iou'],iou);x['max_ioa']=max(x['max_ioa'],ioa)
                    if iou>=cfg['iou_threshold'] or ioa>=cfg['ioa_threshold']:
                        x['untrusted']=True;x['conflicts'].append(y['mot_id'])
    return observations


def longest_false(valid):
    bad=np.flatnonzero(~valid)
    return max([len(x) for x in np.split(bad,np.flatnonzero(np.diff(bad)>1)+1)] or [0])


def detect_gap(track, cfg):
    """只拟合有限、非高重叠观测；缺口不补假观测、不按WHAM段号截断。"""
    q=track['q'];fps=track['fps'];n=len(q);context=max(cfg['min_context_frames'],round(cfg['context_seconds']*fps))
    minimum=max(cfg['min_duration_frames'],round(cfg['min_seconds']*fps));maximum=round(cfg['max_seconds']*fps)
    valid=np.isfinite(q).all(axis=1)&(~track['untrusted'])&(track['hip_conf']>=cfg['hip_confidence'])
    candidates=[]
    for a in range(context,n-minimum-context):
        for b in range(a+minimum,min(a+maximum,n-context-1)+1):
            start,end=a-context,b+context;mask=valid[start:end+1]
            if mask.mean()<cfg['min_valid_fraction'] or longest_false(mask)>cfg['max_gap_frames']:continue
            # 锚点两侧至少有足够无重叠的观测，接触硬门控在重建阶段独立记录。
            if valid[a-context:a+1].sum()<cfg['min_context_frames'] or valid[b:b+context+1].sum()<cfg['min_context_frames']:continue
            if not valid[a] or not valid[b]:continue
            indices=np.arange(start,end+1)[mask];y=q[indices];t=(indices-a)/(b-a)
            hump=np.where((t>0)&(t<1),4*t*(1-t),0)
            base=np.column_stack([np.ones(len(t)),t,np.maximum(t,0),np.maximum(t-1,0)])
            design=np.column_stack([base,hump]);coef=np.linalg.lstsq(design,y,rcond=None)[0];amplitude=coef[-1]
            if amplitude[0]<cfg['min_foot_lift_body'] or amplitude[1]<cfg['min_hip_lift_body'] or amplitude.max()>cfg['max_lift_body']:continue
            residual=y-design@coef;error=np.sqrt(np.mean(residual**2,axis=0))
            if error.max()>cfg['max_fit_rmse_body']:continue
            base_error=np.sum((y-base@np.linalg.lstsq(base,y,rcond=None)[0])**2,axis=0)
            gain=1-np.sum(residual**2,axis=0)/np.maximum(base_error,1e-10)
            if gain.min()<cfg['min_fit_gain']:continue
            inner=np.arange(a+1,b);inner=inner[valid[inner]]
            if not len(inner):continue
            contact=np.max(track['contact'][inner],axis=1);contact=contact[np.isfinite(contact)]
            if not len(contact):continue
            low=float(np.mean(contact<cfg['contact_threshold']))
            if low<cfg['min_low_contact_fraction']:continue
            score=float(np.sqrt(amplitude.prod())*np.sqrt(gain.prod())/(error.mean()+cfg['score_error_floor']))
            candidates.append({'a':a,'b':b,'score':score,'amplitude_body':amplitude.tolist(),'fit_rmse_body':error.tolist(),
                               'fit_gain':gain.tolist(),'low_contact_fraction':low,'valid_fraction':float(mask.mean()),
                               'max_missing_run':longest_false(mask),'source':'gap_scan'})
    selected=[];gap=max(1,round(cfg['separation_seconds']*fps))
    for c in sorted(candidates,key=lambda x:x['score'],reverse=True):
        if any(c['a']<s['b']+gap and c['b']>s['a']-gap for s in selected):continue
        selected.append(c)
    return sorted(selected,key=lambda e:e['a']),{'passing_pairs':len(candidates),'selected_pairs':len(selected)}


def hard_anchor(raw, track, boundary, direction, air, cfg):
    span=max(cfg['min_ground_frames'],round(cfg['anchor_seconds']*track['fps']))
    query=np.arange(max(0,boundary-span+1),boundary+1) if direction<0 else np.arange(boundary,min(len(raw),boundary+span))
    contacts=np.max(track['contact'][query],axis=1)
    valid=np.isfinite(raw[query]).all(axis=1)&np.isfinite(contacts)&(~air[query])&(~track['untrusted'][query])
    info={'window':query.tolist(),'overlap_frames':query[track['untrusted'][query]].tolist()}
    ids=query[valid];scores=contacts[valid];info.update(frames=ids.tolist(),mean_contact=float(scores.mean()) if len(scores) else None,
                                                     peak_contact=float(scores.max()) if len(scores) else None)
    if len(ids)<cfg['min_ground_frames']:
        return None,{**info,'reason':'overlap_rejected' if info['overlap_frames'] else 'insufficient_ground_rejected'}
    if scores.mean()<cfg['contact_mean_min'] or scores.max()<cfg['contact_peak_min']:
        return None,{**info,'reason':'low_contact_rejected'}
    ids=ids[scores>=cfg['contact_frame_min']];scores=scores[scores>=cfg['contact_frame_min']];info['frames']=ids.tolist()
    if len(ids)<cfg['min_ground_frames']:return None,{**info,'reason':'low_contact_rejected'}
    t=(ids-boundary)/track['fps'];design=np.column_stack([np.ones(len(t)),t]);weight=scores.copy()
    for _ in range(cfg['huber_iterations']):
        coef=np.linalg.lstsq(design*np.sqrt(weight[:,None]),raw[ids]*np.sqrt(weight[:,None]),rcond=None)[0]
        residual=np.linalg.norm(raw[ids]-design@coef,axis=1)
        weight=scores*np.minimum(1,cfg['anchor_huber_m']/np.maximum(residual,1e-8))
    info.update(point=coef[0].tolist(),rmse_m=float(np.sqrt(np.mean(residual**2))),speed_m_s=float(np.linalg.norm(coef[1])))
    if info['rmse_m']>cfg['anchor_max_rmse_m'] or info['speed_m_s']>cfg['max_ground_speed_m_s']:
        return None,{**info,'reason':'anchor_motion_rejected'}
    return coef[0],{**info,'reason':'passed'}


def identity_gate(features, left, right, cfg):
    a=features[left];b=features[right]
    a=a[np.isfinite(a).all(axis=1)];b=b[np.isfinite(b).all(axis=1)]
    if len(a)<cfg['min_reid_frames'] or len(b)<cfg['min_reid_frames']:return None,'identity_unavailable_rejected'
    distance=float(np.clip(1-unit(a.mean(axis=0))@unit(b.mean(axis=0)),0,2))
    return distance,'identity_mismatch_rejected' if distance>cfg['reid_cosine_max'] else 'passed'


def reconstruct(track, events, cfg, filter_cfg):
    raw=track['raw'].copy();raw[track['untrusted']]=np.nan
    air=np.zeros(len(raw),bool)
    for e in events:air[e['a']+1:e['b']]=True
    clean=raw.copy();final=[];reject=np.zeros(len(raw),bool)
    for e in events:
        a,b=e['a'],e['b'];p0,left=hard_anchor(raw,track,a,-1,air,cfg);p1,right=hard_anchor(raw,track,b,1,air,cfg)
        distance,identity=identity_gate(track['features'],left['frames'],right['frames'],cfg)
        reasons=[x['reason'] for x in [left,right] if x['reason']!='passed']
        if identity!='passed':reasons.append(identity)
        if p0 is not None and p1 is not None and np.linalg.norm(p1-p0)/((b-a)/track['fps'])>cfg['max_ground_speed_m_s']:
            reasons.append('flight_speed_rejected')
        item={**e,'takeoff':a,'landing':b,'pre_anchor':left,'post_anchor':right,'reid_distance':distance,
              'status':'corrected' if not reasons else reasons[0],'rejection_reasons':sorted(set(reasons))}
        if reasons:clean[a:b+1]=np.nan;reject[a:b+1]=True
        else:clean[a:b+1]=np.linspace(p0,p1,b-a+1)
        final.append(item)
    # 高重叠始终是滤波断点，即使事件通过，也不伪造重叠帧实测坐标。
    clean[track['untrusted']]=np.nan
    conf={**filter_cfg,'gap_fill_max_frames':0};smooth=smooth_track(clean,track['fps'],conf)
    for e in final:
        if e['status']=='corrected':
            a,b=e['a'],e['b'];smooth[a:b+1]=np.linspace(e['pre_anchor']['point'],e['post_anchor']['point'],b-a+1)
    smooth[track['untrusted']|reject]=np.nan
    return smooth,final,reject


def describe_segment(rows, features, regions, jersey, cfg, fps):
    ids=[o['feature_index'] for o in rows];xy=np.array([o['xy'] for o in rows]);f=np.array([o['frame'] for o in rows])
    n=min(len(rows),cfg['velocity_window_frames'])
    def velocity(ff,pp):
        if len(ff)<cfg['min_velocity_frames']:return np.zeros(2)
        t=(ff-ff[0])/fps;v=np.linalg.lstsq(np.c_[np.ones(len(t)),t],pp,rcond=None)[0][1]
        return v*min(1,cfg['max_speed_m_s']/max(np.linalg.norm(v),1e-12))
    votes=[x['ocr'] for x in jersey if x['ocr'] is not None and x['confidence']>=cfg['ocr_min_confidence'] and
           any(o['frame']==x['frame'] and o['mot_id']==x['mot_id'] for o in rows)]
    vote=Counter(votes);winner=vote.most_common(1)
    number=winner[0][0] if winner and winner[0][1]>=cfg['ocr_min_votes'] and winner[0][1]/len(votes)>=cfg['ocr_vote_fraction'] else None
    return {'observations':rows,'first':int(f[0]),'last':int(f[-1]),'side':'L' if np.median(xy[:,0])<cfg['net_x_m'] else 'R',
            'embedding':unit(np.mean(features[ids],axis=0)),'regions':unit(np.mean(regions[ids],axis=0)),
            'start_xy':xy[0],'end_xy':xy[-1],'velocity_in':velocity(f[:n],xy[:n]),'velocity_out':velocity(f[-n:],xy[-n:]),
            'jersey_number':number,'jersey_votes':dict(vote),'mot_id':rows[0]['mot_id']}


def split_tracklets(observations, features, regions, jersey, cfg, fps):
    groups={};segments=[];removed=[];cuts=[]
    for o in observations:groups.setdefault(o['mot_id'],[]).append(o)
    for mid,rows in sorted(groups.items()):
        rows=sorted(rows,key=lambda o:o['frame'])
        # 排球同一回合不换半场；近网腾空框底越线不能改变整条MOT的稳健侧别。
        side='L' if np.median([o['xy'][0] for o in rows])<cfg['net_x_m'] else 'R'
        bad={o['frame'] for o in rows if o['untrusted']}
        original=sorted(bad)
        for a,b in zip(original,original[1:]):
            if b-a-1<=cfg['overlap_bridge_frames']:bad.update(range(a,b+1))
        chunks=[];current=[]
        for o in rows:
            if o['frame'] in bad:
                removed.append({**o,'split_reason':'overlap_untrusted'})
                if current:chunks.append(current);current=[]
                continue
            if current and o['frame']-current[-1]['frame']>cfg['split_gap_frames']+1:
                chunks.append(current);current=[]
            current.append(o)
        if current:chunks.append(current)
        for chunk in chunks:
            window=cfg['appearance_window_frames'];last=0;scores=[]
            for i in range(window,len(chunk)-window+1):
                left=unit(features[[o['feature_index'] for o in chunk[i-window:i]]].mean(axis=0))
                right=unit(features[[o['feature_index'] for o in chunk[i:i+window]]].mean(axis=0))
                scores.append((float(1-left@right),i))
            boundaries=[]
            for distance,i in sorted(scores,reverse=True):
                if distance<cfg['appearance_split_cosine']:break
                if any(abs(i-j)<window for j in boundaries):continue
                boundaries.append(i);cuts.append({'mot_id':mid,'frame':chunk[i]['frame'],'distance':distance,'reason':'appearance_change'})
            for end in sorted(boundaries)+[len(chunk)]:
                part=chunk[last:end];last=end
                if part:
                    segment=describe_segment(part,features,regions,jersey,cfg,fps);segment['side']=side
                    segments.append(segment)
    segments.sort(key=lambda s:(s['first'],s['mot_id']))
    for i,s in enumerate(segments):s['id']=i
    return segments,{'removed_observations':removed,'appearance_cuts':cuts}


def pair_cost(a,b,fps,cfg,enhanced=False):
    gap=b['first']-a['last']
    if a['side']!=b['side'] or gap<=0 or gap/fps>cfg['max_gap_seconds']:return None
    if min(len(a['observations']),len(b['observations']))<cfg['min_link_frames']:return None
    dt=gap/fps;distance=float(np.linalg.norm(b['start_xy']-a['end_xy']))
    if distance>min(cfg['max_distance_m'],cfg['position_slack_m']+cfg['max_speed_m_s']*dt):return None
    reid=float(np.clip(1-a['embedding']@b['embedding'],0,2))
    if reid>cfg['reid_max']:return None
    hist_size=int(cfg['region_hist_dimensions']);color=float(np.mean([1-unit(x[:hist_size])@unit(y[:hist_size]) for x,y in zip(a['regions'][1:],b['regions'][1:])]))
    local=float(np.mean(1-np.sum(a['regions']*b['regions'],axis=1)))
    motion=float((np.linalg.norm(b['start_xy']-(a['end_xy']+a['velocity_out']*dt))+
                  np.linalg.norm(a['end_xy']-(b['start_xy']-b['velocity_in']*dt)))/2)
    jersey='unavailable'
    if enhanced:
        if motion>cfg['motion_slack_m']+cfg['motion_uncertainty_m_s']*dt:return None
        if a['jersey_number'] and b['jersey_number']:
            if a['jersey_number']!=b['jersey_number']:return None
            jersey='agree'
    weights=cfg['weights_B'] if enhanced else cfg['weights_A']
    cost=(weights['reid']*reid+weights['distance']*distance/cfg['max_distance_m']+weights['color']*color+
          weights['gap']*dt/cfg['max_gap_seconds']+weights['local']*local+
          weights['motion']*motion/(cfg['motion_slack_m']+cfg['motion_uncertainty_m_s']*dt))
    if jersey=='agree':cost-=cfg['ocr_agreement_bonus']
    if cost>cfg['unmatched_cost']:return None
    return {'cost':float(cost),'reid_distance':reid,'distance_m':distance,'color_distance':color,'local_distance':local,
            'motion_error_m':motion,'gap_frames':gap-1,'jersey':jersey,'from':a['id'],'to':b['id'],
            'from_mot':a['mot_id'],'to_mot':b['mot_id']}


def connect_global(segments, fps, cfg, enhanced=False, seeds=None):
    """整个时间轴的最小代价路径覆盖；虚拟未匹配节点＋双向次优差拒绝。

    每个纯段最多一个前驱/后继；时间递增保证无环。拒绝后不贪心补拼。
    """
    n=len(segments);seeds=seeds or {};costs=np.full((n,2*n),1e6);details={};rejected=[]
    for i,a in enumerate(segments):
        costs[i,n+i]=cfg['unmatched_cost']
        for j,b in enumerate(segments):
            d=pair_cost(a,b,fps,cfg,enhanced)
            if d:
                costs[i,j]=d['cost'];details[i,j]=d
    candidate_count=len(details);eligible=costs.copy()
    for (i,j),d in details.items():
        alternative=min(np.delete(costs[i,:n],j).min(initial=1e6),np.delete(costs[:n,j],i).min(initial=1e6),cfg['unmatched_cost'])
        d['alternative_margin']=float(alternative-d['cost'])
        if d['alternative_margin']<cfg['ambiguity_margin']:
            eligible[i,j]=1e6;rejected.append({**d,'reason':'ambiguity_rejected'})
    accepted=[]
    if n:
        ii,jj=linear_sum_assignment(eligible)
        for i,j in zip(ii,jj):
            if j<n and eligible[i,j]<cfg['unmatched_cost']:accepted.append(details[i,j])
    # 不将两个人数名额的初始纯段强并到同一条链。
    parent=list(range(n));seedsets=[{seeds[i]} if i in seeds else set() for i in range(n)]
    def root(i):
        while parent[i]!=i:i=parent[i]
        return i
    final=[]
    for edge in sorted(accepted,key=lambda d:d['cost']):
        i,j=root(edge['from']),root(edge['to'])
        if len(seedsets[i]|seedsets[j])>1:
            rejected.append({**edge,'reason':'seed_identity_conflict'});continue
        parent[j]=i;seedsets[i]|=seedsets[j];final.append(edge)
    chains={}
    for i in range(n):chains.setdefault(root(i),[]).append(i)
    chains=[sorted(ids,key=lambda i:segments[i]['first']) for ids in chains.values()]
    return chains,{'candidate_edges':candidate_count,'accepted':final,'rejected':rejected,
                   'unselected_edges':[d for d in details.values() if d not in final and not any(r['from']==d['from'] and r['to']==d['to'] for r in rejected)]}
