"""为实际触发的干净出口建号和四人局部回接生成独立复核拼图。"""
import argparse
from pathlib import Path
from PIL import Image, ImageDraw

from net_ab_review import BG, MUTED, Frames, color, crop_view, roi, text
from net_ab_experiment import read, save
from net_gen_review import frame_owners, frame_index


def render(root,cid):
    clip = read(root/'clips'/cid/'result.json')
    windows = read(root/'jobs'/cid/'windows.json')['clips'][cid]
    dec = clip['variants']['AB']['window_decisions']
    selected = [w for w in windows if dec[w['id']].get('initialized_at_clean_exit')
                or (w['eligible'] and len(w['lanes'])==4)]
    if not selected:
        return
    src = Frames(root,cid)
    by_frame = frame_index(clip)
    owners = frame_owners(clip['variants']['AB'])
    width,height=1184,250
    sheet=Image.new('RGB',(width,43+height*len(selected)),BG)
    draw=ImageDraw.Draw(sheet)
    text(draw,(8,6),cid+'   首次分离建号与四人回接复核',22)
    evidence=[]
    try:
        for i,w in enumerate(selected):
            wid=w['id']
            q=dec[wid]
            birth=q.get('initialized_at_clean_exit')
            y=43+i*height
            label=('首次干净分离，发放名额 '+' '.join(birth)) if birth else ('四人只回接 '+str(q.get('partial_mapping',q['mapping'])))
            text(draw,(6,y),wid+'   '+label,17)
            after=w['after'][0]
            fs=[w['before'][0] if w['before'] else w['start'],w['end'],after, min(clip['main_shot'][1],after+round(2*clip['fps']))]
            if birth:
                after=q['initialization_frame']
                fs=[w['start'],after, min(clip['main_shot'][1],after+round(3*clip['fps'])),clip['main_shot'][1]-3]
            mids=set(w['members']+w['incoming']+w['outgoing'])
            panels=[]
            for j,f in enumerate(fs):
                rows=[r for mid,r in by_frame[f].items() if mid in mids]
                center=roi(rows,296/157,margin=21,lower=105)
                tile=crop_view(src,f,center,(296,157))
                d=ImageDraw.Draw(tile);l,t,r,b=center
                labels=[]
                for row in rows:
                    m=row['mot_id'];x1,y1,bw,bh=row['bbox']
                    box=((x1-l)*296/(r-l),(y1-t)*157/(b-t),(x1+bw-l)*296/(r-l),(y1+bh-t)*157/(b-t))
                    d.rectangle(box,outline=color(m),width=2)
                    text(d,(max(box[0],0),max(0,box[1]-16)),'D'+str(m),13,color(m))
                    labels.append(f'D{m} {owners[f][m]}')
                x=j*296;sheet.paste(tile,(x,y+26));text(draw,(x+4,y+186),f'f{f}  '+'  '.join(labels[:2]),15)
                text(draw,(x+4,y+212),'  '.join(labels[2:]),15,MUTED)
                panels.append(dict(frame=f,labels=labels))
            evidence.append(dict(window=wid,panels=panels))
    finally:
        src.cap.release()
    audit=root/'review/visual_audit'
    sheet.save(audit/f'{cid}_identity_recheck.jpg',quality=92)
    save(audit/f'{cid}_identity_recheck.json',dict(clip=cid,windows=evidence))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--experiment',type=Path,required=True)
    args=p.parse_args()
    for c in read(args.experiment/'plan.json')['clips']:
        render(args.experiment,c['id'])
