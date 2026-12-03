"""v3 三方对照、候选可达性诊断、紧凑拼图与审阅载荷。"""
import copy
from pathlib import Path
import shutil
import subprocess
import cv2
import numpy as np
from scipy.optimize import lsq_linear, linprog
if __package__:
    from . import rally_linkage_v3 as v3
else:
    import rally_linkage_v3 as v3
read,write=v3.read,v3.write


def ray_gap(camera_a,uv_a,camera_b,uv_b,max_height=12):
    """两条有限高度射线的最短3D距离：保守的逐帧速度必要条件。"""
    def segment(camera,uv):
        p=v3.base.at_height(camera,uv,0);d=v3.base.at_height(camera,uv,1)-p
        low,high=0.,float(max_height)
        # 排除相机光心交点：球限定在含充足场外缓冲的比赛空间，不能在看台相机处相交。
        for axis,(a,b) in enumerate([(-8,26),(-8,17)]):
            if abs(d[axis])<1e-12:
                if not a<=p[axis]<=b:return None
            else:
                t=sorted([(a-p[axis])/d[axis],(b-p[axis])/d[axis]])
                low=max(low,t[0]);high=min(high,t[1])
        if low>high:return None
        return p+low*d,p+high*d
    a=segment(camera_a,uv_a);b=segment(camera_b,uv_b)
    if a is None or b is None:return 1000.
    a0,a1=a;b0,b1=b
    mat=np.column_stack([a1-a0,-(b1-b0)]);q=lsq_linear(mat,b0-a0,bounds=(0,1),tol=1e-10)
    return float(np.linalg.norm(mat@q.x+a0-b0))


def physical_triplet(cameras, uvs, frames, fps, pixel_margin=8., max_height=12.):
    """线性可行域必要条件：像素锥+场地体积+逐轴速度/加速度上界。

    使用L∞上界扩大真实球形可行域；连此松弛都不可行才拒止。
    不依赖v3轨迹，不用重投影残差选择坏点；不跨触球事件。
    """
    rows=[];rhs=[]
    for i,(p,uv) in enumerate(zip(cameras,uvs)):
        for axis in [0,1]:
            for sign in [-1,1]:
                plane=sign*(p[axis]-uv[axis]*p[2])-pixel_margin*p[2]
                row=np.zeros(9);row[3*i:3*i+3]=plane[:3];rows.append(row);rhs.append(-plane[3])
        row=np.zeros(9);row[3*i:3*i+3]=-p[2,:3];rows.append(row);rhs.append(p[2,3]-1e-4)
    dt=np.diff(frames)/fps
    for i in [0,1]:
        for axis in range(3):
            row=np.zeros(9);row[3*i+axis]=-1;row[3*(i+1)+axis]=1
            for sign in [-1,1]:rows.append(sign*row);rhs.append(38*dt[i])
    acceleration=9.81+.035*38**2
    for axis in range(3):
        row=np.zeros(9);row[axis]=1/dt[0];row[3+axis]=-1/dt[0]-1/dt[1];row[6+axis]=1/dt[1]
        for sign in [-1,1]:rows.append(sign*row);rhs.append(acceleration*(dt[0]+dt[1])/2)
    opt=linprog(np.zeros(9),A_ub=np.array(rows),b_ub=np.array(rhs),bounds=[(-8,26),(-8,17),(0,max_height)]*3,method='highs')
    return {'infeasible':opt.status==2,'solver_status':int(opt.status),'message':opt.message,'acceleration_bound_m_s2':acceleration,'frames':frames,'pixel_margin_px':pixel_margin}


def timing_sensitivity(result, segment, cams, obs, excluded, physical):
    """空间端点固定，只扰动时刻；诊断网格，不改标注或权威分数。"""
    a,b=segment['frames'][0],segment['frames'][-1];fps=result['clip']['fps']
    fs=[f for f in segment['holdout_frames'] if f not in excluded];rows=[]
    for da in [-2,-1,0,1,2]:
        for db in [-2,-1,0,1,2]:
            lo,hi=a+da,b+db
            if not fs:continue
            fl=v3.base.shooting_flight(segment['xyz'][0],segment['xyz'][-1],(hi-lo)/fps,fps,physical)
            xyz=fl.at((np.array(fs)-lo)/fps);uv=[v3.project(cams[f],p)[0] for f,p in zip(fs,xyz)]
            rows.append({'start_offset_frames':da,'end_offset_frames':db,'diagnostic_only':True,'holdout':v3.base.stats(uv,[obs[f] for f in fs])})
    return {'definition':'固定空间端点，±2帧时刻扰动；同一留出集合，只排除已明示孤立不可达点。不选为新结果，不证明触球真值。','grid':rows,'best_candidate':min(rows,key=lambda x:x['holdout']['rmse_px']) if rows else None}


def diagnose(root,result,baseline,plan):
    cid=result['clip']['id'];data=read(root/'clips'/cid/'projection.json');cams,_,_=v3.cameras_for(data,plan)
    obs={o['frame']:o['uv'] for o in result['observations']};fs=sorted(obs);pairs={};config=plan['diagnosis'];fps=result['clip']['fps']
    for a,b in zip(fs,fs[1:]):
        gap=ray_gap(cams[a],obs[a],cams[b],obs[b],config['max_physical_height_m'])
        margins=[]
        for f in [a,b]:
            for z in [0,config['max_physical_height_m']]:
                p=v3.base.at_height(cams[f],obs[f],z)
                margins.append(max(np.linalg.norm(v3.base.at_height(cams[f],np.array(obs[f])+d,z)-p) for d in [[8,0],[-8,0],[0,8],[0,-8]]))
        margin=float(2*max(margins));limit=config['max_speed_m_s']*(b-a)/fps+margin
        pairs[(a,b)]={'frames':[a,b],'ray_min_distance_m':gap,'maximum_travel_plus_tolerance_m':limit,'pixel_margin_world_m':margin,'unreachable':bool(gap>limit)}
    flagged=[];allpoints=[];event_frames=[e['frame'] for e in result['events']]
    for i,f in enumerate(fs):
        prev=pairs.get((fs[i-1],f)) if i else None;following=pairs.get((f,fs[i+1])) if i+1<len(fs) else None
        # 两侧均不可达且左右邻点本身可连接，避免连续真实快速球路被删。
        bridge=None
        if prev and following and prev['unreachable'] and following['unreachable']:
            bridge=ray_gap(cams[fs[i-1]],obs[fs[i-1]],cams[fs[i+1]],obs[fs[i+1]])
            if bridge<=38*(fs[i+1]-fs[i-1])/fps+max(prev['pixel_margin_world_m'],following['pixel_margin_world_m']):flagged.append(f)
        triple=None
        if event_frames[0]<=f<=event_frames[-1] and i and i+1<len(fs) and max(f-fs[i-1],fs[i+1]-f)<=2 and not any(fs[i-1]-2<=e<=fs[i+1]+2 for e in event_frames):
            ts=[fs[i-1],f,fs[i+1]];uvs=[obs[t] for t in ts];interpolated=(np.array(uvs[0])*(ts[2]-ts[1])+np.array(uvs[2])*(ts[1]-ts[0]))/(ts[2]-ts[0])
            if np.linalg.norm(np.array(uvs[1])-interpolated)>2*config['pixel_margin_px']:
                triple=physical_triplet([cams[t] for t in ts],uvs,ts,fps,config['pixel_margin_px'],config['max_physical_height_m'])
                triple['pixel_innovation_px']=float(np.linalg.norm(np.array(uvs[1])-interpolated))
                if triple['infeasible'] and not (prev['unreachable'] or following['unreachable']):flagged.append(f)
        allpoints.append({'triplet_check':triple,'frame':f,'uv':obs[f],'physical_outlier':f in flagged,'previous_pair':prev,'next_pair':following,'bridge_min_distance_m':bridge})
    # 一次坏点会污染相邻三帧检验；只选局部孤立创新峰，邻帧保留。
    suspects=flagged.copy();flagged=[]
    for f in suspects:
        point=next(x for x in allpoints if x['frame']==f);score=(point['triplet_check'] or {}).get('pixel_innovation_px',0)
        neighbors=[x for x in allpoints if x['frame'] in suspects and 0<abs(x['frame']-f)<=2]
        if not neighbors or score>1.5*max((x['triplet_check'] or {}).get('pixel_innovation_px',0) for x in neighbors):flagged.append(f)
    for point in allpoints:point['physical_outlier']=point['frame'] in flagged;point['contaminated_triplet_suspect']=point['frame'] in suspects and point['frame'] not in flagged
    summaries=[]
    for s in result['segments']:
        kept=[x for x in s['reprojection'] if x['frame'] in s['holdout_frames'] and x['frame'] not in flagged]
        clean=v3.base.stats([x['model_uv'] for x in kept],[x['observation_uv'] for x in kept])
        before=next(x for x in baseline['segments'] if x['frames'][0]==s['frames'][0])
        ends=[result['events'][s['index']],result['events'][s['index']+1]]
        summaries.append({'frames':[s['frames'][0],s['frames'][-1]],'v2_holdout':before['holdout'],'full_holdout':s['holdout'],'diagnostic_holdout':clean,'physical_outlier_frames':[f for f in flagged if s['frames'][0]<=f<=s['frames'][-1]],'endpoint_reprojection_px':[e['endpoint_reprojection_px'] for e in ends],'endpoint_wrist_distance_px':[e['pose']['pose_ball_distance_px'] if e['pose'] else None for e in ends],'attribution':'孤立候选跳点与持续端点/几何偏差并存；像素残差本身不能区分人体尺度、触球时刻和标定误差。' if any(s['frames'][0]<=f<=s['frames'][-1] for f in flagged) else '未满足保守孤立物理不可达判定；残差保留为人体/时刻/相机或漏事件假设冲突，不称为已证实误检。'})
    for summary,segment in zip(summaries,result['segments']):
        if summary['frames'] in [[74,106],[106,158],[209,251]]:
            summary['timing_sensitivity']=timing_sensitivity(result,segment,cams,obs,flagged,plan['physical'])
            summary['camera_ground_fit']=result['camera']
    allheld=[x for s in result['segments'] for x in s['reprojection'] if x['frame'] in s['holdout_frames'] and x['frame'] not in flagged]
    old_kept=[(s['uv'][f-s['frames'][0]],obs[f]) for s in baseline['segments'] for f in s['holdout_frames'] if f not in flagged]
    output={'v2_diagnostic_holdout':v3.base.stats([p for p,o in old_kept],[o for p,o in old_kept]),'clip':cid,'protocol':plan['protocol'],'variant':result['variant'],'rule':config,'all_candidates_retained':'candidates.json（原始只读资产，含全部候选，不重写）','all_holdout':result['holdout'],'diagnostic_holdout':v3.base.stats([x['model_uv'] for x in allheld],[x['observation_uv'] for x in allheld]),'flagged_frames':flagged,'segments':summaries,'observations':allpoints,'visual_interpretation':'见visual_audit/residual-women.jpg；物理不可达是冻结相机/高度/速度范围内的必要条件，不是逐帧人工球真值。','quality_approved':False}
    output['evidence_conclusions']=[
        {'frames':[74,106],'finding':'f81/f82候选贴近可见球而模型有持续偏差；发球双腕拒止，端点由弱高度和接地范围约束，不能称为WASB误检。触球±2帧敏感性单列，未重标时刻。','cause_status':'弱人体/高度及时间假设冲突，未唯一归因'},
        {'frames':[106,158],'finding':'f147候选落在远侧广告/观众背景，经三帧可达性检验拒止；146/148保留。其他帧存在连续几何偏差，剔除此单点不代表该段正确。','cause_status':'f147明确背景误点；其余人体尺度、接地、相机和时刻误差尚未分离'},
        {'frames':[209,251],'finding':'f209手腕距端点球37.58px、约0.38框高，最终门控拒止；原片209/219球点存在持续模型偏差，且209附近网口是否擦拦仍未确认。','cause_status':'姿态异常已明确；时刻/漏事件/几何仍未唯一归因'}]
    output['camera_limit']='相机对地面单应性的拟合误差不能验证离地球点或WHAM人体尺度；本批不改变历史标定，不把低地面拟合误差当作完整相机准确。'
    return output


def probe(r,f):
    s=next((x for x in r['segments'] if x['frames'][0]<=f<=x['frames'][-1]),None)
    e=min(r['events'],key=lambda x:abs(x['frame']-f));delta=np.array(e['xyz'])-e['prior_xyz']
    return {'probe_frame':f,'nearest_event_frame':e['frame'],'nearest_event_kind':e['kind'],'is_exact_event':e['frame']==f,'node_xyz':e['xyz'],'node_shift_xy_m':float(np.linalg.norm(delta[:2])),'node_shift_m':e['shift_from_prior_m'],'trusted_human':bool(e['pose']),'human_ground':e['pose']['ground_xyz'] if e['pose'] else None,'fallback_reason':e['fallback_reason'],'endpoint_residual_px':e['endpoint_reprojection_px'],'trajectory_xyz':s['xyz'][f-s['frames'][0]] if s else None}


def comparison(root,results,old):
    rows=[];old_payload=read(root/'v2/review/data.json')
    for baseline in old['clips']:
        cid=baseline['clip']['id'];variants={'v2':baseline,**{v:next(c for c in clips if c['clip']['id']==cid) for v,clips in results['variants'].items()}}
        metrics={}
        for v,r in variants.items():
            speeds=[s['speed0_m_s'] for s in r['segments'] if s['speed0_m_s'] is not None]
            metrics[v]={'holdout':r['holdout'],'max_human_shift_xy_m':max(np.linalg.norm((np.array(e['xyz'])-e['prior_xyz'])[:2]) for e in r['events'] if e['pose']),'max_physical_speed_m_s':max(speeds),'degraded_segments':[[s['frames'][0],s['frames'][-1]] for s in r['segments'] if s.get('degradation')],'pose_priors':r['summary']['pose_priors'],'pose_failures':r['summary']['pose_failures'],'continuity_m':r['summary']['shared_endpoint_max_gap_m']}
        probes={'18949_r035':[71,72,153,159,214,215,252,282,290],'18949_r143':[172,173,174,280,281],'16121_r049':[74,106,158,209,251],'16121_r001':[105,149,163,172]}[cid]
        event_comparison=[]
        for f in probes:
            row={'frame':f}
            for v,r in variants.items():
                row[v]=probe(r,f)
                people=next(c for c in old_payload['clips'] if c['clip']['id']==cid)['players'] if v=='v2' else read(root/'clips'/cid/'players-v3.json')
                e=min(r['events'],key=lambda e:abs(e['frame']-f));person=next((p for p in people[f-r['valid_frames'][0]]['players'] if p['id']==e['mot_id']),None)
                row[v]['probe_player_xy']=person['xy'] if person else None;row[v]['probe_player_source']=person.get('source','v2历史球员轨迹') if person else None
                xyz=row[v]['trajectory_xyz'];row[v]['probe_ball_to_player_xy_m']=float(np.linalg.norm(np.array(xyz[:2])-person['xy'])) if xyz is not None and person else None
            event_comparison.append(row)
        common=set.intersection(*[{f for s in r['segments'] for f in s['holdout_frames']} for r in variants.values()])
        rows.append({'clip':cid,'metrics':metrics,'same_holdout_frames':all({f for s in r['segments'] for f in s['holdout_frames']}==common for r in variants.values()),'events':event_comparison,'segments':[{v:{'frames':[r['segments'][i]['frames'][0],r['segments'][i]['frames'][-1]],'holdout':r['segments'][i]['holdout'],'speed0_m_s':r['segments'][i]['speed0_m_s'],'degradation':r['segments'][i].get('degradation')} for v,r in variants.items()} for i in range(len(baseline['segments']))],'regression':'同一留出集合；严格人体约束后像素RMSE增加，保留并报告，不宣称无回归。' if metrics['tight_human']['holdout']['rmse_px']>metrics['v2']['holdout']['rmse_px'] else '同一留出集合像素RMSE未增加；不代表真实3D精度。'})
    write(root/'v2_vs_v3_comparison.json',{'protocol':results['protocol'],'baseline_protocol':old['protocol'],'clips':rows,'quality_approved':False})


def label(im,text,y=24,color=(230,230,230),scale=.55):
    cv2.putText(im,text,(10,y),cv2.FONT_HERSHEY_SIMPLEX,scale,(0,0,0),3,cv2.LINE_AA);cv2.putText(im,text,(10,y),cv2.FONT_HERSHEY_SIMPLEX,scale,color,1,cv2.LINE_AA)


def court(r,players=None,f=None,w=540,h=320):
    im=np.full((h,w,3),(30,24,18),np.uint8)
    # 四回合统一尺度，球场外点不裁入场内。
    def point(p):return (int((p[0]+5)/28*w),int(h-(p[1]+4)/17*h))
    for x in [0,6,9,12,18]:cv2.line(im,point([x,0]),point([x,9]),(190,190,190),2 if x==9 else 1)
    for y in [0,9]:cv2.line(im,point([0,y]),point([18,y]),(190,190,190),1)
    for s in r['segments']:
        cv2.polylines(im,[np.array([point(p) for p in s['xyz']],np.int32)],False,(70,160,225) if not s.get('degradation') else (180,110,220),1)
    if f is not None:
        s=next((s for s in r['segments'] if s['frames'][0]<=f<=s['frames'][-1]),None)
        if s:cv2.circle(im,point(s['xyz'][f-s['frames'][0]]),7,(20,220,255),-1)
        if players:
            for p in players[f-r['valid_frames'][0]]['players']:
                pos=point(p['xy']);cv2.circle(im,pos,4,(245,210,90),-1);cv2.putText(im,str(p['id']),pos,0,.4,(240,220,160),1)
    return im


def raw_frame(root,cid,f):
    cap=cv2.VideoCapture(str(root/'clips'/cid/'input.mp4'));cap.set(1,f);ok,im=cap.read();cap.release()
    if not ok:raise ValueError(f'缺视频帧{cid} {f}')
    return cv2.resize(im,(960,540))


def visual_audit(root,payload,oldpayload,diagnosis):
    audit=root/'visual_audit';audit.mkdir(exist_ok=True);manifest=[]
    # 已保存原片边界拼图；这里由同一确定性布局复建并叠加真实WHAM足点、支撑点。
    for cid,groups,name in [('18949_r035',[(1,[69,71,72]),(8,[149,153,159]),(5,[212,214,215]),(2,[278,280,282]),(2,[288,290,300])],'boundaries-men.jpg'),('16121_r049',[(12,[69,74,81]),(8,[100,106,113]),(9,[197,209,220]),(12,[288,299,308]),(13,[314,328,339])],'boundaries-women.jpg')]:
        r=next(c for c in payload['clips'] if c['clip']['id']==cid);records={(x['frame'],x['id']):x for x in read(root/'clips'/cid/'grounding-audit.json')['records']};tiles=[]
        for mid,frames in groups:
            for f in frames:
                im=raw_frame(root,cid,f);row=records.get((f,mid));p=next(x for x in r['players'][f-r['valid_frames'][0]]['players'] if x['id']==mid);x,y,w,h=p['bbox'];cx,cy=x+w/2,y+h/2
                if row:
                    for uv in row['feet_uv']:cv2.circle(im,tuple(np.rint(uv).astype(int)),3,(50,255,50),-1)
                    cv2.circle(im,tuple(np.rint(row['support_uv']).astype(int)),5,(255,255,0),2)
                x0=int(max(0,min(710,cx-125)));y0=int(max(0,min(300,cy-120)));tile=cv2.resize(im[y0:y0+240,x0:x0+250],(360,346));label(tile,f'{cid} D{mid} f{f}',22,(0,255,255));label(tile,'green: feet; cyan: support',335,scale=.48);tiles.append(tile)
        path=audit/name;cv2.imwrite(str(path),np.vstack([np.hstack(tiles[i:i+3]) for i in range(0,len(tiles),3)]));manifest.append({'path':str(path.relative_to(root)),'purpose':'原片足点/最低支撑与起落候选核查；曲线见clips/*/grounding-audit.json'})
    cid='18949_r035';r=next(c for c in payload['clips'] if c['clip']['id']==cid);old=next(c for c in oldpayload['clips'] if c['clip']['id']==cid);rows=[]
    for f in [72,153,159,214,252,290]:
        panels=[]
        for title,q in [('v2',old),('v3 tight',r)]:
            im=raw_frame(root,cid,f);s=next(s for s in q['segments'] if s['frames'][0]<=f<=s['frames'][-1]);uv=s['uv'][f-s['frames'][0]];cv2.circle(im,tuple(np.rint(uv).astype(int)),9,(0,215,255),2)
            ob=next((o for o in q['observations'] if o['frame']==f),None)
            if ob:cv2.circle(im,tuple(np.rint(ob['uv']).astype(int)),12,(100,255,100),2)
            e=min(q['events'],key=lambda e:abs(e['frame']-f));p=next((p for p in q['players'][f-q['valid_frames'][0]]['players'] if p['id']==e['mot_id']),None)
            if p and p.get('bbox'):x,y,w,h=np.rint(p['bbox']).astype(int);cv2.rectangle(im,(x,y),(x+w,y+h),(255,210,80),2)
            if title=='v3 tight' and abs(e['frame']-f)<=2:
                for wrist in e.get('wrist_audit',[]):
                    if 'uv' in wrist:cv2.drawMarker(im,tuple(np.rint(wrist['uv']).astype(int)),(255,230,30) if wrist['accepted'] else (80,80,255),cv2.MARKER_CROSS,12,2)
            im=cv2.resize(im,(480,270));label(im,f'{title} f{f} nearest event f{e["frame"]}')
            if title=='v3 tight' and abs(e['frame']-f)<=2 and not e['pose']:label(im,'WRIST REJECTED / WEAK GROUND',255,(80,80,255),.48)
            panels.extend([im,cv2.resize(court(q,q['players'],f),(360,270))])
        rows.append(np.hstack(panels))
    path=audit/'events-men-v2-v3.jpg';cv2.imwrite(str(path),np.vstack(rows));manifest.append({'path':str(path.relative_to(root)),'purpose':'男排六个争议探针原片投影/俯视v2与tight并排；黄模型、绿WASB、青球员'})
    cid='16121_r049';r=next(c for c in payload['clips'] if c['clip']['id']==cid);rows=[]
    for a,b in [(74,106),(106,158),(209,251)]:
        s=next(s for s in r['segments'] if s['frames'][0]==a);points=sorted(s['reprojection'],key=lambda x:x['residual_px'],reverse=True)
        chosen=list(dict.fromkeys([points[0]['frame'],points[1]['frame'],(a+b)//2,a,b]));chosen=sorted(chosen[:4]);tiles=[]
        for f in chosen:
            im=raw_frame(root,cid,f);uv=s['uv'][f-a];cv2.circle(im,tuple(np.rint(uv).astype(int)),9,(0,215,255),2);ob=next((o for o in r['observations'] if o['frame']==f),None)
            if ob:cv2.circle(im,tuple(np.rint(ob['uv']).astype(int)),12,(100,255,100),2);cv2.line(im,tuple(np.rint(uv).astype(int)),tuple(np.rint(ob['uv']).astype(int)),(255,100,255),1)
            label(im,f'f{f} segment {a}-{b} '+('UNREACHABLE' if f in diagnosis['flagged_frames'] else 'retained'),25,scale=.7);tiles.append(cv2.resize(im,(480,270)))
        rows.append(np.hstack(tiles))
    path=audit/'residual-women.jpg';cv2.imwrite(str(path),np.vstack(rows));manifest.append({'path':str(path.relative_to(root)),'purpose':'女排三段原片误差归因；绿候选、黄模型、紫残差；只标不可达孤立点，不隐藏其他偏差'})
    rows=[]
    for r in payload['clips']:
        old=next(c for c in oldpayload['clips'] if c['clip']['id']==r['clip']['id']);tiles=[]
        for name,q in [('v2',old),('tight',r),('fixed',r['alternatives']['fixed'])]:
            im=court(q);label(im,f'{r["clip"]["id"]} {name} RMSE {q["holdout"]["rmse_px"]:.2f}px');tiles.append(im)
        rows.append(np.hstack(tiles))
    path=audit/'overview-three-variants.jpg';cv2.imwrite(str(path),np.vstack(rows));manifest.append({'path':str(path.relative_to(root)),'purpose':'四回合统一尺度三变体俯视总览；紫段明确降级'})
    tiles=[]
    for cid,mid,frames in [('18949_r035',1,[61,79,80,81]),('18949_r035',8,[148,170,172,174]),('18949_r035',9,[187,204,205,206]),('18949_r035',2,[279,301,302,303]),('16121_r049',9,[198,219,223,226])]:
        records={(x['frame'],x['id']):x for x in read(root/'clips'/cid/'grounding-audit.json')['records']}
        for f in frames:
            record=records[(f,mid)];im=raw_frame(root,cid,f)
            for uv in record['feet_uv']:cv2.circle(im,tuple(np.rint(uv).astype(int)),3,(50,255,50),-1)
            x,y,w,h=record['bbox'];x0=int(max(0,min(710,x+w/2-125)));y0=int(max(0,min(300,y+h/2-120)))
            tile=cv2.resize(im[y0:y0+240,x0:x0+250],(320,307));label(tile,f'{cid} D{mid} f{f}',22,scale=.48);tiles.append(tile)
    cv2.imwrite(str(audit/'boundary-refinement.jpg'),np.vstack([np.hstack(tiles[i:i+4]) for i in range(0,len(tiles),4)]))
    manifest.append({'path':'visual_audit/boundary-refinement.jpg','purpose':'第6张起落边界复核：下降末段及最后支撑帧；不是精确离地真值'})
    write(audit/'manifest.json',{'protocol':payload['protocol'],'images':manifest,'image_count':len(manifest),'visual_quality_approved':False,'review_status':'待独立视觉复核与人类验收'})


def report(root):
    result=read(root/'results.json');plan=read(root/'plan.json');old=read(root/'v2/results.json');oldpayload=read(root/'v2/review/data.json');review=root/'review';review.mkdir(exist_ok=True)
    comparison(root,result,old)
    payload={'protocol':plan['protocol'],'limitations':plan['limitations']+['可信人体边界像素残差仅作诊断；硬红线通过不等于视觉质量通过。'],'clips':[],'gate_checks':read(root/'gate_checks.json')}
    diagnosis=None
    for r in result['clips']:
        cid=r['clip']['id'];rr=copy.deepcopy(r);previous=copy.deepcopy(next(c for c in oldpayload['clips'] if c['clip']['id']==cid));fixed=copy.deepcopy(next(c for c in result['variants']['fixed_human'] if c['clip']['id']==cid));players=read(root/'clips'/cid/'players-v3.json')
        d=review/cid;d.mkdir(exist_ok=True);video=d/'video.mp4'
        if not video.exists():video.symlink_to((root/'v2/review'/cid/'video.mp4').resolve())
        for q in [rr,fixed,previous]:q.update(title=previous['title'],video=f'{cid}/video.mp4',duration_s=previous['duration_s'])
        rr['players']=players;fixed['players']=players;rr['alternatives']={'fixed':fixed,'v2':previous}
        payload['clips'].append(rr)
        if cid=='16121_r049':
            diagnosis=diagnose(root,r,next(c for c in old['clips'] if c['clip']['id']==cid),plan)
            diagnosis['fixed_human']=diagnose(root,fixed,next(c for c in old['clips'] if c['clip']['id']==cid),plan)
            write(root/'clips'/cid/'residual-diagnosis.json',diagnosis)
    payload['residual_diagnosis']={k:diagnosis[k] for k in ['all_holdout','diagnostic_holdout','flagged_frames','segments','rule']}
    write(review/'data.json',payload);shutil.copyfile(Path(__file__).with_name('rally_linkage_review.html'),review/'index.html');shutil.copyfile(v3.REPO/'review_tools/client.js',review/'review-client.js')
    if not (review/'approval.json').exists():write(review/'approval.json',{'protocol':plan['protocol'],'status':'pending','quality_approved':False,'notes':'','clips':{c['clip']['id']:{'status':'pending','notes':''} for c in result['clips']}})
    visual_audit(root,payload,oldpayload,diagnosis)
    snapshot=root/'source/delivered';snapshot.mkdir(parents=True,exist_ok=True)
    for p in Path(__file__).parent.glob('*rally_linkage*'):shutil.copyfile(p,snapshot/p.name)
    for name in ['physics_solver.py','human_linkage.py','vnl_physics.py']:shutil.copyfile(Path(__file__).with_name(name),snapshot/name)
    print('报告生成',diagnosis['flagged_frames'],diagnosis['all_holdout'],diagnosis['diagnostic_holdout'],flush=True)
