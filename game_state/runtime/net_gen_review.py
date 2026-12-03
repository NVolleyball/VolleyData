"""从冻结的逐片结果生成三方案交互审阅与全冲突窗、起跳诊断拼图。"""
import argparse
import shutil
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from net_ab_review import (BG, HERE, MUTED, Frames, Masks, color, compact, crop_view,
                           fields, read, roi, save, select_focus, text, write)

PROTOCOL = "vnl_net_occlusion_gen_v1"
METHODS = ("L1", "B", "AB")
WIDTH, CELL = 1104, 276


def effective(decision):
    """全窗或逐人获证回接，忽略产生相同配对的路线差别。"""
    return decision.get("mapping" if decision.get("accepted") else "partial_mapping", {}) or {}


def frame_owners(variant):
    owners = defaultdict(dict)
    for player in variant["players"] + variant.get("unassigned", []):
        for state in player["states"]:
            if state["bbox"] is not None:
                owners[state["frame"]][state["mot_id"]] = player["id"]
    return owners


def frame_index(clip):
    observations = defaultdict(dict)
    for row in clip["observations"]:
        observations[row["frame"]][row["mot_id"]] = row
    return observations


def windows_by_risk(clip, windows):
    decisions = {m:clip["variants"][m]["window_decisions"] for m in ("B", "AB")}
    details = []
    for window in windows:
        wid = window["id"]
        b, ab = (decisions[m][wid] for m in ("B", "AB"))
        details.append(dict(window=window, different=effective(b) != effective(ab),
                            refused=not b["accepted"] or not ab["accepted"],
                            reordered=any(str(dst) != src for d in (b, ab) for src,dst in effective(d).items()),
                            members=len(window["members"])))
    return sorted(details, key=lambda x:(-x["different"], -x["reordered"], -x["refused"], -x["members"],
                                          x["window"]["start"], x["window"]["id"]))


def mapping_text(decision):
    pairs = " ".join(f"{src}→{dst}" for src,dst in effective(decision).items())
    return ("全接" if decision["accepted"] else ("逐人" if pairs else "拒绝")) + (" " + pairs if pairs else "")


def windows_sheet(clip, video, observations, owners, windows, path):
    height = 254
    sheet = Image.new("RGB", (WIDTH, 56+height*len(windows)), BG)
    draw = ImageDraw.Draw(sheet)
    text(draw,(8,0),clip["id"]+"  网前局部身份",20)
    text(draw,(8,29),"原片按出入窗顺序排列。框标 D 为原跟踪号；图下每个 D 的三个名额依次为 L1 / B / AB。",15,MUTED)
    panels = []
    for i,rec in enumerate(windows):
        w = rec["window"]
        y = 56+i*height
        b, ab = (clip["variants"][m]["window_decisions"][w["id"]] for m in ("B","AB"))
        title = f"{w['id']}  {w['side']}  f{w['start']}–{w['end']}   B {mapping_text(b)}   AB {mapping_text(ab)}"
        title += "   配对分歧" if rec["different"] else ""
        text(draw,(7,y),title,16)
        frames = [w["before"][0] if w["before"] else max(clip["main_shot"][0],w["start"]-2),
                  (w["start"]+w["end"])//2,
                  w["after"][0] if w["after"] else min(clip["main_shot"][1],w["end"]+1),
                  min(clip["main_shot"][1],w["end"]+max(4,round(clip["fps"]*.35)))]
        mids = sorted(set(w["members"]+w["incoming"]+w["outgoing"]))
        rows_at = [[observations[f][m] for m in mids if m in observations[f]] for f in frames]
        common_roi = roi([r for rows in rows_at for r in rows], CELL/151, margin=12)
        for j,(f,rows) in enumerate(zip(frames,rows_at)):
            x=j*CELL
            # 使用同一窗内四帧共同裁片，保留真实的左右移动与高低变化。
            tile=crop_view(video,f,common_roi,(CELL,151))
            local=ImageDraw.Draw(tile);l,t,r,bottom=common_roi
            for row in rows:
                mot=row["mot_id"];xx,yy,ww,hh=row["bbox"]
                box=((xx-l)*CELL/(r-l),(yy-t)*151/(bottom-t),(xx+ww-l)*CELL/(r-l),(yy+hh-t)*151/(bottom-t))
                hue=color(mot);local.rectangle(box,outline=hue,width=2)
                text(local,(max(0,box[0]),max(0,box[1]-19)),f"D{mot}",13,hue)
            sheet.paste(tile,(x,y+27))
            stage=("入窗", "冲突", "首个出口", "出窗后")[j]
            text(draw,(x+4,y+179),f"f{f}  {stage}",14,MUTED)
            ids = {m:[owners[k][f].get(m,"—") for k in METHODS] for m in mids if m in observations[f]}
            labels = [f"D{m} {','.join(a)}" for m,a in ids.items()]
            for k in range(0,min(6,len(labels)),2):
                text(draw,(x+3,y+199+(k//2)*16),"   ".join(labels[k:k+2]),12)
            panels.append(dict(window=w["id"],frame=f,roi=common_roi,owners=ids))
    return save(sheet,path,dict(kind="conflict",clip=clip["id"],windows=[r["window"]["id"] for r in windows],
                                disagreement=[r["window"]["id"] for r in windows if r["different"]],panels=panels))


def finite_xy(state):
    xy=state.get("xy")
    return xy if xy is not None and all(x is not None and np.isfinite(x) for x in xy) else None


def image_to_ground(clip, f, states, inverses):
    s=states[f]
    if s["bbox"] is None or f not in inverses:
        return None
    x,y,w,h=s["bbox"]
    q=inverses[f] @ np.array([x+w*.5,y+h,1])
    if abs(q[2]) < 1e-8:
        return None
    return (q[:2]/q[2]).tolist()


def jump_candidates(clip, inverses):
    """同时采样检测事件和无事件网前抬升；信号用于抽样，并非起跳真值。"""
    variant=clip["variants"]["AB"]
    rows=[]
    shot_a,shot_b=clip["main_shot"]
    gap=max(4,round(clip["fps"]*.25))
    for player in variant["players"]:
        states=player["states"]
        for e in player.get("events",[]):
            a,b=e["takeoff"],e["landing"]
            mid=(a+b)//2
            q=image_to_ground(clip,mid,states,inverses)
            rows.append(dict(slot=player["id"],a=a,b=b,mid=mid,status=e["status"],kind="event",
                             near_net=q is not None and abs(q[0]-9)<3,
                             amplitude=max(e.get("amplitude_body",[0])),score=e.get("score",0)))
        for f in range(shot_a+gap,shot_b-gap+1,2):
            a,b=f-gap,f+gap
            ss=[states[k] for k in (a,f,b)]
            if any(s["bbox"] is None for s in ss) or len({s["mot_id"] for s in ss})!=1:
                continue
            if any(e["takeoff"]-gap<=f<=e["landing"]+gap for e in player.get("events",[])):
                continue
            q=image_to_ground(clip,f,states,inverses)
            if q is None or abs(q[0]-9)>3:
                continue
            bottoms=[s["bbox"][1]+s["bbox"][3] for s in ss]
            height=np.median([s["bbox"][3] for s in ss])
            amp=(min(bottoms[0],bottoms[2])-bottoms[1])/max(1,height)
            if amp>.08:
                rows.append(dict(slot=player["id"],a=a,b=b,mid=f,status="无对应候选",kind="motion_probe",
                                 near_net=True,amplitude=float(amp),score=float(amp)))
    rank=lambda r:(r["near_net"],r["amplitude"],r["score"])
    selected=[]
    for opts in ([r for r in rows if r["status"]=="corrected"],
                 [r for r in rows if r["kind"]=="motion_probe"],
                 [r for r in rows if r["kind"]=="event" and r["status"]!="corrected"]):
        if opts:
            selected.append(max(opts,key=rank))
    return selected


def chart(clip, target, inverses, size):
    canvas=Image.new("RGB",size,BG);d=ImageDraw.Draw(canvas)
    w,h=size;xoff=23;by_method={}
    a=target["a"];b=target["b"];slot=target["slot"]
    ab=next(p for p in clip["variants"]["AB"]["players"] if p["id"]==slot)
    for method in METHODS:
        v=clip["variants"][method]
        # 同一 AB 名额在三套结果中可能发生分流；同时画出实际拥有该段原 MOT 的链。
        mids={s["mot_id"] for s in ab["states"][a:b+1] if s["mot_id"] is not None}
        lines=[]
        for p in v["players"]+v.get("unassigned",[]):
            if any(s["mot_id"] in mids for s in p["states"][a:b+1]):
                lines.append([finite_xy(s) if s["mot_id"] in mids else None for s in p["states"][a:b+1]])
        by_method[method]=lines
    by_method["框底"]=[[image_to_ground(clip,f,ab["states"],inverses) for f in range(a,b+1)]]
    all_xy=[pt for paths in by_method.values() for line in paths for pt in line if pt is not None]
    xs=[-1,19];ys=[-1,10]
    for x,y in all_xy:
        xs.append(x);ys.append(y)
    scale=min((w-2*xoff)/(max(xs)-min(xs)),(h-34)/(max(ys)-min(ys)))
    def point(q):
        return xoff+(q[0]-min(xs))*scale, h-8-(q[1]-min(ys))*scale
    for x in (0,6,9,12,18):d.line([point((x,0)),point((x,9))],fill=MUTED)
    for y in (0,9):d.line([point((0,y)),point((18,y))],fill=MUTED)
    hues={"框底":(145,149,154),"L1":(225,141,72),"B":(184,134,245),"AB":(76,218,191)}
    for j,(m,hue) in enumerate(hues.items()):
        text(d,(2+j*(w//4),0),m,13,hue)
        for line in by_method[m]:
            prev=None
            for pt in line:
                if pt is None:prev=None;continue
                q=point(pt)
                if prev:d.line([prev,q],fill=hue,width=1 if m=="AB" else 2)
                d.ellipse((q[0]-1,q[1]-1,q[0]+1,q[1]+1),fill=hue)
                prev=q
    return canvas


def jump_sheet(clip, video, path):
    inverses={int(f):np.linalg.inv(np.array(h)) for f,h in clip["homographies"].items() if h is not None}
    picks=jump_candidates(clip,inverses)
    sheet=Image.new("RGB",(WIDTH,76+max(1,len(picks))*202),BG);d=ImageDraw.Draw(sheet)
    text(d,(8,1),clip["id"]+"  起落与俯视轨迹",20)
    text(d,(8,31),"每行对照起点、中点、终点及这段时间的地面轨迹。框底为原检测框底投影；位置缺失处断线。",14,MUTED)
    if not picks:
        text(d,(8,93),"当前片段未检出候选或满足采样条件的网前抬升。",17)
    for i,row in enumerate(picks):
        y=76+i*202;slot=row["slot"];player=next(p for p in clip["variants"]["AB"]["players"] if p["id"]==slot)
        fids=[row[k] for k in ("a","mid","b")]
        rows=[s for f in fids if (s:=player["states"][f])["bbox"] is not None]
        box=roi(rows,CELL/149,margin=15,lower=95)
        status={"corrected":"已修正","无对应候选":"网前抬升探针，待核查漏检"}.get(row["status"],row["status"])
        text(d,(5,y),f"{slot}   f{fids[0]}–{fids[2]}    {status}",15)
        for j,f in enumerate(fids):
            tile=crop_view(video,f,box,(CELL,149))
            state=player["states"][f]
            if state["bbox"] is not None:
                select_focus([state],box[0],box[1],CELL/(box[2]-box[0]),149/(box[3]-box[1]),
                             ImageDraw.Draw(tile),{state["mot_id"]:slot})
            sheet.paste(tile,(j*CELL,y+26));text(d,(j*CELL+4,y+177),f"f{f}",14,MUTED)
        sheet.paste(chart(clip,row,inverses,(CELL,149)),(3*CELL,y+26))
    return save(sheet,path,dict(kind="jump",clip=clip["id"],candidates=picks))


def continuity_sheet(clip, video, path):
    variant=clip["variants"]["AB"]
    longest_gap=None
    for p in variant["players"]:
        visible=[s["frame"] for s in p["states"] if s["bbox"] is not None]
        for a,b in zip(visible,visible[1:]):
            if b-a>1 and (longest_gap is None or b-a>longest_gap[0]):
                longest_gap=(b-a,p,a,b)
    longest_u=None
    for p in variant["unassigned"]:
        observed=[s["frame"] for s in p["states"] if s["bbox"] is not None]
        if observed and (longest_u is None or len(observed)>len(longest_u[0])):
            longest_u=(observed,p)
    rows=[]
    if longest_gap:
        span,p,a,b=longest_gap
        rows.append(("有框名额最大内部缺口",p,[a,(a+b)//2,b,min(b+6,clip["main_shot"][1])],
                     f"中间 {span-1} 帧名额无框", "gap"))
    if longest_u:
        frames,p=longest_u
        rows.append(("观测帧最多的未归属链",p,[frames[0],frames[(len(frames)-1)//3],
                                     frames[2*(len(frames)-1)//3],frames[-1]],
                     f"{len(frames)} 个观测帧","unassigned"))
    sheet=Image.new("RGB",(WIDTH,62+max(1,len(rows))*214),BG);draw=ImageDraw.Draw(sheet)
    text(draw,(8,0),clip["id"]+"  名额缺口与未归属链",20)
    text(draw,(8,31),"同一行使用同一原片裁剪。无框时保留同区画面，图下列出同一原 MOT 在各方案中的归属。",14,MUTED)
    panels=[];owners={m:frame_owners(v) for m,v in clip["variants"].items()}
    if not rows:text(draw,(8,83),"所有名额内无跨帧缺口，且未产生 U 链。",16)
    for i,(label,p,frames,detail,kind) in enumerate(rows):
        y=62+i*214
        text(draw,(7,y),f"AB  {label}   {p['id']}  ·  {detail}",16)
        states=[p["states"][f] for f in frames]
        crop=roi([s for s in states if s["bbox"] is not None], CELL/148,margin=32,lower=180)
        for j,(f,state) in enumerate(zip(frames,states)):
            tile=crop_view(video,f,crop,(CELL,148));mot=state["mot_id"]
            if state["bbox"] is not None:
                select_focus([state],crop[0],crop[1],CELL/(crop[2]-crop[0]),148/(crop[3]-crop[1]),
                             ImageDraw.Draw(tile),{mot:p["id"]})
            sheet.paste(tile,(j*CELL,y+26))
            labels=" / ".join(owners[m][f].get(mot,"—") for m in METHODS) if mot is not None else "无框"
            text(draw,(j*CELL+4,y+178),f"f{f}   {labels}",14)
        panels.append(dict(kind=kind,slot=p["id"],frames=frames,roi=crop,detail=detail))
    return save(sheet,path,dict(kind="continuity",clip=clip["id"],panels=panels))


def court_strip(clip, priority):
    height=173;sheet=Image.new("RGB",(WIDTH,height),BG);d=ImageDraw.Draw(sheet)
    if priority:
        w=priority[0]["window"]
        a=max(clip["main_shot"][0],w["start"]-round(clip["fps"]*.4))
        b=min(clip["main_shot"][1],w["end"]+round(clip["fps"]*.4))
        tracked=set(w["members"]+w["incoming"]+w["outgoing"])
    else:
        a,b=clip["main_shot"];tracked=set()
    for i,method in enumerate(METHODS):
        v=clip["variants"][method]
        cw=WIDTH//3;left=i*cw
        def pos(q):
            return left+43+q[0]*14.6,145-q[1]*12.0
        for x in (0,6,9,12,18):d.line([pos((x,0)),pos((x,9))],fill=MUTED,width=1)
        for y in (0,9):d.line([pos((0,y)),pos((18,y))],fill=MUTED,width=1)
        for p in v["players"]+v["unassigned"]:
            states=p["states"][a:b+1]
            is_focus=not tracked or any(s["mot_id"] in tracked for s in states)
            hue=color(int(p["id"][1:])+(6 if p["side"]=="R" else 0)) if is_focus else (53,76,80)
            prev=None;last=None
            for state in states:
                q=finite_xy(state)
                if q is None:
                    prev=None;continue
                xx,yy=pos(q)
                if not left<=xx<left+cw or not 19<=yy<height:
                    prev=None;continue
                if prev:d.line([prev,(xx,yy)],fill=hue,width=2 if is_focus else 1)
                prev=(xx,yy);last=prev
            if last and is_focus:
                d.ellipse((last[0]-2,last[1]-2,last[0]+2,last[1]+2),fill=hue)
                text(d,(last[0]+3,last[1]-11),p["id"],12,hue)
        text(d,(left+6,0),f"{method}   f{a}–{b}  俯视轨迹",15)
    return sheet,[a,b]


def overview(clip,audit,records,jumps,continuity,priority):
    bands=[];wid=[];jump_rows=[]
    if priority:
        win=next(r for r in records if r["kind"]=="conflict")
        n=min(2,len(win["windows"]));wid=win["windows"][:n]
        with Image.open(audit/win["file"]) as im:
            bands.append(im.crop((0,0,WIDTH,56+254*n)))
    else:
        banner=Image.new("RGB",(WIDTH,55),BG)
        text(ImageDraw.Draw(banner),(7,4),clip["id"]+"  本片没有自动冲突窗",18)
        bands.append(banner)
    court,span=court_strip(clip,priority);bands.append(court)
    with Image.open(audit/jumps["file"]) as im:
        if jumps["candidates"]:
            count=min(2,len(jumps["candidates"]))
            bands.append(im.crop((0,0,WIDTH,76+count*202)))
            jump_rows=jumps["candidates"][:count]
        else:
            bands.append(im.copy())
    cases=continuity["panels"]
    if cases:
        note=Image.new("RGB",(WIDTH,34),BG)
        label="    ".join(p["slot"]+" · "+p["detail"] for p in cases)
        text(ImageDraw.Draw(note),(7,2),"连续性核查    "+label+"    （完整前后帧见名额缺口拼图）",15,MUTED)
        bands.append(note)
    sheet=Image.new("RGB",(WIDTH,sum(im.height for im in bands)),BG)
    y=0
    for im in bands:
        sheet.paste(im,(0,y));y+=im.height
    return save(sheet,audit/(clip["id"]+"_overview.jpg"),dict(kind="overview",clip=clip["id"],windows=wid,
                                                              trajectory_range=span,candidates=jump_rows))


def write_clip(root,cid,windows):
    review=root/"review";audit=review/"visual_audit";audit.mkdir(parents=True,exist_ok=True)
    clip=read(root/"clips"/cid/"result.json")
    clip["variants"]={m:clip["variants"][m] for m in METHODS}
    masks=Masks(root,cid)
    videos=Frames(root,cid)
    owners={m:frame_owners(v) for m,v in clip["variants"].items()}
    obs=frame_index(clip);priority=windows_by_risk(clip,windows)
    records=[]
    try:
        for i in range(0,len(priority),4):
            path=audit/f"{cid}_windows_{i//4+1:02}.jpg"
            records.append(windows_sheet(clip,videos,obs,owners,priority[i:i+4],path))
            videos.cache.clear()
        jumps=jump_sheet(clip,videos,audit/f"{cid}_jumps.jpg");records.append(jumps)
        continuity=continuity_sheet(clip,videos,audit/f"{cid}_continuity.jpg");records.append(continuity)
    finally:
        videos.cap.release()
    records.append(overview(clip,audit,records,jumps,continuity,priority))
    focus=[]
    classes=[("配对分歧",lambda r:r["different"]),("换号配对",lambda r:r["reordered"]),("拒接",lambda r:r["refused"]),
             ("冲突",lambda r:True)]
    for label,predicate in classes:
        rec=next((r for r in priority if predicate(r)),None)
        if rec and not any(i.get("window")==rec["window"]["id"] for i in focus):
            w=rec["window"]
            focus.append(dict(label=f"{label} {w['id']}",window=w["id"],frame=(w["start"]+w["end"])//2,method="AB"))
    for j in jumps["candidates"]:
        if j["kind"]=="motion_probe" or j["status"]=="corrected":
            label="抬升" if j["kind"]=="motion_probe" else "起跳"
            focus.append(dict(label=f"{label} {j['slot']}",frame=j["mid"],method="AB"))
    for panel in continuity["panels"]:
        tag="断链" if panel["kind"]=="gap" else "未归属"
        focus.append(dict(label=f"{tag} {panel['slot']}",frame=panel["frames"][1],slot=panel["slot"],method="AB"))
    roster_rejected=[dict(frame=o["frame"],mot_id=o["mot_id"],reason=o["roster_rejection"]) for o in clip["observations"] if o.get("roster_rejection")]
    if roster_rejected:
        r=roster_rejected[0]
        focus.append(dict(label=f"场边误框 D{r['mot_id']}",frame=r["frame"],method="AB"))
    check_frames=sorted({i["frame"] for i in focus}|set(clip["main_shot"]))
    data=compact(clip,windows,masks.atlases(review),check_frames)
    data["roster_rejections"]={}
    for r in roster_rejected:
        data["roster_rejections"].setdefault(r["frame"],[]).append(r)
    for variant in data["variants"].values():
        for player in variant["unassigned"]:
            for rejected in roster_rejected:
                s=player["states"][rejected["frame"]]
                if s and s["mot_id"]==rejected["mot_id"]:
                    s["roster_rejection"]=rejected["reason"]
        variant["decisions"]={k:fields(d,("accepted","route","reason","mapping","partial_mapping","locked_by_a"))
                              for k,d in variant["decisions"].items()}
    write(review/"data"/(cid+".json"),data)
    disagreement=[r["window"]["id"] for r in priority if r["different"]]
    unknown=[len(clip["variants"][m]["unassigned"]) for m in ("B","AB")]
    changed_frames=set()
    changed_player_frames=0
    for f, rows in obs.items():
        for mid in rows:
            left,right=(owners[m][f].get(mid) for m in ("B","AB"))
            # 两方案可能因局部拒接点不同而重排 U 序号，只有进入不同锚定名额才计入。
            if left and right and left!=right and not (left.startswith("U") and right.startswith("U")):
                changed_player_frames+=1
                changed_frames.add(f)
    summary=dict(**fields(clip,("id","title","frames","fps","main_shot")),windows=len(windows),focus=focus,
                 accepted=[sum(d["accepted"] for d in clip["variants"][m]["window_decisions"].values()) for m in ("B","AB")],
                 disagreements=len(disagreement),disagreement_ids=disagreement,unknown=unknown,
                 anchored_owner_changed_player_frames=changed_player_frames,
                 anchored_owner_changed_frames=len(changed_frames),
                 status="有配对分歧" if disagreement else ("有未归属链" if any(unknown) else "待视觉核查"))
    write(audit/(cid+".json"),dict(summary=summary,images=records))
    print(cid,len(windows),"窗；分歧",disagreement,flush=True)


def publish(root):
    review=root/"review";audit=review/"visual_audit"
    ids=[c["id"] for c in read(root/"plan.json")["clips"]]
    results=[read(audit/(cid+".json")) for cid in ids]
    for record in results:
        summary=record["summary"]
        candidate_file=audit/(summary["id"]+"_occluded_jumps.json")
        summary["occluded_jumps"]=read(candidate_file)["candidates"] if candidate_file.is_file() else []
    images=[r for c in results for r in c["images"]]
    links=[]
    for path in sorted(audit.glob("*.jpg")):
        record=next((r for r in images if r["file"]==path.name),None)
        if record:
            label={"jump":"起跳","continuity":"名额缺口","overview":"重点核查"}.get(record["kind"])
            title=record["clip"]+" "+(label or "/".join(record["windows"]))
        else:
            if "_windows_" in path.stem:
                continue
            title={"four_person_18949_r137":"男排 r137 · w012 四人团复查","official_after":"裁判误框解除后","official_before":"裁判误框解除前",
                   "sideline_18949_r001":"男排 r001 · 裁判误框","blockers_18949_r072":"男排 r072 · 遮挡腾空",
                   "anchor_women":"女排 f168 回归","blockers_18949_r035":"男排 r035 对侧拦网",
                   "gallery_16121_r159_w004":"女排 r159 · w004 高分辨率端点",
                   "gallery_18949_r137_w025":"男排 r137 · w025 高分辨率端点",
                   "geometry_16121":"女排标定与选人","geometry_18949":"男排标定与选人",
                   "boundaries_16121":"女排主镜头切点","boundaries_18949":"男排主镜头切点"}.get(path.stem,path.stem)
        links.append(dict(file=path.name,title=title))
    write(audit/"manifest.json",dict(protocol=PROTOCOL,quality_approved=False,images=images))
    write(review/"index.json",dict(clips=[c["summary"] for c in results],audit=links))
    for src,dest in [(HERE/"net_gen_review.html","index.html"),(HERE/"net_ab_review.js","viewer.js"),
                     (HERE/"net_gen_review.js","triage.js"),(HERE.parents[1]/"review_tools/client.js","client.js")]:
        shutil.copyfile(src,review/dest)
    if not (review/"approval.json").exists():
        write(review/"approval.json",dict(status="pending",quality_approved=False,items={}))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--experiment",required=True,type=Path)
    p.add_argument("--clip",action="append");p.add_argument("--index-only",action="store_true")
    args=p.parse_args();root=args.experiment.resolve()
    if not args.index_only:
        ids=args.clip or [c["id"] for c in read(root/"plan.json")["clips"]]
        for cid in ids:
            per_job=root/"jobs"/cid/"windows.json"
            windows=read(per_job if per_job.is_file() else root/"windows.json")["clips"]
            write_clip(root,cid,windows[cid])
    if not args.clip or args.index_only:
        publish(root)
