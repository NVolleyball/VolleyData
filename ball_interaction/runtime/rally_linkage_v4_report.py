"""四回合审阅数据与五张定帧、同尺度的视觉对照。探针帧只用于报告。"""
import copy
from functools import lru_cache
from pathlib import Path
import shutil

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

if __package__:
    from . import rally_linkage_v4 as v4
else:
    import rally_linkage_v4 as v4

read,write=v4.read,v4.write
MODES=[v4.BASE,v4.STRUCT,v4.FULL]
W=528
BG='#14212b'
TEXT='#eef4f7'
GOLD='#ffbb48'
GREEN='#47f096'
PINK='#ff78c0'
BLUE='#4fddff'


@lru_cache(maxsize=12)
def font(size):
    return ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',size)


def caption(draw,xy,s,size=15,color=TEXT):
    draw.text(xy,s,font=font(size),fill=color,stroke_width=1,stroke_fill='#0b1318')


def projectables(r):
    return {f:(p,u) for s in r['segments'] for f,p,u in zip(s['frames'],s['xyz'],s['uv'])}


def mark(draw,xy,color,kind,r=5):
    x,y=xy
    if kind=='cross':
        draw.line([(x-r,y-r),(x+r,y+r)],fill=color,width=3)
        draw.line([(x-r,y+r),(x+r,y-r)],fill=color,width=3)
    elif kind=='box':
        draw.rectangle((x-r,y-r,x+r,y+r),outline=color,width=3)
    else:
        draw.ellipse((x-r,y-r,x+r,y+r),outline=color,width=3)


@lru_cache(maxsize=48)
def raw(root,cid,frame):
    im=v4.diagnosis.raw_frame(root,cid,frame)
    return Image.fromarray(cv2.cvtColor(im,cv2.COLOR_BGR2RGB))


def event_marks(e):
    info=e.get('low_pose')
    if info:
        return info['support_xyz'],info['raw_wrist_xyz'],e['xyz']
    return e['pose']['ground_xyz'],e['pose']['xyz'],e['xyz']


@lru_cache(maxsize=4)
def review_players(root,cid):
    return {row['frame']:row['players'] for row in read(root/'clips'/cid/'players.json')}


def photo(root,r,frame,camera,low=None):
    im=raw(root,r['clip']['id'],frame).copy()
    draw=ImageDraw.Draw(im)
    model=projectables(r)
    trail=[tuple(model[k][1]) for k in range(frame-5,frame+1) if k in model]
    if len(trail)>1:
        draw.line(trail,fill=GOLD,width=2)
    if frame in model:
        mark(draw,model[frame][1],GOLD,'ring',6)
    ob=next((x for x in r['observations'] if x['frame']==frame),None)
    if ob:
        mark(draw,ob['uv'],GREEN,'ring',10)
    if low:
        support,wrist,final=event_marks(low)
        s,w,p=[v4.base.project(camera,q)[0] for q in [support,wrist,final]]
        for uv,col,kind in [(s,BLUE,'box'),(w,PINK,'cross'),(p,GOLD,'ring')]:
            mark(draw,uv,col,kind,6)
        player=next(p for p in review_players(root,r['clip']['id'])[frame] if p['id']==low['mot_id'])
        x,y,bw,bh=player['bbox']
        cx,cy=np.clip([x+bw/2,y+bh/2],[120,66],[840,474]).astype(int)
        im=im.crop((cx-120,cy-66,cx+120,cy+66))
    return im


def label_positions(points,labels,blocked):
    """以帧号宽度、点位和已排标签作碰撞检查，优先使用最近的空白。"""
    boxes=list(blocked)+[(x-5,y-5,x+5,y+5) for x,y in points]
    placed=[]
    for (x,y),label in zip(points,labels):
        w=int(np.ceil(font(12).getlength(label)))+5
        choices=[]
        for dy in [-20,6,-36,22,-52,38]:
            for dx in [6,-w-6,16,-w-16,32,-w-32]:
                left=int(np.clip(x+dx,2,W-w-2))
                top=int(np.clip(y+dy,22,187))
                rect=(left,top,left+w,top+18)
                overlap=sum(max(0,min(rect[2]+2,b[2])-max(rect[0]-2,b[0]))*
                            max(0,min(rect[3]+2,b[3])-max(rect[1]-2,b[1])) for b in boxes)
                distance=(left+w/2-x)**2+(top+9-y)**2
                choices.append((overlap,distance,rect))
        rect=min(choices)[2]
        boxes.append(rect)
        placed.append(rect)
    return placed


def court(r,window=None,low=None,reference=None,layouts=None):
    im=Image.new('RGB',(W,245),BG)
    g=ImageDraw.Draw(im)
    def xy(pt):
        return (int(62+(pt[0]+2)*18),int(177-(pt[1])*13))
    g.rectangle((*xy([0,9]),*xy([18,0])),fill='#32534f',outline=TEXT,width=2)
    for x in [6,9,12]:
        g.line([xy([x,0]),xy([x,9])],fill=TEXT if x==9 else '#6b928b',width=2 if x==9 else 1)
    field_labels=[((254,6),'网'),((156,193),'边线 y=0'),((156,6),'边线 y=9'),
                  ((6,90),'底线 x=0'),((451,90),'底线 x=18')]
    reserved=[(x-2,y-2,x+int(font(12).getlength(label))+4,y+19) for (x,y),label in field_labels]
    for s in r['segments']:
        pts=[xy(p) for f,p in zip(s['frames'],s['xyz']) if window is None or window[0]<=f<=window[1]]
        if len(pts)>1:
            g.line(pts,fill=PINK if s.get('degradation') else GOLD,width=3)
    events=[e for e in r['events'] if window is None or window[0]<=e['frame']<=window[1]]
    points=[xy(e['xyz']) for e in events]
    labels=[str(e['frame']) for e in events]
    if low:
        x0=16 if event_marks(low)[0][0]>9 else W-148
        reserved.append((x0,58,x0+128,154))
    if window:
        boxes=label_positions(points,labels,reserved)
        if layouts is not None:
            def overlaps(a,b):
                return min(a[2],b[2])>max(a[0],b[0]) and min(a[3],b[3])>max(a[1],b[1])
            collisions=sum(overlaps(a,b) for i,a in enumerate(boxes) for b in boxes[:i])
            field_hits=sum(overlaps(a,b) for a in boxes for b in reserved)
            assert not collisions and not field_hits
            layouts.append(dict(clip=r['clip']['id'],variant=r['variant'],window=window,labels=labels,
                                boxes=boxes,label_collisions=collisions,reserved_collisions=field_hits))
        for pos,label,box in zip(points,labels,boxes):
            x0,y0,x1,y1=box
            line_end=(min(max(pos[0],x0),x1),min(max(pos[1],y0),y1))
            g.line([pos,line_end],fill='#a5b8c2',width=1)
            g.rectangle(box,fill=BG)
            caption(g,(x0+2,y0-2),label,12)
    for (x,y),label in field_labels:
        g.rectangle((x-2,y-1,x+font(12).getlength(label)+2,y+18),fill=BG)
        caption(g,(x,y),label,12)
    for e,pos in zip(events,points):
        mark(g,pos,BLUE if e['kind']=='inferred_net_touch' else GOLD,'ring',4)
    note=''
    if reference and r['events'][-1]['kind']=='floor' and window and window[1]>=reference['frame']-1:
        pt=r['events'][-1]['xyz']
        g.line([xy(reference['xyz']),xy(pt)],fill=PINK,width=3)
        mark(g,xy(reference['xyz']),PINK,'cross',5)
        mark(g,xy(pt),GOLD,'ring',6)
        note=f"落点 ({pt[0]:.2f}, {pt[1]:.2f}) m   距 v3 {np.linalg.norm(np.array(pt[:2])-reference['xyz'][:2]):.2f} m"
    if low:
        support,wrist,final=event_marks(low)
        # 俯视局部放大保持米制横纵同尺度，给相差不到半米的标记留出可读距离。
        x0=16 if support[0]>9 else W-148
        g.rectangle((x0,58,x0+128,154),fill='#192d38',outline='#79939d')
        caption(g,(x0+4,58),'支撑点局部 · 0.5 m',12)
        def local(p):
            return (x0+64+(p[0]-support[0])*60,118-(p[1]-support[1])*60)
        g.line([local(support),local(wrist),local(final)],fill='#b4c7cd',width=1)
        for p,col,kind in [(support,BLUE,'box'),(wrist,PINK,'cross'),(final,GOLD,'ring')]:
            mark(g,local(p),col,kind)
        for p,col,kind in [(support,BLUE,'box'),(wrist,PINK,'cross'),(final,GOLD,'ring')]:
            mark(g,xy(p),col,kind)
        note=f"支撑 x={support[0]:.2f}   原腕 x={wrist[0]:.2f}   接点 x={final[0]:.2f} m"
    if window and not low and reference and reference['kind']!='floor':
        inserted=[e for e in r['events'] if e['kind']=='inferred_net_touch' and window[0]<=e['frame']<=window[1]]
        if inserted:
            e=inserted[0]
            note=f"推断网点 f{e['frame']}  y={e['xyz'][1]:.2f} m　z={e['xyz'][2]:.2f} m"
    caption(g,(10,214),note,15)
    return im


def stack(images,vertical):
    w=sum(i.width for i in images) if not vertical else max(i.width for i in images)
    h=sum(i.height for i in images) if vertical else max(i.height for i in images)
    out=Image.new('RGB',(w,h),BG)
    off=0
    for im in images:
        out.paste(im,(0,off) if vertical else (off,0))
        off+=im.height if vertical else im.width
    return out


def bar(s,width,height=34):
    im=Image.new('RGB',(width,height),'#243744')
    caption(ImageDraw.Draw(im),(9,3),s,17)
    return im


def panel(root,r,fs,window,cams,reference,low_id=None,layouts=None):
    parts=[bar(r['variant'],W)]
    low=next((e for e in r['events'] if e['id']==low_id),None)
    for group in [fs[i:i+2] for i in range(0,len(fs),2)]:
        tiles=[]
        for f in group:
            image=photo(root,r,f,cams[f],low)
            width=W//len(group)
            # 非低姿帧裁出球路和球员附近；各变体同帧使用同一个裁框。
            if low is None and len(group)>1:
                ob=next((o['uv'] for o in r['observations'] if o['frame']==f),None)
                if ob is None:
                    nearby=min(r['observations'],key=lambda o:abs(o['frame']-f))
                    ob=nearby['uv']
                cx,cy=np.clip(ob,[190,110],[770,430]).astype(int)
                image=image.crop((cx-190,cy-110,cx+190,cy+110))
            h=290 if low else 153
            image=ImageOps.pad(image,(width,h),method=Image.Resampling.LANCZOS,color=BG)
            caption(ImageDraw.Draw(image),(5,3),f'f{f}',15)
            tiles.append(image)
        parts.append(stack(tiles,False))
    parts.append(court(r,window,low,reference,layouts))
    return stack(parts,True)


def visual_audit(root,variants,plan):
    dest=root/'review/visual_audit'
    dest.mkdir(exist_ok=True,parents=True)
    by_id={m:{r['clip']['id']:r for r in variants[m]} for m in MODES}
    cams={cid:v4.v3.cameras_for(read(root/'clips'/cid/'projection.json'),plan)[0] for cid in by_id[v4.BASE]}
    images=[]
    tile_checks=[]
    layouts=[]
    men='18949_r035'
    women='16121_r049'
    jobs=[
        ('men_r035_spikes_compare.jpg','男排两次扣球与界线',MODES,
         [(men,(159,172),[159,160,165,170],None),(men,(290,304),[290,292,299,304],None)]),
        ('men_r035_low_pose_compare.jpg','男排低姿支撑、手腕与接球点',[v4.BASE,v4.FULL],
         [(men,(88,94),[91],'e2'),(men,(212,218),[215],'e8')]),
        ('women_r049_net_compare.jpg','女排争议过网段与过网后投影',MODES,
         [(women,(209,251),[209,214,218,219,220,221,224,238,245,251],None)]),
        ('historical_regression_compare.jpg','历史回合关键帧与俯视回归检查',[v4.BASE,v4.FULL],
         [('16121_r001',(75,216),[105,149,172,213],None),('18949_r143',(82,299),[93,172,174,281],None)]),
        ('all_clips_2d_overview.jpg','四回合完整俯视',MODES,
         [(cid,None,[],None) for cid in by_id[v4.BASE]])]
    for name,title,modes,groups in jobs:
        width=W*len(modes)
        legend=['金线 球路','金圈 球点／事件']
        if any(f in {o['frame'] for o in by_id[v4.BASE][cid]['observations']} for cid,_,fs,_ in groups for f in fs):
            legend.append('绿圈 WASB')
        if any(low for _,_,_,low in groups):
            legend.extend(['蓝框 支撑','粉叉 原腕'])
        if any(w and by_id[v4.BASE][cid]['events'][-1]['kind']=='floor' and
               w[1]>=by_id[v4.BASE][cid]['events'][-1]['frame']-1 for cid,w,_,_ in groups):
            legend.append('粉叉 v3 落点')
        clips_windows=[(by_id[m][cid],w) for cid,w,_,_ in groups for m in modes]
        if any(s.get('degradation') and (not w or s['frames'][0]<w[1] and s['frames'][-1]>w[0])
               for r,w in clips_windows for s in r['segments']):
            legend.append('粉线 降级段')
        if any(e['kind']=='inferred_net_touch' and (not w or w[0]<=e['frame']<=w[1])
               for r,w in clips_windows for e in r['events']):
            legend.append('蓝圈 推断网点')
        rows=[bar(title,width,38),bar('　'.join(legend),width)]
        for cid,window,fs,low in groups:
            caption_text=f"{cid}　"+(f"f{window[0]}–{window[1]}" if window else '完整回合')
            if name=='men_r035_spikes_compare.jpg':
                caption_text+='　接球后回合继续' if window[0]==159 else '　终结落点与边线'
            rows.append(bar(caption_text,width))
            reference=by_id[v4.BASE][cid]['events'][-1]
            rows.append(stack([panel(root,by_id[m][cid],fs,window,cams[cid],reference,low,layouts) for m in modes],False))
        path=dest/name
        assembled=stack(rows,True)
        assembled.save(path,quality=92,optimize=True)
        im=cv2.imread(str(path))
        assert im is not None and im.shape[1]==width and im.shape[0]>=700
        assert np.isfinite(im).all() and np.std(im)>20
        rgb=cv2.cvtColor(im,cv2.COLOR_BGR2RGB)
        y=0
        for row in rows:
            if row.height>100:
                for j,mode in enumerate(modes):
                    original=np.asarray(row)[:,W*j:W*(j+1)].astype(float)
                    decoded=rgb[y:y+row.height,W*j:W*(j+1)]
                    mae=float(np.mean(np.abs(decoded-original)))
                    assert mae<8 and decoded.std()>16
                    tile_checks.append(dict(file=name,mode=mode,y=y,height=row.height,jpeg_mean_abs_error=mae,
                                            decoded_std=float(decoded.std())))
            y+=row.height
        assert y==im.shape[0]
        images.append(dict(path=str(path.relative_to(root)),title=title,width=width,height=im.shape[0],
                           bytes=path.stat().st_size,legend=legend,modes=modes,rows=[dict(clip=c,trajectory_window=w,video_frames=fs,event=e) for c,w,fs,e in groups]))
    manifest=dict(images=images,count=len(images),decoded=True,dimensions_checked=True,visual_quality_approved=False)
    write(dest/'manifest.json',manifest)
    write(dest/'validation.json',dict(image_count=len(images),tile_count=len(tile_checks),panels=tile_checks,
                                      label_count=sum(len(x['labels']) for x in layouts),label_layouts=layouts,
                                      passed=True,independent_visual_review='pending'))
    return images


def report(root):
    result=read(root/'results.json')
    plan=read(root/'plan.json')
    gate=read(root/'gate_checks.json')
    logs=read(root/'decision_log.json')['clips']
    review=root/'review'
    review.mkdir(exist_ok=True)
    variants=result['variants']
    images=visual_audit(root,variants,plan)
    comparison={}
    clips=[]
    for i,full in enumerate(variants[v4.FULL]):
        cid=full['clip']['id']
        folder=root/'clips'/cid
        directory=review/cid
        directory.mkdir(exist_ok=True)
        video=directory/'video.mp4'
        if not video.exists():
            video.symlink_to((root/'v3/review'/cid/'video.mp4').resolve(strict=True))
        alternatives={}
        compare={}
        for m in MODES:
            r=copy.copy(variants[m][i])
            assert r['clip']['id']==cid
            r.update(title=f"{r['clip']['title']} · R{r['clip']['rally']}",video=f'{cid}/video.mp4',
                     duration_s=(r['valid_frames'][1]-r['valid_frames'][0]+1)/r['clip']['fps'])
            r['players']=read(root/'v3/clips'/cid/'players-v3.json') if m==v4.BASE else read(folder/'players.json')
            alternatives[m]=r
            compare[m]=dict(common_holdout=r['common_holdout'],own_holdout=r['holdout'],
                            own_clean_holdout=r.get('own_clean_holdout',r['common_holdout']['clean']),
                            events=[dict(id=e['id'],frame=e['frame'],xyz=e['xyz']) for e in r['events']])
        rr=alternatives.pop(v4.FULL)
        rr['alternatives']=alternatives
        clips.append(rr)
        comparison[cid]=compare
    write(root/'comparison.json',dict(protocol=v4.PROTOCOL,protocol_revision=plan['protocol_revision'],clips=comparison))
    payload=dict(protocol=v4.PROTOCOL,limitations=plan['limitations'],clips=clips,decision_log=logs,images=images,
                 gate_checks={k:gate[k] for k in ['passed','counts']})
    write(review/'data.json',payload)
    shutil.copyfile(Path(__file__).with_name('rally_linkage_review.html'),review/'index.html')
    shutil.copyfile(v4.v3.REPO/'review_tools/client.js',review/'review-client.js')
    if not (review/'approval.json').exists():
        write(review/'approval.json',dict(protocol=v4.PROTOCOL,status='pending',quality_approved=False,notes='',
                                         clips={cid:dict(status='pending',notes='') for cid in comparison}))
