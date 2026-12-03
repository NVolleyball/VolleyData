"""v2.1第二轮视觉抽检：共同量纲、可读标签、脚点完整ROI及关键点裁片前后对照。"""
import textwrap
import cv2
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from rally_tracking import read

METHODS=['B0','L1','L2A','L2B']
COLORS={'L':(70,180,255),'R':(235,210,90),'removed':(80,80,255),'U':(220,135,220)}


def label(im,s,xy,scale=.4,color=(240,240,240),background=True):
    x,y=map(int,xy);(w,h),base=cv2.getTextSize(s,cv2.FONT_HERSHEY_SIMPLEX,scale,1)
    x=int(np.clip(x,0,max(0,im.shape[1]-w-4)));y=int(np.clip(y,h+3,max(h+3,im.shape[0]-base-3)))
    if background:
        y0,y1=max(0,y-h-3),min(len(im),y+base+3);x0,x1=max(0,x-2),min(im.shape[1],x+w+3)
        im[y0:y1,x0:x1]=(im[y0:y1,x0:x1].astype(float)*.25+np.array([12,18,24])*.75).astype(np.uint8)
    cv2.putText(im,s,(x,y),cv2.FONT_HERSHEY_SIMPLEX,scale,color,1,cv2.LINE_AA)


def cross_links(v):
    return [e for e in v.get('association',{}).get('accepted',[]) if e['from_mot']!=e['to_mot']]


def draw_overlay(im,v,f):
    im=im.copy()
    for p in v['players']+v.get('unassigned',[]):
        s=p['states'][f];color=COLORS['U'] if p['id'].startswith('U') else COLORS[p['side']]
        if s['status']=='occlusion_untrusted':color=COLORS['removed']
        if s['bbox']:
            x,y,w,h=map(int,s['bbox']);cv2.rectangle(im,(x,y),(x+w,y+h),color,2)
            label(im,f'{p["id"]}/D{s["mot_id"]}',(x,y-5),.44,color)
        if s['image_ground'] and s['image_ground'][0] is not None:
            cv2.drawMarker(im,tuple(np.rint(s['image_ground']).astype(int)),color,cv2.MARKER_CROSS,12,2)
    for o in v.get('removed_observations',[]):
        if o['frame']==f:
            x,y,w,h=map(int,o['bbox']);cv2.rectangle(im,(x,y),(x+w,y+h),COLORS['removed'],2)
            label(im,f'?/D{o["mot_id"]}',(x,y-5),.44,COLORS['removed'])
    return im


def expanded_roi(c,f,mids,aspect=1.6):
    """按当帧目标整框与所有方案脚点共同包络；目标漏检则保留同侧全景，绝不截脚。"""
    obs=[o for o in c['observations'] if o['frame']==f];targets=[o for o in obs if o['mot_id'] in mids]
    if not targets:
        sides={p['side'] for p in c['variants']['B0']['players'] if set(p['aliases'])&set(mids)}
        targets=[o for o in obs if o.get('side') in sides] or obs
    if not targets:return [0,0,960,540]
    points=[]
    for o in targets:
        x,y,w,h=o['bbox'];points.extend([[x,y],[x+w,y+h]])
    for v in c['variants'].values():
        for p in v['players']+v.get('unassigned',[]):
            s=p['states'][f]
            if s['mot_id'] in mids and s.get('image_ground') and s['image_ground'][0] is not None:
                x,y=s['image_ground']
                if 0<=x<960 and 0<=y<540:points.append([x,y])
    pts=np.array(points);low=pts.min(axis=0)-[35,32];high=pts.max(axis=0)+[35,38];center=(low+high)/2
    w=max(400,high[0]-low[0]);h=max(260,high[1]-low[1]);w=max(w,h*aspect);h=max(h,w/aspect)
    w=min(960,w);h=min(540,h);x=np.clip(center[0]-w/2,0,960-w);y=np.clip(center[1]-h/2,0,540-h)
    return [int(x),int(y),int(np.ceil(w)),int(np.ceil(h))]


def target_events(v,mids):
    out=[]
    for p in v['players']+v.get('unassigned',[]):
        for e in p['events']:
            if any(s['mot_id'] in mids for s in p['states'][e['takeoff']:e['landing']+1]):out.append({'identity':p['id'],**e})
    return out


def short_reason(e):
    mapping={'corrected':'PASS','landing_asymmetry_rejected':'height step / no return',
             'landing_return_unavailable_rejected':'return evidence missing','low_contact_rejected':'low contact',
             'occlusion_swap_risk_rejected':'swap risk','identity_mismatch_rejected':'ReID mismatch',
             'insufficient_ground_rejected':'ground context missing','overlap_rejected':'overlap context',
             'anchor_motion_rejected':'anchor motion','identity_unavailable_rejected':'ReID missing'}
    reasons=e.get('rejection_reasons') or [e['status']]
    return ', '.join(mapping.get(x,x) for x in reasons)


def compare_sheet_v21(root,c,frames,file,focus_mids=None):
    from rally_occlusion_report import court_panel
    women=focus_mids is None
    if women:
        references=read(root/'review/diagnostics.json')['references']
        focus_mids=[r['mot_id'] for r in references if r['clip']==c['id']]
    cross={m:cross_links(c['variants'][m]) for m in ['L2A','L2B']}
    headings=[]
    for m,edges in cross.items():
        pairs=', '.join(f'D{e["from_mot"]}->D{e["to_mot"]}' for e in edges) or 'none'
        headings.extend(textwrap.wrap(f'{m} actual cross-MOT links (whole clip): {pairs}',140))
    header=86+24*len(headings);rowheight=380;sheet=np.full((header+len(frames)*rowheight,1920,3),(22,28,34),np.uint8)
    label(sheet,f'v2.1 | {c["id"]} | shared frame and ROI; black-backed labels; unknown identities retained',(15,25),.67)
    for j,(key,desc) in enumerate([('L','orange: left'),('R','cyan: right'),('removed','red: untrusted'),('U','purple: unresolved U')]):
        label(sheet,desc,(15+j*470,52),.57,COLORS[key])
    for i,line in enumerate(headings):label(sheet,line,(15,78+24*i),.55)
    for k,m in enumerate(METHODS):label(sheet,m,(k*480+10,header-6),.63)
    cap=cv2.VideoCapture(str(root/'clips'/c['id']/'input.mp4'));panels=[]
    for row,f in enumerate(frames):
        cap.set(cv2.CAP_PROP_POS_FRAMES,f);ok,im=cap.read();assert ok;im=cv2.resize(im,(960,540))
        roi=expanded_roi(c,f,focus_mids,1.6);x,y,w,h=roi
        for col,m in enumerate(METHODS):
            v=c['variants'][m];canvas=draw_overlay(im,v,f);tile=np.full((rowheight,480,3),(22,28,34),np.uint8)
            if women:
                tile[:158,:280]=cv2.resize(canvas,(280,158))
                # 单目标局部栏只为审阅，基于参考目标原框自动包络，不影响推理。
                targets=[o for o in c['observations'] if o['frame']==f and o['mot_id'] in focus_mids]
                if targets:
                    bb=targets[0]['bbox'];z0=int(max(0,bb[0]-20));z1=int(min(960,bb[0]+bb[2]+20))
                    y0=int(max(0,bb[1]-28));y1=int(min(540,bb[1]+bb[3]+30))
                    crop=canvas[y0:y1,z0:z1];tile[:240,280:]=cv2.resize(crop,(200,240))
                events=target_events(v,focus_mids)
                nearest=min(events,key=lambda e:abs((e['takeoff']+e['landing'])/2-f)) if events else None
                lines=[f'f{f}  focus '+','.join('D'+str(i) for i in focus_mids)]
                if nearest:lines += [f'{nearest["identity"]} {nearest["takeoff"]}-{nearest["landing"]}']+textwrap.wrap(short_reason(nearest),34)
                else:lines.append('No event candidate')
                for j,line in enumerate(lines[:5]):label(tile,line,(8,180+j*15),.38)
            else:tile[:260]=cv2.resize(canvas[y:y+h,x:x+w],(480,260))
            tile[270:380,:180]=court_panel(v,f,180,110,focus_mids)
            lines=[f'f{f}  {m}']
            for mid in focus_mids:
                found=False
                for p in v['players']+v.get('unassigned',[]):
                    s=p['states'][f]
                    if s['mot_id']==mid:
                        lines.append(f'{p["id"]}/D{mid} sameIoU={s.get("same_side_iou",0):.2f}')
                        lines.append(s['status']);found=True;break
                if not found and any(o['frame']==f and o['mot_id']==mid for o in v.get('removed_observations',[])):
                    lines.append(f'?/D{mid} occlusion_untrusted')
            for j,line in enumerate(lines[:6]):label(tile,line,(187,287+j*17),.37)
            sheet[header+row*rowheight:header+(row+1)*rowheight,col*480:(col+1)*480]=tile
            panels.append({'frame':f,'method':m,'roi_960':roi,'labels':lines})
    cap.release();cv2.imwrite(str(root/'review/visual_audit'/file),sheet,[cv2.IMWRITE_JPEG_QUALITY,94])
    return {'file':file,'dimensions':[1920,len(sheet)],'panels':panels,'cross_mot_links':cross,'focus_mot':focus_mids,
            'roi_policy':'完整框和接地点包络向下扩展，目标缺失时展示同侧全景；没有帧号分支'}


def curve_sheet_v21(root,c,spec):
    from rally_occlusion_report import owner
    lo,hi=spec['jump_window'];mids=spec['focus_original_mot'];series={};all_heights=[]
    for mid in mids:
        base=[]
        for f in range(lo,min(hi,lo+5)+1):
            _,s=owner(c['variants']['B0'],f,mid)
            if s and s.get('pose_signal'):base.append(s['pose_signal'])
        baseline=np.median(base,axis=0) if base else np.zeros(2)
        for m in METHODS:
            rows=[];q=[]
            for f in range(lo,hi+1):
                p,s=owner(c['variants'][m],f,mid);o=next((o for o in c['observations'] if o['frame']==f and o['mot_id']==mid),None)
                rows.append((f,p,s,o));q.append(np.array(s['pose_signal'])-baseline if s and s.get('pose_signal') else [np.nan,np.nan])
            q=np.array(q);all_heights.extend(q[np.isfinite(q)]);series[mid,m]=(rows,q)
    limits=[float(min(all_heights))-.08,float(max(all_heights))+.08] if all_heights else [-1,1]
    fig,axes=plt.subplots(9,4,figsize=(19.2,18.6),dpi=100,gridspec_kw={'height_ratios':[1.1,.9,.8,.9,1.1,.9,.8,.9,1.3]})
    fig.suptitle('v2.1 | shared Y scales across B0 / L1 / L2A / L2B | q is normalized image height, not altitude',fontsize=13)
    event_manifest={}
    for col,m in enumerate(METHODS):
        v=c['variants'][m];event_manifest[m]=[]
        for k,mid in enumerate(mids):
            rows,q=series[mid,m];a,b,d,labels=axes[k*4:k*4+4,col]
            a.set_title(f'{m} | original D{mid}',fontsize=12)
            a.plot(range(lo,hi+1),q[:,0],label='foot',color='#1686a3',lw=1.4);a.plot(range(lo,hi+1),q[:,1],label='hip',color='#cf971f',lw=1.4)
            a.set_ylim(limits);a.set_ylabel('q - shared start baseline\n[body heights]',fontsize=8)
            b.plot(range(lo,hi+1),[s.get('contact') if s and s.get('contact') is not None else np.nan for _,_,s,_ in rows],label='contact',color='#268459')
            b.plot(range(lo,hi+1),[o.get('same_side_iou',0) if o else np.nan for _,_,_,o in rows],label='same-side IoU',color='#ce4944')
            b.plot(range(lo,hi+1),[o.get('cross_net_iou',0) if o else np.nan for _,_,_,o in rows],label='cross-net IoU',color='#888888',ls='--')
            b.set_ylim(-.03,1.03);b.set_ylabel('contact / IoU\n[0-1]',fontsize=8)
            d.plot(range(lo,hi+1),[s.get('reid_change') if s and s.get('reid_change') is not None else np.nan for _,_,s,_ in rows],label='ReID window distance',color='#82449d')
            d.set_ylim(0,1);d.set_ylabel('cosine distance\n[unitless]',fontsize=8);d.set_xlabel('frame',fontsize=8)
            for f,p,s,o in rows:
                if o and o['untrusted']:
                    for ax in [a,b,d]:ax.axvspan(f-.5,f+.5,color='#cc5a4a',alpha=.14,lw=0)
            events=[e for e in target_events(v,[mid]) if e['takeoff']<=hi and e['landing']>=lo]
            for e in events:a.axvspan(e['takeoff'],e['landing'],color='#3bba94' if e['status']=='corrected' else '#d18244',alpha=.12)
            labels.axis('off');lines=[]
            for e in events:
                line=f'{e["identity"]} {e["takeoff"]}-{e["landing"]}: {short_reason(e)}'
                lines.extend(textwrap.wrap(line,43));event_manifest[m].append({'mot_id':mid,**e})
            if len(lines)>6:lines=lines[:5]+[f'... full {len(events)} event records in manifest']
            labels.text(0,.98,'\n'.join(lines) or 'No candidate on this chain',va='top',fontsize=8,linespacing=1.35,transform=labels.transAxes,
                        bbox={'facecolor':'#f4f4f4','edgecolor':'#dddddd','pad':4})
            for ax in [a,b,d]:ax.set_xlim(lo,hi);ax.grid(alpha=.2);ax.tick_params(labelsize=8);ax.legend(fontsize=7,loc='upper right')
        ax=axes[8,col];ax.set_title('XY trajectories: seed slots and unresolved chains',fontsize=9)
        ax.plot([0,18,18,0,0],[0,0,9,9,0],color='gray');ax.axvline(9,color='gray',lw=.8)
        for p in v['players']+v.get('unassigned',[]):
            if p['id'] in spec['focus_slots'] or any(s['mot_id'] in mids for s in p['states'][lo:hi+1]):
                xy=np.array([[np.nan,np.nan] if s['xy'][0] is None else s['xy'] for s in p['states'][lo:hi+1]])
                ax.plot(xy[:,0],xy[:,1],lw=1,label=p['id'])
        ax.set_xlim(-2,20);ax.set_ylim(-2,11);ax.set_xlabel('court x [m]',fontsize=8);ax.set_ylabel('court y [m]',fontsize=8);ax.legend(fontsize=7,ncol=4);ax.tick_params(labelsize=8)
    fig.tight_layout(rect=[0,0,1,.98],h_pad=.7,w_pad=1.2);file='men_jump_curves_compare.jpg'
    fig.savefig(root/'review/visual_audit'/file,dpi=100);plt.close(fig)
    return {'file':file,'dimensions':[1920,1860],'window':[lo,hi],'shared_y_limits':{'normalized_height':limits,'contact_iou':[-.03,1.03],'reid':[0,1],'court_x_m':[-2,20],'court_y_m':[-2,11]},
            'events':event_manifest,'baseline':'每个原MOT使用B0窗口前6帧中位数，四列相同；非每列自行居中'}


def paste_crop(canvas,frame,box,x,y,w,h):
    if box is None:return
    x0,y0,x1,y1=box;crop=frame[y0:y1,x0:x1]
    if not crop.size:return
    scale=min(w/crop.shape[1],h/crop.shape[0]);crop=cv2.resize(crop,None,fx=scale,fy=scale)
    canvas[y:y+len(crop),x:x+crop.shape[1]]=crop


def jersey_sheet_v21(root,data,plan):
    previous=__import__('pathlib').Path(plan['previous_experiment']);tilew,tileh=320,390
    height=90+len(data['clips'])*2*tileh;canvas=np.full((height,1920,3),(24,30,36),np.uint8);entries=[]
    label(canvas,'v2.1 jersey audit | LEFT: old area/sharpness winner | RIGHT: best geometry-filtered torso',(15,30),.7)
    label(canvas,'All 12 seeded MOTs per clip; no valid torso remains blank. Geometry proxy is not proof of readable digits. OCR unavailable.',(15,62),.55)
    for ci,c in enumerate(data['clips']):
        before=read(previous/'features'/f'{c["id"]}-jersey.json');after=read(root/'features'/f'{c["id"]}-jersey.json')
        mids=[p['aliases'][0] for p in c['variants']['B0']['players']];cap=cv2.VideoCapture(str(root/'clips'/c['id']/'input.mp4'))
        for j,mid in enumerate(mids):
            old=[d for d in before if d['mot_id']==mid];new=[d for d in after if d['mot_id']==mid and d['readability_proxy']]
            first=max(old,key=lambda d:d['width']*d['height']*min(d['laplacian_variance'],500)) if old else None
            second=max(new,key=lambda d:d['width']*d['height']*min(d['laplacian_variance'],500)) if new else None
            x=(j%6)*tilew;y=90+(ci*2+j//6)*tileh
            for index,d in enumerate([first,second]):
                if d:
                    cap.set(cv2.CAP_PROP_POS_FRAMES,d['frame']);ok,frame=cap.read();assert ok
                    paste_crop(canvas,frame,d['crop_box'],x+6+index*160,y+26,148,220)
                    label(canvas,f'f{d["frame"]} {d["width"]}x{d["height"]}px',(x+5+index*160,y+262),.36)
                else:label(canvas,'NO VALID CROP',(x+5+index*160,y+120),.35,COLORS['removed'])
            label(canvas,f'{c["id"]} D{mid}',(x+6,y+19),.45)
            assessed=next((d for d in after if first and d['frame']==first['frame'] and d['mot_id']==mid),None)
            reasons=assessed['filter_reasons'] if assessed else ['no_old_sample']
            lines=textwrap.wrap('Old winner: '+(', '.join(reasons) or 'geometry passed'),45)
            if second:lines.append(f'New shoulder/torso={second["shoulder_width_torso_height_ratio"]:.2f}')
            lines.append(f'Accepted candidates: {len(new)} | OCR: none')
            for k,line in enumerate(lines[:6]):label(canvas,line,(x+6,y+282+17*k),.34)
            entries.append({'clip':c['id'],'mot_id':mid,'before':first,'before_geometry_assessment':assessed,'after':second,'accepted_candidates':len(new)})
        cap.release()
    file='jersey_crops_audit.jpg';cv2.imwrite(str(root/'review/visual_audit'/file),canvas,[cv2.IMWRITE_JPEG_QUALITY,94])
    return {'file':file,'dimensions':[1920,height],'samples':entries,'selection':'首轮面积/清晰度赢家与本轮几何过滤后赢家逐人并排；包括无合格裁片者，完整12×2名额，不挑好人'}
