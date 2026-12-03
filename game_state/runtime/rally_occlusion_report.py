"""四组同帧审阅、紧凑拼图、重点诊断与三参考事件的事后核查。

audit_only中的帧号/身份只用于报告；不回流任何推理参数或结果。
"""
import copy
import json
import shutil
from collections import Counter
from pathlib import Path

import cv2
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

from rally_tracking import read,write
from rally_occlusion_repair import METHODS,ROOT
from rally_occlusion_features import unit


AUDITS=[('men_net_occlusion_compare.jpg','男排网前遮挡四方案对照'),
        ('men_jump_curves_compare.jpg','男排起落、接触、重叠、ReID与球场轨迹'),
        ('men_fragment_relink_compare.jpg','男排碎片接续四方案对照'),
        ('women_regression_check.jpg','女排起落与近网回归检查'),
        ('jersey_crops_audit.jpg','男女排清晰非重叠球衣裁片')]


def decorate_baseline(c,root,plan):
    """只在派生审阅数据补诊断，results.json的B0逐点数据不变。"""
    lookup={(o['frame'],o['mot_id']):o for o in c['observations']};body=np.load(root/'inputs'/f'{c["id"]}-body.npz')
    features=np.load(root/'features'/f'{c["id"]}.npz')['global_reid']
    for p in c['variants']['B0']['players']:
        for f,s in enumerate(p['states']):
            o=lookup.get((f,s['mot_id']));s.update(max_iou=o['max_iou'] if o else 0,max_ioa=o['max_ioa'] if o else 0,
                                                 same_side_iou=o.get('same_side_iou',0) if o else 0,cross_net_iou=o.get('cross_net_iou',0) if o else 0,
                                                 contact=None,pose_signal=None,reid_change=None)
            if o:
                i=o['feature_index'];con=body['contact'][i];q=body['q'][i]/body['height'][i]
                s['contact']=float(np.max(con)) if np.isfinite(con).all() else None
                s['pose_signal']=q.tolist() if np.isfinite(q).all() else None
                win=plan['connector']['appearance_window_frames'];left=[];right=[]
                for g in range(max(0,f-win),min(c['frames'],f+win)):
                    other=lookup.get((g,p['states'][g]['mot_id']))
                    if other:(left if g<f else right).append(features[other['feature_index']])
                if left and right:s['reid_change']=float(np.clip(1-unit(np.mean(left,axis=0))@unit(np.mean(right,axis=0)),0,2))


def owner(v,frame,mid):
    for p in v['players']+v.get('unassigned',[]):
        if p['states'][frame]['mot_id']==mid:return p,p['states'][frame]
    return None,None


def diagnostics(data,plan):
    output={'protocol':plan['protocol'],'meaning':'所有数值为开发诊断，不是身份或场地位置准确率。',
            'windows':{},'references':[],'quality_approved':False,'visual_audit_status':'pending_external_visual_agent'}
    for c in data['clips']:
        spec=plan['audit_only'].get(c['id'],{});lo,hi=spec.get('jump_window',c['main_shot'])
        mids=spec.get('focus_original_mot',[]);window={}
        for name,v in c['variants'].items():
            rows=[]
            for f in range(lo,hi+1):
                for mid in mids:
                    p,s=owner(v,f,mid);o=next((o for o in c['observations'] if o['frame']==f and o['mot_id']==mid),None)
                    rows.append({'frame':f,'mot_id':mid,'identity':p['id'] if p else None,
                                 'removed_for_overlap_or_bridge':any(x['frame']==f and x['mot_id']==mid for x in v.get('removed_observations',[])),
                                 'status':s['status'] if s else ('occlusion_untrusted' if o and o['untrusted'] else 'unassigned_or_missing'),
                                 'xy':s['xy'] if s else None,'max_iou':o['max_iou'] if o else None,
                                 'contact':s.get('contact') if s else None,'reid_change':s.get('reid_change') if s else None})
            eventlist=[{'identity':p['id'],**e} for p in v['players']+v.get('unassigned',[]) for e in p['events']
                       if e['takeoff']<=hi and e['landing']>=lo and
                       (not mids or any(s['mot_id'] in mids for s in p['states'][max(lo,e['takeoff']):min(hi,e['landing'])+1]))]
            window[name]={'range':[lo,hi],'focus_mot':mids,'rows':rows,'events':eventlist,
                          'focus_status_counts':dict(Counter(r['status'] for r in rows)),
                          'nominal_slot_window':{p['id']:{'states':dict(Counter(s['status'] for s in p['states'][lo:hi+1])),
                            'position_frames':sum(s['xy'][0] is not None for s in p['states'][lo:hi+1])}
                            for p in v['players'] if p['id'] in spec.get('focus_slots',[])},
                          'links':v.get('association',{}).get('accepted',[]),'summary':v['summary']}
        output['windows'][c['id']]=window
    # 仅report加载既有参考评测，由差值恢复当时生效的人工起落，避免用过时WHAM plan中的早落地标记。
    ref=read(Path(plan['paths']['grounding'])/'evaluation.json')
    for r in ref['reference_events']:
        original=r['matched_events'][0];a=original['takeoff']-original['takeoff_difference'];b=original['landing']-original['landing_difference']
        c=next(c for c in data['clips'] if c['id']==r['clip']);item={'clip':c['id'],'mot_id':r['track_id'],'label':r['label'],'reference':[a,b],'methods':{}}
        for name,v in c['variants'].items():
            candidates=[]
            for p in v['players']+v.get('unassigned',[]):
                for e in p['events']:
                    if e['takeoff']>=b or e['landing']<=a:continue
                    owned=sum(s['mot_id']==r['track_id'] for s in p['states'][max(a,e['takeoff']):min(b,e['landing'])+1])
                    if owned:
                        candidates.append({'identity':p['id'],'takeoff':e['takeoff'],'landing':e['landing'],'status':e['status'],
                                           'boundary_difference':[e['takeoff']-a,e['landing']-b],
                                           'rejection_reasons':e.get('rejection_reasons',[]),'reid_distance':e.get('reid_distance'),
                                           'owned_reference_observations':owned,'source':e.get('source','v1'),
                                           'pre_anchor':e.get('pre_anchor'),'post_anchor':e.get('post_anchor'),'landing_return':e.get('landing_return')})
            candidates.sort(key=lambda e:(-e['owned_reference_observations'],sum(abs(x) for x in e['boundary_difference'])))
            best=candidates[0] if candidates else None
            item['methods'][name]={'best_match':best,'all_matches':candidates,
                                   'preserved':bool(best and best['status']=='corrected'),
                                   'interpretation':'拒止或缺失为回归风险，不能用合成测试通过宣称原三例全部保留'}
        output['references'].append(item)
    return output


def text(im,label,xy,size=.38,color=(235,235,235),thickness=1):
    cv2.putText(im,label,xy,cv2.FONT_HERSHEY_SIMPLEX,size,color,thickness,cv2.LINE_AA)


def court_panel(v,f,w=180,h=110,focus=None):
    panel=np.full((h,w,3),(30,37,42),np.uint8)
    def pos(xy):return tuple(np.rint([10+(xy[0]+2)*(w-20)/22,h-15-(xy[1]+2)*(h-25)/13]).astype(int))
    cv2.rectangle(panel,pos([0,9]),pos([18,0]),(140,160,165),1)
    cv2.line(panel,pos([9,0]),pos([9,9]),(180,190,195),1)
    for p in v['players']+v.get('unassigned',[]):
        s=p['states'][f];col=(210,140,210) if p['id'].startswith('U') else ((80,180,255) if p['side']=='L' else (230,210,90))
        if focus and p['id'] not in focus and s['mot_id'] not in focus:col=tuple(int(x*.4) for x in col)
        for a,b in zip(p['states'][max(0,f-20):f],p['states'][max(0,f-20)+1:f+1]):
            if a['xy'][0] is not None and b['xy'][0] is not None:cv2.line(panel,pos(a['xy']),pos(b['xy']),col,1)
        if s['xy'][0] is not None:
            cv2.circle(panel,pos(s['xy']),3,col,-1);text(panel,p['id'],tuple(np.array(pos(s['xy']))+[3,-3]),.27,col)
    return panel


def compare_sheet(root,c,frames,file,focus_mids=None):
    if read(root/'plan.json')['protocol']=='vnl_rally_tracking_v2_1':
        from rally_occlusion_audit_v21 import compare_sheet_v21
        return compare_sheet_v21(root,c,frames,file,focus_mids)
    cap=cv2.VideoCapture(str(root/'clips'/c['id']/'input.mp4'));width=480;rowheight=342
    sheet=np.full((len(frames)*rowheight+44,1920,3),(22,28,34),np.uint8);manifest=[]
    for k,m in enumerate(METHODS):text(sheet,m+' | '+c['id'],(k*width+10,29),.72)
    for row,f in enumerate(frames):
        cap.set(cv2.CAP_PROP_POS_FRAMES,f);ok,im=cap.read()
        if not ok:raise RuntimeError('拼图视频解码失败')
        im=cv2.resize(im,(960,540));raw=[o for o in c['observations'] if o['frame']==f]
        if focus_mids:
            target=[o for o in raw if o['mot_id'] in focus_mids]
            # 固定该行共同视野，所有方案使用完全相同裁剪。
            center=np.mean([[o['bbox'][0]+o['bbox'][2]/2,o['bbox'][1]+o['bbox'][3]/2] for o in target],axis=0) if target else [480,270]
            x0=int(np.clip(center[0]-200,0,560));y0=int(np.clip(center[1]-100,0,340));roi=[x0,y0,400,200]
        else:roi=[0,0,960,540]
        for col,m in enumerate(METHODS):
            v=c['variants'][m];tile=np.full((rowheight,width,3),(22,28,34),np.uint8);canvas=im.copy();labels=[]
            for p in v['players']+v.get('unassigned',[]):
                s=p['states'][f]
                if s['bbox']:
                    color=(210,140,210) if p['id'].startswith('U') else ((80,180,255) if p['side']=='L' else (230,210,90))
                    if s['status']=='occlusion_untrusted':color=(70,80,255)
                    x,y,w,h=map(int,s['bbox']);cv2.rectangle(canvas,(x,y),(x+w,y+h),color,1)
                    text(canvas,f'{p["id"]}/D{s["mot_id"]}',(x,max(10,y-4)),.4,color)
                    if focus_mids and s['mot_id'] in focus_mids:labels.append(f'{p["id"]}/D{s["mot_id"]} I={s.get("max_iou",0):.2f} {s["status"]}')
                    if s['image_ground'] and s['image_ground'][0] is not None:cv2.drawMarker(canvas,tuple(np.rint(s['image_ground']).astype(int)),color,cv2.MARKER_CROSS,8,1)
            for o in v.get('removed_observations',[]):
                if o['frame']==f:
                    x,y,w,h=map(int,o['bbox']);cv2.rectangle(canvas,(x,y),(x+w,y+h),(70,80,255),1)
                    text(canvas,f'?/D{o["mot_id"]}',(x,max(10,y-4)),.4,(70,80,255))
                    if focus_mids and o['mot_id'] in focus_mids:labels.append(f'?/D{o["mot_id"]} I={o["max_iou"]:.2f} occlusion_untrusted')
            x,y,w,h=roi;tile[:232]=cv2.resize(canvas[y:y+h,x:x+w],(480,232))
            tile[232:342,:180]=court_panel(v,f,180,110,focus_mids)
            text(tile,f'f{f}  {m}',(188,250),.48)
            if not labels:
                labels=[f'Known {sum(p["states"][f]["xy"][0] is not None for p in v["players"])}/12',
                        f'U observations {sum(p["states"][f]["bbox"] is not None for p in v.get("unassigned",[]))}',
                        f'Overlap max {max([o["max_iou"] for o in raw] or [0]):.2f}']
            for j,label in enumerate(labels[:5]):text(tile,label,(188,267+j*15),.32)
            sheet[44+row*rowheight:44+(row+1)*rowheight,col*width:(col+1)*width]=tile
            manifest.append({'frame':f,'method':m,'roi_960':roi,'labels':labels})
    cap.release();cv2.imwrite(str(root/'review/visual_audit'/file),sheet,[cv2.IMWRITE_JPEG_QUALITY,92])
    return {'file':file,'dimensions':[1920,len(sheet)],'panels':manifest}


def curve_sheet(root,c,spec):
    if read(root/'plan.json')['protocol']=='vnl_rally_tracking_v2_1':
        from rally_occlusion_audit_v21 import curve_sheet_v21
        return curve_sheet_v21(root,c,spec)
    lo,hi=spec['jump_window'];mids=spec['focus_original_mot'];fig,axes=plt.subplots(7,4,figsize=(19.2,12.6),dpi=100)
    fig.suptitle(c['id']+' | same original MOT observations; U = unresolved chain; blank = no reliable observation',fontsize=13)
    for col,name in enumerate(METHODS):
        v=c['variants'][name]
        for k,mid in enumerate(mids):
            rows=[]
            for f in range(lo,hi+1):
                p,s=owner(v,f,mid);o=next((o for o in c['observations'] if o['frame']==f and o['mot_id']==mid),None)
                rows.append((f,p,s,o))
            a,b,d=axes[k*3:k*3+3,col];a.set_title(f'{name} | original D{mid}',fontsize=11)
            for dim,color,label in [(0,'#1c85a8','foot'),(1,'#da9a22','hip')]:
                q=np.array([s.get('pose_signal',[np.nan,np.nan])[dim] if s and s.get('pose_signal') else np.nan for _,_,s,_ in rows])
                if np.isfinite(q).any():q-=np.nanmedian(q)
                a.plot(range(lo,hi+1),q,color=color,label=label,lw=1)
            b.plot(range(lo,hi+1),[s.get('contact') if s and s.get('contact') is not None else np.nan for _,_,s,_ in rows],label='contact',color='#25855a')
            b.plot(range(lo,hi+1),[o['max_iou'] if o else np.nan for _,_,_,o in rows],label='max IoU',color='#d45245');b.set_ylim(-.05,1.05)
            d.plot(range(lo,hi+1),[s.get('reid_change') if s and s.get('reid_change') is not None else np.nan for _,_,s,_ in rows],label='ReID window distance',color='#854aa5')
            d.set_ylim(0,1)
            seen=set()
            for f,p,s,o in rows:
                if o and o['untrusted']:
                    for ax in [a,b,d]:ax.axvspan(f-.5,f+.5,color='#cc5a4a',alpha=.13,lw=0)
                if p and p['id'] not in seen:
                    seen.add(p['id']);d.text(f,.8,p['id'],fontsize=6,rotation=90)
            for p in v['players']+v.get('unassigned',[]):
                for e in p['events']:
                    if e['takeoff']<=hi and e['landing']>=lo and any(s['mot_id']==mid for s in p['states'][max(lo,e['takeoff']):min(hi,e['landing'])+1]):
                        a.axvspan(e['takeoff'],e['landing'],color='#3bba94' if e['status']=='corrected' else '#d18244',alpha=.15)
                        a.text(max(lo,e['takeoff']),a.get_ylim()[0],f'{e["takeoff"]}-{e["landing"]}\n{e["status"].replace("_rejected"," X")}',fontsize=5.5)
            for ax in [a,b,d]:ax.set_xlim(lo,hi);ax.grid(alpha=.2);ax.tick_params(labelsize=7);ax.legend(fontsize=6,loc='upper right')
        ax=axes[6,col];ax.set_title('Court XY: seeded L2/L3 and visible D8/D9 U chains',fontsize=8)
        ax.plot([0,18,18,0,0],[0,0,9,9,0],color='gray');ax.axvline(9,color='gray',lw=.8)
        for p in v['players']+v.get('unassigned',[]):
            if p['id'] in spec['focus_slots'] or any(s['mot_id'] in mids for s in p['states'][lo:hi+1]):
                points=np.array([[np.nan,np.nan] if s['xy'][0] is None else s['xy'] for s in p['states'][lo:hi+1]])
                ax.plot(points[:,0],points[:,1],lw=1,label=p['id'])
        ax.set_xlim(-2,20);ax.set_ylim(-2,11);ax.legend(fontsize=6,ncol=4);ax.tick_params(labelsize=7)
    fig.tight_layout(rect=[0,0,1,.97]);file='men_jump_curves_compare.jpg';fig.savefig(root/'review/visual_audit'/file,dpi=100);plt.close(fig)
    return {'file':file,'dimensions':[1920,1260],'window':[lo,hi],'original_mot':mids,
            'notes':'浅红=高重叠；绿=通过事件，橙=拒绝；曲线按原MOT观测逐帧寻找归属，底部以纯链显示真实断裂。'}


def jersey_sheet(root,data,plan):
    if plan['protocol']=='vnl_rally_tracking_v2_1':
        from rally_occlusion_audit_v21 import jersey_sheet_v21
        return jersey_sheet_v21(root,data,plan)
    width,height=1920,950;canvas=np.full((height,width,3),(24,30,36),np.uint8);entries=[]
    text(canvas,'Jersey crop audit | native source pixels; resized for display; no installed offline OCR',(18,30),.7)
    for row,c in enumerate(data['clips']):
        diagnostics=read(root/'features'/f'{c["id"]}-jersey.json');by_mid={}
        for d in diagnostics:
            score=d['width']*d['height']*min(d['laplacian_variance'],500)
            if d['mot_id'] not in by_mid or score>by_mid[d['mot_id']][0]:by_mid[d['mot_id']]=(score,d)
        chosen=[v[1] for v in sorted(by_mid.values(),key=lambda x:-x[0])[:8]];cap=cv2.VideoCapture(str(root/'clips'/c['id']/'input.mp4'))
        for col,d in enumerate(chosen):
            cap.set(cv2.CAP_PROP_POS_FRAMES,d['frame']);ok,frame=cap.read();assert ok
            x0,y0,x1,y1=d['crop_box'];crop=frame[y0:y1,x0:x1];scale=min(218/crop.shape[1],280/crop.shape[0]);crop=cv2.resize(crop,None,fx=scale,fy=scale)
            x=col*240+10;y=60+row*440;canvas[y:y+len(crop),x:x+crop.shape[1]]=crop
            labels=[c['id'],f'D{d["mot_id"]} f{d["frame"]}',f'native {d["width"]} x {d["height"]} px',f'sharpness {d["laplacian_variance"]:.1f}',
                    'OCR: '+(str(d['ocr']) if d['ocr'] is not None else 'unavailable'),'readability proxy: '+str(d['readability_proxy'])]
            for j,label in enumerate(labels):text(canvas,label,(x,y+300+j*19),.4)
            entries.append({'clip':c['id'],**d})
        cap.release()
    file='jersey_crops_audit.jpg';cv2.imwrite(str(root/'review/visual_audit'/file),canvas,[cv2.IMWRITE_JPEG_QUALITY,94])
    return {'file':file,'dimensions':[width,height],'samples':entries,'selection':'每个原MOT取面积×清晰度最高非重叠样本，每片前8名；全部候选另存features/*-jersey.json，非结果挑选'}


def cross_links_for_report(v):
    return [e for e in v.get('association',{}).get('accepted',[]) if e['from_mot']!=e['to_mot']]


def report(root):
    plan=read(root/'plan.json');data=read(root/'results.json');review=root/'review';audit=review/'visual_audit';audit.mkdir(exist_ok=True,parents=True)
    for c in data['clips']:decorate_baseline(c,root,plan)
    diag=diagnostics(data,plan);write(review/'diagnostics.json',diag)
    manifests=[]
    for c in data['clips']:
        spec=plan['audit_only'].get(c['id'],{})
        if 'net_frames' in spec:
            manifests.append(compare_sheet(root,c,spec['net_frames'],'men_net_occlusion_compare.jpg',spec['focus_original_mot']))
            manifests.append(curve_sheet(root,c,spec))
            fragment_mids=sorted({mid for p in c['variants']['B0']['players'] if p['id'] in spec['focus_slots'] for mid in p['aliases']})
            manifests.append(compare_sheet(root,c,spec['fragment_frames'],'men_fragment_relink_compare.jpg',fragment_mids))
        else:manifests.append(compare_sheet(root,c,spec['frames'],'women_regression_check.jpg'))
    manifests.append(jersey_sheet(root,data,plan));write(audit/'manifest.json',{'protocol':plan['protocol'],'status':'pending_external_visual_agent_round_2' if plan['protocol']=='vnl_rally_tracking_v2_1' else 'pending_external_visual_agent',
         'images':manifests,'checklist':['串人是否仍存在，不能把空缺当纠错','高重叠是否显示拒止','起落是否有真实接地支持','三原参考事件与女排是否退化','U链和跨MOT重连是否可信'],
         'diagnostics':'../diagnostics.json','quality_approved':False})
    readability={}
    for c in data['clips']:
        samples=read(root/'features'/f'{c["id"]}-jersey.json')
        readability[c['id']]={'samples':len(samples),
            'width_min_median_max':[int(min(x['width'] for x in samples)),float(np.median([x['width'] for x in samples])),int(max(x['width'] for x in samples))],
            'height_min_median_max':[int(min(x['height'] for x in samples)),float(np.median([x['height'] for x in samples])),int(max(x['height'] for x in samples))],
            'before_readability_proxy_count':sum(x.get('before_readability_proxy',x['readability_proxy']) for x in samples),
            'filter_reasons':dict(Counter(reason for x in samples for reason in x.get('filter_reasons',[]))),
            'readability_proxy_count':sum(x['readability_proxy'] for x in samples),'ocr_positive':sum(x['ocr'] is not None for x in samples)}
    write(root/'jersey-readability.json',{'meaning':'尺寸与拉普拉斯方差只是可读性代理，不是已读出号码或视觉确认','clips':readability})
    index={'protocol':plan['protocol'],'clips':plan['clips'],'methods':METHODS,'audit':[{'file':f,'title':title} for f,title in AUDITS]}
    write(review/'index.json',index);(review/'data').mkdir(exist_ok=True)
    for c in data['clips']:
        spec=plan['audit_only'].get(c['id'],{});keyframes=sorted(set(sum([spec.get(k,[]) for k in ['net_frames','fragment_frames','frames']],[])))
        variants={}
        for name,v in c['variants'].items():
            variants[name]={'summary':v['summary'],'removed_observations':v.get('removed_observations',[]),
                            'links':v.get('association',{}).get('accepted',[])}
            for group in ['players','unassigned']:
                variants[name][group]=[]
                for p in v.get(group,[]):
                    compact={k:p[k] for k in ['id','side','aliases']}
                    compact['events']=[{k:e[k] for k in ['takeoff','landing','status','source','reid_distance','rejection_reasons','landing_return'] if k in e} for e in p['events']]
                    compact['states']=[None if s['bbox'] is None and s['xy'][0] is None and s['status'] in ['missing','outside_main_shot'] else
                                       {k:s[k] for k in ['status','method','xy','image_ground','bbox','mot_id','max_iou','max_ioa','same_side_iou','cross_net_iou','contact','reid_change','conflicts'] if k in s}
                                       for s in p['states']]
                    variants[name][group].append(compact)
        (review/'data'/f'{c["id"]}.json').write_text(json.dumps({**{k:c[k] for k in ['id','title','fps','frames','main_shot']},'variants':variants,'keyframes':keyframes,'global_overlap_counts':[sum(o['untrusted'] for o in c['observations'] if o['frame']==f) for f in range(c['frames'])]},ensure_ascii=False,separators=(',',':'),allow_nan=False))
    shutil.copyfile(Path(__file__).with_name('rally_occlusion_repair_review.html'),review/'index.html');shutil.copyfile(ROOT/'review_tools/client.js',review/'client.js')
    if not (review/'approval.json').exists():write(review/'approval.json',{'status':'pending','quality_approved':False,'items':{}})
    lines=['# 网前遮挡止血与离线身份纠错对照','',f'协议：`{plan["protocol"]}`；唯一权威数值：`results.json`；参数：`plan.json`。',
           '', '运行交付与质量验收分离：完整运行不代表身份纠错成功。正式审批保持pending。',
           '', '## 同协议结果','', '| 视频 | 方案 | 名额有框 | 名额有位置 | 重叠拒止/剥离 | 通过/候选事件 | 纯段/连接/跨MOT | U链/观测 |',
           '|---|---|---:|---:|---:|---:|---:|---:|']
    for c in data['clips']:
        for name,v in c['variants'].items():
            s=v['summary'];lines.append(f'| {c["id"]} | {name} | {s["observed_player_frames"]}/{s["expected_player_frames"]} | {s["position_player_frames"]} | {s["overlap_rejected_player_frames"]}/{s["all_removed_overlap_observations"]} | {s["corrected_events"]}/{s["events"]} | {s["pure_segments"]}/{s["accepted_links"]}/{s["cross_mot_links"]} | {s["unassigned_chains"]}/{s["unassigned_observations"]} |')
    lines+=['','## 三原参考事件事后检查','','参考只由report读取；使用原evaluation.json恢复当时生效的参考边界，未读WHAM plan中过时的早落地标记。']
    for r in diag['references']:
        lines.append('\n- '+r['label']+'，参考 '+str(r['reference'])+'：')
        for m,v in r['methods'].items():
            b=v['best_match'];lines.append('  - '+m+'：'+(f'{b["identity"]} {b["takeoff"]}–{b["landing"]}，{b["status"]}，偏差{b["boundary_difference"]}' if b else '无匹配候选'))
    lines+=['','## 实现与边界','',
            '- L1不改身份；新扫描失败的旧事件以legacy_safety_candidate重审，避免将原腾空区当普通地面。统计保留候选来源。',
            '- L2先剥离高重叠及其间至多2帧抖动；只有种子链分配L/R名额，其余链保留U编号。被剥离观测完整保存；名额覆盖下降不能解释为准确率变化。',
            '- v2.1使用广播接触口径与最多3帧锚点外移，增加落地基线回落及同侧长遮挡风险门控；参考是否保留以本报告逐项结果为准。',
            '- 本机四个Python环境未发现OCR包，系统无Tesseract；L2B实际使用三分区HSV/纹理及双向球场速度外推。',
            '- v2.1只将同侧高重叠及跨网极端重叠列入风险，单帧轻擦阈值保留诊断而不切纯；所有阈值在新plan冻结。',
            '- v2.1迭代执行路径连接；歧义只比较时间上互斥的真实候选，unmatched_cost只作绝对代价上限，6v6种子互斥保护；无人工换ID。',
            '- 无逐帧真值，不能验证ID交换是否彻底消失。短段平均外观、跳跃框底速度与WHAM缓存内串人仍是限制。',
            '- 五张拼图及manifest交给Antigravity视觉子Agent。当前未执行该外部视觉审查，更未获得用户终审。',
            '', '## 复现','', '在仓库根执行`source ./paths.local.sh`，使用WHAM解释器运行`game_state/runtime/rally_occlusion_repair.py --experiment experiments/20261203_game_state_rally_occlusion_repair_v2 prepare|features|run|report`。已有plan时不要重跑prepare；features由WHAM解释器导出已有关键点为NPZ，core只复用首轮特征并处理图像，无需安装joblib。',
            '', '推理不重跑YOLOX、Deep-EIoU或WHAM，已有raw/contact/pose_signal和只读tracking关键点置信映射到纯身份后重新重建。所有原帧、拒绝及未确认短段保留。']
    if plan.get('previous_experiment'):
        previous=read(Path(plan['previous_experiment'])/'results.json')
        previous_diagnostics=read(Path(plan['previous_experiment'])/'review/diagnostics.json')
        from rally_occlusion_repair import summary
        comparison={'old_protocol':previous['protocol'],'new_protocol':plan['protocol'],'metrics':'相同原片/主镜头分母，覆盖不代表精度','clips':[],
                    'references_before':previous_diagnostics['references'],'references_after':diag['references']}
        lines+=['','## v2与v2.1核心对照','','| 视频 | 方案 | 有框人帧 v2→v2.1 | 有位置人帧 | 12框帧数 | U链 | 参考事件通过 |','|---|---|---:|---:|---:|---:|---:|']
        for c in data['clips']:
            old=next(x for x in previous['clips'] if x['id']==c['id']);item={'clip':c['id'],'methods':{}}
            for method in METHODS:
                before=summary(old['variants'][method],old);after=c['variants'][method]['summary']
                item['methods'][method]={'before':before,'after':after,'cross_mot_links':cross_links_for_report(c['variants'][method])}
                def pair(key):return str(before[key])+'→'+str(after[key])
                refs=sum(r['methods'][method]['preserved'] for r in diag['references'] if r['clip']==c['id'])
                lines.append(f'| {c["id"]} | {method} | {pair("observed_player_frames")} | {pair("position_player_frames")} | {pair("all_12_observed_frames")} | {pair("unassigned_chains")} | {refs} |')
            comparison['clips'].append(item)
        write(root/'comparison-v2-v21.json',comparison)
        lines+=['','首轮实验目录及注册只读保留。历史与本轮仅做同口径比较，不将旧协议分数混为新协议权威结果。',
                '关键点球衣诊断包括过滤前赢家和过滤后赢家、无合格裁片者；不把朝向代理当作数字已可读。']
    (root/'README.md').write_text('\n'.join(lines)+'\n')
    snap=root/'source-final';snap.mkdir(exist_ok=True)
    for p in Path(__file__).parent.glob('*rally_occlusion*'):
        if p.is_file():shutil.copyfile(p,snap/p.name)
    print('已生成5张拼图、诊断、四方案审阅及实验README',flush=True)
