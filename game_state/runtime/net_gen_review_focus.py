"""冻结身份推理后，生成人工指定锚点与非触球拦网的回看证据。"""
import argparse
import os
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from net_ab_review import BG, MUTED, Frames, color, crop_view, read, roi, save, select_focus, text, write
from net_gen_review import METHODS, frame_index, frame_owners


def render(root,cid,rows,name,title):
    c=read(root/"clips"/cid/"result.json")
    obs=frame_index(c);v=Frames(root,cid)
    owners={m:frame_owners(c["variants"][m]) for m in METHODS}
    states={m:{(s["frame"],s["mot_id"]): (p,s) for p in c["variants"][m]["players"]+c["variants"][m].get("unassigned",[])
               for s in p["states"] if s["bbox"] is not None} for m in METHODS}
    sheet=Image.new("RGB",(1152,77+len(rows)*272),BG);draw=ImageDraw.Draw(sheet)
    text(draw,(8,0),cid+"   "+title,20)
    text(draw,(8,31),"图下按 D 编号显示 L1 / B / AB 的名额与 AB 的球场坐标（米）；∅ 表示该方案在此帧拒绝位置。",15,MUTED)
    panels=[]
    try:
        for i,row in enumerate(rows):
            frames,mids,targets=row["frames"],row["members"],row["focus"]
            y=77+i*272
            text(draw,(7,y),row["label"],16)
            obs_rows=[[obs[f][m] for m in mids if m in obs[f]] for f in frames]
            box=roi([o for group in obs_rows for o in group],288/158,margin=14,lower=105)
            for j,(f,group) in enumerate(zip(frames,obs_rows)):
                x=j*288;tile=crop_view(v,f,box,(288,158))
                select_focus(group,box[0],box[1],288/(box[2]-box[0]),158/(box[3]-box[1]),ImageDraw.Draw(tile),
                             {m:("场边" if obs[f].get(m,{}).get("roster_rejection") else owners["AB"][f].get(m,"—")) for m in mids})
                sheet.paste(tile,(x,y+27));text(draw,(x+4,y+187),f"f{f}",15,MUTED)
                for k,mid in enumerate(targets):
                    labels="/".join(owners[m][f].get(mid,"—") for m in METHODS)
                    entry=states["AB"].get((f,mid))
                    xy=entry[1]["xy"] if entry else [None,None]
                    loc="∅" if xy[0] is None else ",".join(f"{n:.1f}" for n in xy)
                    rejected=obs[f].get(mid,{}).get("rejected_roster_slot")
                    if rejected:
                        slot=next(p for p in c["variants"]["AB"]["players"] if p["id"]==rejected)
                        pos=slot["states"][f]["xy"]
                        loc="∅" if pos[0] is None else ",".join(f"{n:.1f}" for n in pos)
                        caption=f"D{mid} 场边误框   {rejected} 场上坐标 {loc}"
                    else:
                        caption=f"D{mid}  {labels}  ({loc})"
                    text(draw,(x+4,y+207+k*19),caption,14,color(mid))
                details={}
                for mid in targets:
                    methods={}
                    for key in METHODS:
                        record=states[key].get((f,mid))
                        if record:
                            p,s=record
                            methods[key]=dict(owner=p["id"],xy=s["xy"],method=s["method"],status=s["status"],
                                             coincident_events=[dict(takeoff=e["takeoff"],landing=e["landing"],status=e["status"])
                                                                for e in p["events"] if e["takeoff"]-3<=f<=e["landing"]+3])
                    rejected=obs[f].get(mid,{}).get("rejected_roster_slot")
                    if rejected:
                        methods["excluded_roster"]={m:next(p for p in c["variants"][m]["players"] if p["id"]==rejected)["states"][f]["xy"] for m in METHODS}
                    details[mid]=methods
                panels.append(dict(frame=f,roi=box,players=details))
    finally:
        v.cap.release()
    audit=root/"review/visual_audit"
    rec=save(sheet,audit/(name+".jpg"),dict(clip=cid,kind="posthoc",rows=rows,panels=panels))
    write(audit/(name+".json"),rec)


def galleries(root,cid,wid):
    clip=read(root/"clips"/cid/"result.json")
    variants=clip["variants"]
    b,ab=(variants[k]["window_decisions"][wid] for k in ("B","AB"))
    w=next(w for w in read(root/"jobs"/cid/"windows.json")["clips"][cid] if w["id"]==wid)
    decisions=read(root/"jobs"/cid/"parts/decisions.json")["clips"][cid][wid]
    banks=decisions["gallery_frames"];obs=frame_index(clip);v=Frames(root,cid)
    def clean(f,mid):
        r=obs[f].get(mid)
        if not r:return (-1,0)
        return (1-max(r.get("same_side_ioa",0),r.get("cross_net_ioa",0)),r["bbox"][3])
    tile_w,tile_h=196,231
    sheet=Image.new("RGB",(tile_w*6,110+2*(tile_h+38)),BG);d=ImageDraw.Draw(sheet)
    sam=read(root/"jobs"/cid/"sam/decisions.json")["clips"][cid][wid]
    text(d,(7,0),cid+"   "+wid+"   初版 SAM / KPR 配对分歧与最终 AB",19)
    text(d,(7,31),f"窗 f{w['start']}–{w['end']}    SAM {sam['mapping']}   KPR {b['mapping']}   最终 AB {ab['mapping']}",16)
    labels=["约 −1 秒","约 −0.5 秒","KPR 入口","KPR 出口","约 +0.5 秒","约 +1 秒"]
    for j,title in enumerate(labels):text(d,(j*tile_w+7,77),title,15,MUTED)
    panels=[]
    try:
        for i,mid in enumerate(w["members"]):
            frames=[]
            for side,factor in [("before",1),("before",.5),("before",0),("after",0),("after",.5),("after",1)]:
                if factor:
                    target=(w["start"]-clip["fps"]*factor if side=="before" else w["end"]+clip["fps"]*factor)
                    candidates=range(max(clip["main_shot"][0],round(target)-4),min(clip["main_shot"][1],round(target)+4)+1)
                else:
                    candidates=banks[side][str(mid)]
                select=max((f for f in candidates if mid in obs[f]),key=lambda f:clean(f,mid),default=None)
                frames.append(select)
            y=110+i*(tile_h+38)
            for j,f in enumerate(frames):
                pos=j*tile_w
                if f is None:
                    text(d,(pos+9,y+90),"无观测",16,MUTED);continue
                box=roi([obs[f][mid]],tile_w/tile_h,margin=7,lower=18)
                tile=crop_view(v,f,box,(tile_w,tile_h))
                x0,y0,x1,y1=box;x,yb,bw,bh=obs[f][mid]["bbox"]
                xx=(x-x0)*tile_w/(x1-x0); yy=(yb-y0)*tile_h/(y1-y0)
                ImageDraw.Draw(tile).rectangle((xx,yy,xx+bw*tile_w/(x1-x0),yy+bh*tile_h/(y1-y0)),outline=color(mid),width=1)
                sheet.paste(tile,(pos,y));text(d,(pos+5,y+tile_h+3),f"D{mid}   f{f}",16,color(mid))
                panels.append(dict(frame=f,mot_id=mid,stage=labels[j],roi=box))
    finally:
        v.cap.release()
    audit=root/"review/visual_audit";name=f"gallery_{cid}_{wid}"
    write(audit/(name+".json"),save(sheet,audit/(name+".jpg"),dict(clip=cid,window=wid,kind="posthoc_parts",
                                                                 kpr_gallery_frames=banks,panels=panels)))


def four_person(root):
    cid="18949_r137"
    w=next(w for w in read(root/"jobs"/cid/"windows.json")["clips"][cid] if w["id"]=="w012")
    frames=[w["before"][0],(w["start"]+w["end"])//2,w["after"][0],w["after"][-1]+8]
    rows=[dict(frames=frames,members=w["members"],focus=focus,label=label) for focus,label in
          [([11,7],"四名额冲突   D11 与 D7 的局部回接"),([3,6,13],"四名额冲突   D3、D6 与 D13 的进出与拒接")]]
    render(root,cid,rows,"four_person_18949_r137","w012 四人团复查")


def build(root):
    four_person(root)
    render(root,"16121_r001",[dict(frames=[164,168,169,195],members=[2,5],focus=[2,5],
                                   label="原参考窗   D2 与 D5 在重叠峰 f168 前后")],
           "anchor_women","女排重叠锚点")
    for cid,wid in [("16121_r159","w004"),("18949_r137","w025")]:
        galleries(root,cid,wid)
    for cid,frames,members,name,label in [
        ("18949_r001",[122,128,134,141],[6],"sideline","网柱裁判错挂处：保留原始框，解除场上名额"),
        ("18949_r072",[166,170,176,182],[5,8],"blockers","对侧拦网候选")]:
        render(root,cid,[dict(frames=frames,members=members,focus=members,label=label)],name+"_"+cid,label)
    clip=read(root/"clips/18949_r035/result.json");obs=frame_index(clip)
    prior=Path(os.environ["VOLLEY_DATA_ROOT"])/"Archived/eval/20261202_ball_interaction_rally_linkage/clips/18949_r035/result.json"
    reference=read(prior)
    events=[e for e in reference["events"] if e["kind"]=="attack"];rows=[]
    for e in events:
        f=e["frame"];mid=e["mot_id"];spiker=obs[f][mid]
        others=[p for p in obs[f].values() if p["side"]!=spiker["side"]]
        # 明确记录为扣球的时刻，取网对面距离扣球队员最近的两名观察者。
        # 此处只生成冻结结果的事后核查视图，名单和帧号不会进入推理。
        closest=sorted(others,key=lambda p:np.linalg.norm(np.array(p["xy"])-spiker["xy"]))[:2]
        mids=[p["mot_id"] for p in closest]
        label=f"归档扣球 f{f} D{mid}    对侧近网 D"+" / D".join(map(str,mids))+"   身份与腾空现场"
        rows.append(dict(frames=[f-9,f,f+5,f+13],members=mids+[mid],focus=mids,label=label,
                         selection="归档扣球仅用于事后定位；未记录触球不等同已确证未触球",source=str(prior)))
    render(root,"18949_r035",rows,"blockers_18949_r035","对侧拦网与地面外飘")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--experiment",required=True,type=Path)
    build(p.parse_args().experiment.resolve())
