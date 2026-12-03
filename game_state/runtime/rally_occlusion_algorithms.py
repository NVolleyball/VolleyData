"""与视频/身份编号无关的遮挡拒止、短缺口起落及离线纯段全局关联。"""
from collections import Counter
import copy

import numpy as np
from scipy.optimize import linear_sum_assignment

from rally_occlusion_features import unit
from landing_ablation import smooth_track


def overlap_flags(observations, cfg):
    if cfg.get('same_side_only'):
        return overlap_flags_v21(observations,cfg)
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
        if not valid[a]:
            continue
        for b in range(a+minimum,min(a+maximum,n-context-1)+1):
            if not valid[b]:
                continue
            start,end=a-context,b+context;mask=valid[start:end+1]
            if mask.mean()<cfg['min_valid_fraction'] or longest_false(mask)>cfg['max_gap_frames']:continue
            # 锚点两侧至少有足够无重叠的观测，接触硬门控在重建阶段独立记录。
            if valid[a-context:a+1].sum()<cfg['min_context_frames'] or valid[b:b+context+1].sum()<cfg['min_context_frames']:continue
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


def hard_anchor(raw, track, boundary, direction, air, cfg, event=None):
    if cfg.get("contact_policy")=="broadcast_relative":
        return hard_anchor_v21(raw,track,boundary,direction,air,cfg,event)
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
        a,b=e['a'],e['b'];p0,left=hard_anchor(raw,track,a,-1,air,cfg,e);p1,right=hard_anchor(raw,track,b,1,air,cfg,e)
        distance,identity=identity_gate(track['features'],left['frames'],right['frames'],cfg)
        reasons=[x['reason'] for x in [left,right] if x['reason']!='passed']
        if identity!='passed':reasons.append(identity)
        if 'foreign_subject' in track and track['foreign_subject'][a:b+1].any():
            reasons.insert(0,'foreign_subject_interruption')
        physical={}
        if cfg.get('landing_return_enabled'):
            physical=landing_return_check(track,e,left,right,cfg)
            if physical['reason']!='passed':reasons.insert(0,physical['reason'])
            risk=event_overlap_risk(track,e,cfg)
            physical['overlap_risk']=risk
            if risk['high_risk'] and (identity!='passed' or distance>cfg['risk_reid_cosine_max'] or
                                    physical['reason']!='passed' or max(physical.get('step_ratio',[1e6]))>cfg['risk_return_ratio_max']):
                reasons.append('occlusion_swap_risk_rejected')
        if p0 is not None and p1 is not None and np.linalg.norm(p1-p0)/((b-a)/track['fps'])>cfg['max_ground_speed_m_s']:
            reasons.append('flight_speed_rejected')
        item={**e,'takeoff':a,'landing':b,'pre_anchor':left,'post_anchor':right,'reid_distance':distance,
              'status':'corrected' if not reasons else reasons[0],'rejection_reasons':sorted(set(reasons)),
              'landing_return':physical}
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
    if cfg.get('temporal_competition_only'):
        return connect_paths_v21(segments,fps,cfg,enhanced,seeds)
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


def overlap_flags_v21(observations,cfg):
    """整段稳健侧别；保留跨网诊断，仅同侧冲突/跨网极重叠进入风险掩码。"""
    tracks={};frames={}
    for o in observations:tracks.setdefault(o['mot_id'],[]).append(o);frames.setdefault(o['frame'],[]).append(o)
    side={mid:('L' if np.median([o['xy'][0] for o in rows])<cfg['net_x_m'] else 'R') for mid,rows in tracks.items()}
    for o in observations:
        o.update(side=o.get('roster_side',side[o['mot_id']]),max_iou=0.,max_ioa=0.,same_side_iou=0.,same_side_ioa=0.,
                 cross_net_iou=0.,cross_net_ioa=0.,conflicts=[],untrusted=False,raw_overlap_risk=False,transient_ignored=False,same_side_risk=False)
    for rows in frames.values():
        for i,a in enumerate(rows):
            ax,ay,aw,ah=a['bbox']
            for b in rows[i+1:]:
                bx,by,bw,bh=b['bbox'];inter=max(0,min(ax+aw,bx+bw)-max(ax,bx))*max(0,min(ay+ah,by+bh)-max(ay,by))
                iou=inter/max(aw*ah+bw*bh-inter,1e-12);ioa=inter/max(min(aw*ah,bw*bh),1e-12)
                same=a['side']==b['side'];prefix='same_side' if same else 'cross_net'
                risk=(iou>=cfg['iou_threshold'] or (ioa>=cfg['ioa_threshold'] and iou>=cfg['ioa_min_iou'])) if same else iou>=cfg['cross_net_extreme_iou']
                for x,y in [(a,b),(b,a)]:
                    x['max_iou']=max(x['max_iou'],iou);x['max_ioa']=max(x['max_ioa'],ioa)
                    x[prefix+'_iou']=max(x[prefix+'_iou'],iou);x[prefix+'_ioa']=max(x[prefix+'_ioa'],ioa)
                    if risk:
                        x['raw_overlap_risk']=True;x['conflicts'].append(y['mot_id']);x['same_side_risk']|=same
    for rows in tracks.values():
        risky={o['frame'] for o in rows if o['raw_overlap_risk']}
        for o in rows:
            if not o['raw_overlap_risk']:continue
            f=o['frame'];near=any(g!=f and abs(g-f)<=cfg['transient_neighbor_frames'] for g in risky)
            severe=o['same_side_iou']>=cfg['single_frame_severe_iou'] or o['cross_net_iou']>=cfg['cross_net_extreme_iou']
            # 单帧轻擦阈值仍留诊断，既不切纯，也不置空；严重单帧不豁免。
            o['transient_ignored']=not near and not severe
            o['untrusted']=not o['transient_ignored']
    return observations


def hard_anchor_v21(raw,track,boundary,direction,air,cfg,event):
    span=max(cfg['min_ground_frames'],round(cfg['anchor_seconds']*track['fps']))
    middle=np.flatnonzero(air)
    if event:
        a,b=event['a'],event['b'];fraction=cfg['air_middle_fraction']
        middle=np.arange(int(np.ceil(a+(b-a)*fraction[0])),int(np.floor(a+(b-a)*fraction[1]))+1)
    middle=middle[~track['untrusted'][middle]]
    con=np.max(track['contact'][middle],axis=1);con=con[np.isfinite(con)]
    air_mean=float(con.mean()) if len(con) else None;attempts=[];chosen=None
    for shift in range(cfg['anchor_search_shift_frames']+1):
        edge=boundary+direction*shift
        query=np.arange(max(0,edge-span+1),min(len(raw),edge+1)) if direction<0 else np.arange(max(0,edge),min(len(raw),edge+span))
        contact=np.max(track['contact'][query],axis=1)
        valid=np.isfinite(raw[query]).all(axis=1)&np.isfinite(contact)&(~air[query])&(~track['untrusted'][query])
        ids=query[valid];scores=contact[valid]
        mean=float(scores.mean()) if len(scores) else None;peak=float(scores.max()) if len(scores) else None
        lift=mean-air_mean if mean is not None and air_mean is not None else None
        info={'window':query.tolist(),'frames':ids.tolist(),'overlap_frames':query[track['untrusted'][query]].tolist(),
              'mean_contact':mean,'peak_contact':peak,'air_mean_contact':air_mean,'relative_contact_lift':lift,'shift_frames':shift}
        if len(ids)<cfg['min_ground_frames']:reason='overlap_rejected' if info['overlap_frames'] else 'insufficient_ground_rejected'
        elif mean<cfg['contact_mean_floor'] or not (peak>=cfg['contact_peak_floor'] or (lift is not None and lift>=cfg['relative_contact_lift_min'])):reason='low_contact_rejected'
        else:reason='passed'
        attempts.append({**info,'reason':reason})
        if reason=='passed':chosen=(ids,scores,info);break
    if chosen is None:return None,{**attempts[-1],'attempts':attempts}
    ids,scores,info=chosen;t=(ids-boundary)/track['fps'];design=np.c_[np.ones(len(t)),t]
    base=cfg['anchor_weight_floor']+np.clip(scores,0,1);weight=base.copy()
    for _ in range(cfg['huber_iterations']):
        coef=np.linalg.lstsq(design*np.sqrt(weight[:,None]),raw[ids]*np.sqrt(weight[:,None]),rcond=None)[0]
        residual=np.linalg.norm(raw[ids]-design@coef,axis=1);weight=base*np.minimum(1,cfg['anchor_huber_m']/np.maximum(residual,1e-8))
    info.update(point=coef[0].tolist(),rmse_m=float(np.sqrt(np.mean(residual**2))),speed_m_s=float(np.linalg.norm(coef[1])),attempts=attempts)
    reason='anchor_motion_rejected' if info['rmse_m']>cfg['anchor_max_rmse_m'] or info['speed_m_s']>cfg['max_ground_speed_m_s'] else 'passed'
    return (coef[0] if reason=='passed' else None),{**info,'reason':reason}


def landing_return_check(track,event,left,right,cfg):
    """地面窗基线差与事件峰值的比例；局部地面趋势允许正常球场位移。"""
    q=track['q'];a,b=event['a'],event['b'];ground=[];velocities=[];times=[]
    for info in [left,right]:
        ids=np.asarray(info['frames'],int);ids=ids[np.isfinite(q[ids]).all(axis=1)&(~track['untrusted'][ids])]
        if len(ids)<cfg['return_min_ground_frames']:return {'reason':'landing_return_unavailable_rejected'}
        ground.append(np.median(q[ids],axis=0));times.append(float(np.median(ids)))
        design=np.c_[np.ones(len(ids)),(ids-ids.mean())/track['fps']]
        velocities.append(np.linalg.lstsq(design,q[ids],rcond=None)[0][1])
    velocity=np.clip(np.mean(velocities,axis=0),-cfg['return_max_ground_trend_body_s'],cfg['return_max_ground_trend_body_s'])
    pre,post=ground;expected=velocity*(times[1]-times[0])/track['fps'];step=post-pre-expected
    ids=np.arange(a+1,b);ids=ids[np.isfinite(q[ids]).all(axis=1)&(~track['untrusted'][ids])]
    if len(ids)<cfg['return_min_air_frames']:return {'reason':'landing_return_unavailable_rejected'}
    detrended=q[ids]-velocity[None,:]*(ids[:,None]-times[0])/track['fps']
    peak=np.quantile(detrended,cfg['return_peak_quantile'],axis=0);lift=peak-pre
    amplitude=np.maximum(lift,cfg['return_amplitude_floor_body']);ratio=np.abs(step)/amplitude
    return_fraction=(peak-(post-expected))/amplitude
    bad=(np.abs(step)>cfg['return_step_floor_body'])&(ratio>cfg['return_step_ratio_max'])
    no_return=(lift>cfg['return_min_lift_body'])&(return_fraction<cfg['return_fraction_min'])
    reason='landing_asymmetry_rejected' if bad.any() or no_return.any() else 'passed'
    return {'reason':reason,'pre_baseline':pre.tolist(),'post_baseline':post.tolist(),'ground_trend_body_s':velocity.tolist(),
            'baseline_step_body':step.tolist(),'amplitude_body':amplitude.tolist(),'step_ratio':ratio.tolist(),
            'return_fraction':return_fraction.tolist(),'valid_air_frames':len(ids)}


def event_overlap_risk(track,event,cfg):
    a,b=event['a'],event['b'];mask=track.get('same_side_untrusted',track['untrusted'])
    run=longest_false(~mask[a+1:b]);pad=cfg['risk_landing_adjacency_frames']
    adjacent=bool(mask[max(a,b-pad):min(len(mask),b+pad+1)].any())
    return {'max_same_side_overlap_run':run,'landing_adjacent_overlap':adjacent,
            'high_risk':run>=cfg['risk_overlap_run_frames'] or adjacent}


def temporal_competitors(a,b):
    """区间重叠的纯段/路径才竞争同一时间口；A→B→C不自竞争。"""
    return max(a['first'],b['first'])<=min(a['last'],b['last'])


def connect_paths_v21(segments,fps,cfg,enhanced=False,seeds=None):
    seeds=seeds or {};chains=[[i] for i in range(len(segments))];accepted=[];history=[];all_edges={};rejections={}
    def descriptor(ids):
        first,last=segments[ids[0]],segments[ids[-1]];weights=np.array([len(segments[i]['observations']) for i in ids])
        out={**first,'last':last['last'],'end_xy':last['end_xy'],'velocity_out':last['velocity_out']}
        out['embedding']=unit(np.average([segments[i]['embedding'] for i in ids],axis=0,weights=weights))
        out['regions']=unit(np.average([segments[i]['regions'] for i in ids],axis=0,weights=weights))
        out['observations']=[o for i in ids for o in segments[i]['observations']]
        numbers={segments[i]['jersey_number'] for i in ids if segments[i]['jersey_number']}
        out['jersey_number']=next(iter(numbers)) if len(numbers)==1 else None
        out['seed_labels']={seeds[i] for i in ids if i in seeds};return out
    for iteration in range(cfg['max_connect_iterations']):
        n=len(chains);descriptors=[descriptor(ids) for ids in chains];costs=np.full((n,2*n),1e6);details={}
        for i,a in enumerate(descriptors):
            costs[i,n+i]=cfg['unmatched_cost']
            for j,b in enumerate(descriptors):
                d=pair_cost(a,b,fps,cfg,enhanced)
                if d is None:continue
                edge=(chains[i][-1],chains[j][0]);d.update({'from':edge[0],'to':edge[1],
                       'from_mot':segments[edge[0]]['mot_id'],'to_mot':segments[edge[1]]['mot_id'],'iteration':iteration})
                all_edges[edge]=d
                if len(a['seed_labels']|b['seed_labels'])>1:
                    rejections[edge]={**d,'reason':'seed_identity_conflict'};continue
                costs[i,j]=d['cost'];details[i,j]=d
        eligible=costs.copy();ambiguous=0
        for (i,j),d in details.items():
            rivals=[costs[i,k] for k in range(n) if k!=j and (i,k) in details and temporal_competitors(descriptors[j],descriptors[k])]
            rivals += [costs[k,j] for k in range(n) if k!=i and (k,j) in details and temporal_competitors(descriptors[i],descriptors[k])]
            margin=float(min(rivals)-d['cost']) if rivals else None
            d.update(alternative_margin=margin,real_competitor_count=len(rivals));all_edges[d['from'],d['to']]=d
            if margin is not None and margin<cfg['ambiguity_margin']:
                eligible[i,j]=1e6;ambiguous+=1;rejections[d['from'],d['to']]={**d,'reason':'ambiguity_rejected'}
        chosen=[]
        if n:
            ii,jj=linear_sum_assignment(eligible)
            chosen=[(i,j,details[i,j]) for i,j in zip(ii,jj) if j<n and eligible[i,j]<cfg['unmatched_cost']]
        parent=list(range(n));labels=[set(d['seed_labels']) for d in descriptors]
        def root(i):
            while parent[i]!=i:i=parent[i]
            return i
        merged=[]
        for i,j,edge in sorted(chosen,key=lambda x:x[2]['cost']):
            a,b=root(i),root(j)
            if len(labels[a]|labels[b])>1:
                rejections[edge['from'],edge['to']]={**edge,'reason':'seed_identity_conflict'};continue
            parent[b]=a;labels[a]|=labels[b];merged.append(edge)
        history.append({'iteration':iteration,'paths_before':n,'candidate_edges':len(details),'ambiguity_rejected_edges':ambiguous,'accepted_edges':len(merged)})
        if not merged:break
        accepted.extend(merged);groups={}
        for i,ids in enumerate(chains):groups.setdefault(root(i),[]).extend(ids)
        chains=[sorted(ids,key=lambda i:segments[i]['first']) for ids in groups.values()]
    keys={(e['from'],e['to']) for e in accepted}
    return chains,{'candidate_edges':len(all_edges),'accepted':accepted,'rejected':[v for k,v in rejections.items() if k not in keys],
                   'unselected_edges':[v for k,v in all_edges.items() if k not in keys and k not in rejections],'iterations':history}
