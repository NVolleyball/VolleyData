"""将冻结结果派生为分片审阅数据、像素图集、六张事后审阅拼图。"""
import argparse
import json
import shutil
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
METHODS = ("L1", "A", "B", "AB")
MEN, WOMEN = "18949_r143", "16121_r001"
AUDITS = [
    ("men_front.jpg", "男排 · 网前 80 号与局部名额"),
    ("men_masks.jpg", "男排 · 球网掩码与失败帧"),
    ("men_tail.jpg", "男排 · 末段右队 14 / 6 号"),
    ("women_overlap.jpg", "女排 · D2 / D5 重叠与恢复"),
    ("parts.jpg", "部位 ReID · 入窗与出窗区分度"),
    ("court.jpg", "2D 球场 · 四方案轨迹与断点"),
]
# 帧号与核查对象仅在 report 消费。所有选择在此显式列出，独立于每个方案的表现。
CHECKS = {MEN: [140, 150, 169, 180, 193, 205, 275, 282, 296, 310], WOMEN: [145, 164, 168, 171, 195]}
PALETTE = [(0, 0, 0), (231, 139, 66), (255, 199, 40), (109, 207, 63), (145, 99, 242),
           (32, 215, 177), (255, 124, 112), (224, 97, 185), (39, 188, 249), (246, 139, 38),
           (168, 239, 96), (224, 113, 236), (231, 221, 80), (88, 212, 193), (184, 159, 255)]
BG, TEXT, MUTED = (19, 30, 36), (234, 241, 242), (174, 193, 198)
SLOT = {"L": (255, 193, 105), "R": (106, 215, 239), "U": (218, 164, 240)}
FONT_PATH = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"


def read(path):
    return json.loads(path.read_text())


def write(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False))


def color(mid):
    return PALETTE[(int(mid) - 1) % (len(PALETTE) - 1) + 1]


def fields(obj, keys):
    return {k: obj[k] for k in keys if k in obj}


def compact(c, windows, mask_frames, checks=None):
    result = fields(c, ("id", "title", "main_shot", "fps", "frames"))
    result.update(windows=windows, mask_frames=mask_frames, checks=CHECKS[c["id"]] if checks is None else checks, variants={})
    for method, v in c["variants"].items():
        variant = {"summary": v["summary"], "decisions": v.get("window_decisions", {})}
        for group in ("players", "unassigned"):
            variant[group] = []
            for player in v.get(group, []):
                p = fields(player, ("id", "aliases", "side"))
                p["events"] = [fields(e, ("takeoff", "landing", "status", "rejection_reasons")) for e in player["events"]]
                p["states"] = [None if not s["bbox"] and s["xy"][0] is None and s["status"] in ("missing","outside_main_shot")
                               else fields(s, ("xy", "bbox", "mot_id", "status")) for s in player["states"]]
                variant[group].append(p)
        result["variants"][method] = variant
    return result


class Masks:
    """按源 D 保留多窗像素。不同窗口对同一像素给不同 D 时用白色明确标出。"""
    def __init__(self, root, cid, sam_dir=None):
        self.by_frame = defaultdict(list)
        self.root = root
        self.cid = cid
        self.sam_dir = sam_dir or root/"sam"
        records = read(self.sam_dir / cid / "results.json")
        for w in records["windows"] if isinstance(records, dict) else records:
            for rec in w.get("frames", []):
                if rec.get("mask"):
                    self.by_frame[rec["frame"]].append((w, rec))

    def get(self, f):
        output = np.zeros((540, 960), dtype=np.uint8)
        notes = []
        for w, rec in self.by_frame[f]:
            raw = cv2.imread(str(self.sam_dir / Path(rec["mask"]).relative_to("sam")), cv2.IMREAD_UNCHANGED)
            if raw is None or raw.shape != output.shape:
                raise ValueError(f"{rec['mask']} 掩码尺寸不符")
            notes.append(w["id"] + " " + "/".join("D"+str(i) for i in w["sources"]))
            flags = rec.get("flags", {})
            notes.extend(f"D{m} {','.join(fs)}" for m, fs in flags.items() if fs)
            for i, mid in enumerate(w["sources"], 1):
                take = raw == i
                clash = take & (output != 0) & (output != int(mid))
                output[take] = int(mid)
                output[clash] = 255
        return output, notes

    def atlases(self, review):
        dest = review / "masks" / self.cid
        dest.mkdir(exist_ok=True, parents=True)
        index = {}
        frames = sorted(self.by_frame)
        for k in range(0, len(frames), 8):
            group = frames[k:k+8]
            masks = [self.get(f) for f in group]
            ys, xs = np.where(np.any([m > 0 for m, _ in masks], axis=0))
            left, top = (int(xs.min()), int(ys.min())) if xs.size else (0, 0)
            width, height = (int(xs.max())+1-left, int(ys.max())+1-top) if xs.size else (1, 1)
            atlas = Image.new("RGBA", (width*4, height*2))
            destpath = dest / f"a{group[0]}.png"
            for j, (f, (m, notes)) in enumerate(zip(group, masks)):
                patch = m[top:top+height, left:left+width]
                x, y = j%4*width, j//4*height
                atlas.paste(rgba_mask(patch), (x, y))
                index[str(f)] = dict(atlas=str(destpath.relative_to(review)), x=x, y=y, w=width, h=height,
                                     left=left, top=top, note=" · ".join(notes))
            atlas.save(destpath, compress_level=6)
        return index


def rgba_mask(m):
    rgba = np.zeros((*m.shape, 4), dtype=np.uint8)
    for mid in np.unique(m):
        if not mid:
            continue
        take = m == mid
        rgba[take, :3] = (255, 255, 255) if mid == 255 else color(mid)
        rgba[take, 3] = 138
        eroded = cv2.erode(take.astype(np.uint8), np.ones((3, 3), np.uint8))
        rgba[take & (eroded == 0), 3] = 238
    return Image.fromarray(rgba, "RGBA")


class Frames:
    def __init__(self, root, cid):
        self.cap = cv2.VideoCapture(str(root / "clips" / cid / "input.mp4"))
        self.cache = {}

    def image(self, f):
        if f not in self.cache:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, f)
            ok, im = self.cap.read()
            if not ok:
                raise ValueError(f"原片 f{f} 解码错误")
            self.cache[f] = Image.fromarray(cv2.cvtColor(im,cv2.COLOR_BGR2RGB))
        return self.cache[f]


FONTS = {}
def text(draw, xy, content, size=17, fill=TEXT):
    if size not in FONTS:
        FONTS[size] = ImageFont.truetype(FONT_PATH, size)
    draw.text(xy, content, font=FONTS[size], fill=fill)


def observations(c, f, mids):
    return [o for o in c["observations"] if o["frame"] == f and o["mot_id"] in mids]


def roi(rows, aspect, margin=12, lower=105):
    if not rows:
        return (0, 0, 960, 540)
    boxes = np.array([o["bbox"] for o in rows])
    lo = boxes[:, :2].min(axis=0) - margin
    hi = (boxes[:, :2] + boxes[:, 2:]).max(axis=0) + margin
    cx, cy = (lo + hi) / 2
    w = min(960, max(lower, hi[0]-lo[0], (hi[1]-lo[1])*aspect))
    h = min(540, w/aspect)
    x = int(np.clip(cx-w/2, 0, 960-w)); y = int(np.clip(cy-h/2, 0, 540-h))
    return (x, y, min(960, x+int(np.ceil(w))), min(540, y+int(np.ceil(h))))


def crop_view(video, f, box, size, mask=None):
    original = video.image(f)
    src = tuple(int(round(u*(original.width/960 if i%2==0 else original.height/540))) for i,u in enumerate(box))
    tile = original.crop(src).resize(size, Image.Resampling.LANCZOS)
    if mask is not None:
        layer = rgba_mask(mask).crop(box).resize(size, Image.Resampling.NEAREST)
        tile.paste(layer, (0, 0), layer)
    return tile


def owner(v, f, mid):
    for p in v["players"]+v.get("unassigned", []):
        if p["states"][f]["mot_id"] == mid:
            return p["id"]
    return "?"


def select_focus(rows, left, top, sx, sy, draw, owners):
    """原 D 标签就近贴边并错开，身份名额显示在图下方。"""
    used = []
    for o in sorted(rows, key=lambda a:a["bbox"][1]):
        mid = o["mot_id"]; x, y, w, h = o["bbox"]
        x, y = (x-left)*sx, (y-top)*sy
        col = color(mid)
        draw.rectangle((x,y,x+w*sx,y+h*sy),outline=col,width=2)
        caption=f"D{mid} / {owners[mid]}"
        width=9*len(caption)+3
        xx=int(np.clip(x,1,max(1,draw.im.size[0]-width)))
        yy=int(np.clip(y-20,1,max(1,draw.im.size[1]-20)))
        # 碰撞的标签优先沿着框顶向左右移动，避免盖住同人的胸部。
        options=[(xx,yy),(max(1,xx-width),yy),(min(draw.im.size[0]-width,xx+width),yy),
                 (xx,max(1,yy-20)),(xx,min(draw.im.size[1]-20,yy+20))]
        xx,yy=next(((a,b) for a,b in options if not any(a<ox+ow and a+width>ox and abs(b-oy)<19 for ox,oy,ow in used)),(xx,yy))
        used.append((xx,yy,width))
        draw.line((xx,yy+9,x,y),fill=col,width=1)
        draw.rectangle((xx,yy,xx+width,yy+18),fill=BG)
        text(draw,(xx+2,yy-3),caption,13,col)



def comparison(c, video, masks, frames, mids, file, title, mask_methods=()):
    tw, th, header, footer = 362, 174, 69, 33
    sheet = Image.new("RGB",(tw*4,header+len(frames)*(th+footer)),BG)
    header_draw = ImageDraw.Draw(sheet);text(header_draw,(8,0),title,21)
    for j,m in enumerate(METHODS):
        text(header_draw,(tw*j+8,37),m + (" · 掩码叠加" if m in mask_methods else ""),17)
    manifest = []
    for row,f in enumerate(frames):
        obs = observations(c,f,mids)
        box = roi(obs,tw/th)
        m = masks.get(f)[0] if mask_methods else None
        y = header+row*(th+footer)
        for col,method in enumerate(METHODS):
            v=c["variants"][method]
            view = crop_view(video,f,box,(tw,th),m if method in mask_methods else None)
            select_focus(obs,box[0],box[1],tw/(box[2]-box[0]),th/(box[3]-box[1]),ImageDraw.Draw(view),{mid:owner(v,f,mid) for mid in mids})
            sheet.paste(view,(col*tw,y)); labels = [f"D{mid}→{owner(v,f,mid)}" for mid in mids]
            text(header_draw,(col*tw+4,y+th+1),f"f{f}   "+"  ".join(labels),15)
            manifest.append(dict(frame=f,method=method,roi=box,owners=labels))
    return save(sheet,file,dict(panels=manifest, focus=mids))


def save(image, file, record):
    image.save(file,quality=92,optimize=True)
    return dict(file=file.name,dimensions=list(image.size),**record)


def tail_sheet(c, video, file):
    # 女男同一页上的 D 仅在各自片段内有意义。
    frames = [182,187,275,282,296,310]
    tw, th, header, footer = 362, 167, 67, 49
    sheet=Image.new("RGB",(tw*4,header+len(frames)*(th+footer)),BG)
    draw=ImageDraw.Draw(sheet);text(draw,(8,0),"男排 · 左侧 D8/D9/D13 末段接续与右队 D5/D6｜f182→187 原误连一并对照",20)
    panels=[]
    for j,m in enumerate(METHODS):
        text(draw,(tw*j+5,35),m,18)
    for i,f in enumerate(frames):
        y=header+i*(th+footer)
        for j,m in enumerate(METHODS):
            rois=[]
            for offset,width,mids in [(0,179,[8,9,13]),(181,181,[5,6])]:
                rows=observations(c,f,mids)
                crop_rows=rows
                if not rows:
                    # 同侧短时全缺帧时显示相邻真实观测附近的原片，保留缺失标签。
                    for gap in range(1,16):
                        crop_rows=observations(c,max(0,f-gap),mids)+observations(c,min(c["frames"]-1,f+gap),mids)
                        if crop_rows:break
                box=roi(crop_rows,width/th)
                tile=crop_view(video,f,box,(width,th))
                select_focus(rows,box[0],box[1],width/(box[2]-box[0]),th/(box[3]-box[1]),ImageDraw.Draw(tile),{mid:owner(c['variants'][m],f,mid) for mid in mids})
                sheet.paste(tile,(j*tw+offset,y));rois.append(box)
            identities={mid:owner(c['variants'][m],f,mid) for mid in [8,9,13,5,6]}
            left="  ".join(f"D{mid}→{identities[mid]}" for mid in [8,9,13])
            right="  ".join(f"D{mid}→{identities[mid]}" for mid in [5,6])
            text(draw,(j*tw+4,y+th),f"f{f}  左   "+left,14)
            text(draw,(j*tw+4,y+th+21),"          右   "+right,14)
            panels.append(dict(frame=f,method=m,rois=rois,owners=identities))
    return save(sheet,file,dict(panels=panels))


def mask_sheet(c, video, masks, file):
    # 完整报告保留每帧；抽样同时覆盖入窗、遮挡中段、出窗及诊断异常峰值。
    relevant=[(f,w,r) for f,pairs in masks.by_frame.items() for w,r in pairs
              if 140<=f<=205 and set(w["sources"]) & {8,9,11}]
    if not relevant:
        raise ValueError("男排核查区没有局部掩码，无法交付像素质量对照。")
    def score(rec):
        obj=rec[2]; values=list(obj.get("metrics",{}).values())
        return (sum(len(flags) for flags in obj.get("flags",{}).values()),
                max((v.get("contested",0) for v in values), default=0))
    worst=max(relevant,key=score)
    anchors=[min(relevant,key=lambda z:abs(z[0]-f)) for f in [145,150,168,176,185]]
    records=sorted({(w["id"],f):(f,w,r) for f,w,r in anchors+[worst]}.values(),key=lambda z:z[0])
    tw, th, header, footer=336,182,72,48
    sheet=Image.new("RGB",(tw*4,header+len(records)*(th+footer)),BG)
    draw=ImageDraw.Draw(sheet)
    text(draw,(8,0),"男排 · 网前 SAM 2.1 传播｜右两栏同坐标放大。可见错吸与碎片，画面不足以归因于球网白带。",20)
    for j,heading in enumerate(["原片 · 当帧检测","源身份掩码","局部原像素","局部掩码"]):
        text(draw,(j*tw+6,37),heading,17)
    info=[]
    for i,(f,w,r) in enumerate(records):
        mids=w["sources"];rows=observations(c,f,mids);y=header+i*(th+footer)
        raw=cv2.imread(str(masks.sam_dir / Path(r["mask"]).relative_to("sam")),cv2.IMREAD_UNCHANGED)
        m=np.zeros_like(raw)
        for slot,mid in enumerate(mids,1):
            m[raw==slot]=mid
        area=roi(rows,tw/th,margin=14)
        # 局部取目标与网带交错的上半身；两栏严格相同原图坐标。
        upper=[dict(bbox=[x,y,w_,h*.65]) for x,y,w_,h in [o["bbox"] for o in rows]]
        detail=roi(upper,tw/th,margin=1,lower=40)
        for j,(box,mk) in enumerate([(area,None),(area,m),(detail,None),(detail,m)]):
            tile=crop_view(video,f,box,(tw,th),mk);sheet.paste(tile,(j*tw,y))
        text(draw,(7,y+th),f"f{f} · {w['id']}  ",17)
        x=145
        for mid in mids:
            d=r.get("metrics",{}).get(str(mid),{})
            flag=",".join(r["flags"].get(str(mid),[])) or "未触阈"
            text(draw,(x,y+th),f"D{mid}  面积比 {d.get('area_ratio',0):.2f}  争抢 {d.get('contested',0):.2f}  {flag}",15,color(mid));x+=int((tw*4-145)/len(mids))
        info.append(dict(frame=f,window=w["id"],roi=area,detail=detail,sources=mids,quality=r.get("metrics",{})))
    return save(sheet,file,dict(panels=info))


def part_sheet(root, windows, clips, videos, file):
    decisions=read(root/"parts/decisions.json")["clips"]
    cases=[(WOMEN,[2,5],168),(MEN,[8,11],150),(MEN,[8,9],176),(MEN,[5,6],180)]
    from net_ab_parts import endpoint
    cfg=read(root/"parts/config.json")
    banks={}
    for cid in clips:
        with np.load(root/"parts"/f"{cid}-parts.npz") as data:
            banks[cid]=dict(zip(map(tuple,data["keys"]),zip(data["embeddings"],data["visibility"])))
    width, header, section = 1420, 84, 252
    sheet=Image.new("RGB",(width,header+section*len(cases)),BG)
    draw=ImageDraw.Draw(sheet);text(draw,(8,0),"B · 纯净端点的部位外观区分度｜距离矩阵行=入窗、列=出窗，数值越小越接近",21)
    text(draw,(8,32),"左侧为清晰缓冲区的目标裁片；右侧列出实际匹配使用的部位距离、物理距离与次优差。",15,MUTED)
    text(draw,(8,54),"各部位 Δ=交换两人对应的距离−沿用同 D 的距离；正值偏同 D，负值偏交换。× 为该部位四端可见度不足。",15,MUTED)
    panels=[]
    for i,(cid,targets,at) in enumerate(cases):
        w=min((w for w in windows[cid] if set(w["members"])==set(targets)),key=lambda w:abs((w["start"]+w["end"])/2-at))
        d=decisions[cid][w["id"]];y=header+i*section
        text(draw,(9,y),f"{cid}  {w['id']}  f{w['start']}–{w['end']}",17)
        for stage,frames,mids in [("入",w["before"],w["incoming"]),("出",w["after"],w["outgoing"])]:
            if not frames:continue
            edge="before" if stage=="入" else "after"
            for j,mid in enumerate(mids):
                samples=d.get("gallery_frames",{}).get(edge,{}).get(str(mid),frames)
                if not samples:
                    continue
                f=samples[len(samples)//2]
                x=(0 if stage=="入" else 330)+j*145+7
                jpg=root/"parts/crops"/cid/f"{f}_{mid}.jpg"
                if jpg.is_file():
                    im=Image.open(jpg).convert("RGB")
                else:
                    rows=observations(clips[cid],f,[mid])
                    if not rows:continue
                    box=roi(rows,.62,margin=1,lower=1)
                    im=crop_view(videos[cid],f,box,(92,148))
                im.thumbnail((140,145));sheet.paste(im,(x,y+32))
                text(draw,(x,y+178),f"{stage} D{mid} · f{f}",15,color(mid))
        vals=d.get("appearance");dist=d.get("distance_m")
        text(draw,(676,y+28),"部位余弦距离",16)
        text(draw,(902,y+28),"端点球场距离 / 米",16)
        for x,matrix in [(676,vals),(902,dist)]:
            if matrix is None:
                text(draw,(x,y+62),"有效部位 / 锚点不足",15,MUTED);continue
            text(draw,(x,y+54),"         "+"        ".join("D"+str(k) for k in w["outgoing"]),15)
            for ii,(mid,row) in enumerate(zip(w["incoming"],matrix)):
                fmt=lambda a:"缺失" if a is None else f"{a:.3f}"
                text(draw,(x,y+80+26*ii),"D"+str(mid)+"     "+"     ".join(fmt(a) for a in row),16)
        margin=d.get("margin");text(draw,(1129,y+49),"次优差 "+("—" if margin is None else f"{margin:.3f}"),17)
        text(draw,(1129,y+77),"接受" if d["accepted"] else "拒绝",18, (113,220,172) if d["accepted"] else (255,177,122))
        text(draw,(676,y+170),str(d.get("reason",""))+"   "+str(d.get("mapping",{})),16)
        gallery=d.get("gallery_frames",{})
        pre=[endpoint(gallery.get("before",{}).get(str(m),w["before"]),m,banks[cid],cfg) for m in targets]
        post=[endpoint(gallery.get("after",{}).get(str(m),w["after"]),m,banks[cid],cfg) for m in targets]
        part_deltas=[]
        if all(e is not None for e in pre+post):
            min_vis=np.min([e[1] for e in pre+post],axis=0)
            for k, vis in enumerate(min_vis):
                sim_same=np.mean([pre[i][0][k]@post[i][0][k] for i in range(2)])
                sim_swap=np.mean([pre[i][0][k]@post[1-i][0][k] for i in range(2)])
                delta=float(sim_same-sim_swap) if vis>=cfg["min_part_visibility"] else None
                part_deltas.append(delta)
                value="×" if delta is None else f"{delta:+.3f}"
                hue=MUTED if delta is None else ((110,220,170) if delta>=0 else (255,171,126))
                text(draw,(8+k*166,y+213),f"部位 {k+1}   {value}",15,hue)
        panels.append(dict(clip=cid,window=w["id"],report_frame=at,decision=d,per_part_swap_minus_same=part_deltas))
    return save(sheet,file,dict(panels=panels))


def court_sheet(clips,file):
    # 同一球场量纲；以入窗槽位为主，并补充接走目标 MOT 的 U 链。
    cases=[(MEN,140,205,[8,9,11]),(MEN,275,310,[5,6,8]),(WOMEN,145,195,[2,5])]
    tw,th,header=362,240,73
    sheet=Image.new("RGB",(4*tw,header+len(cases)*th),BG);draw=ImageDraw.Draw(sheet)
    text(draw,(7,0),"2D 球场轨迹｜实线表示连续有位置的帧，实点为每段末端；每列使用同一球场尺度",20)
    for j,m in enumerate(METHODS):text(draw,(j*tw+5,37),m,18)
    panels=[]
    for row,(cid,a,b,mids) in enumerate(cases):
        c=clips[cid];slot_ids={owner(c["variants"]["L1"],a,mid) for mid in mids}; y=header+row*th
        for j,m in enumerate(METHODS):
            v=c["variants"][m];x=j*tw
            def pos(xy):
                return (x+16+(xy[0]+1.5)*15.8,y+192-(xy[1]+1)*15.8)
            text(draw,(x+6,y),f"{cid}  f{a}–{b}",16)
            for xx in [0,6,9,12,18]:draw.line((pos([xx,0]),pos([xx,9])),fill=(109,140,143))
            for yy in [0,9]:draw.line((pos([0,yy]),pos([18,yy])),fill=(109,140,143))
            legend=[]
            for i,p in enumerate(v["players"]+v.get("unassigned",[])):
                if p["id"] not in slot_ids and not (p["id"].startswith("U") and any(s["mot_id"] in mids for s in p["states"][a:b+1])):continue
                hue=color(i+1);prev=None;count=0
                for s in p["states"][a:b+1]+[{"xy":[None,None]}]:
                    if s["xy"][0] is None:
                        if prev:draw.ellipse((prev[0]-2,prev[1]-2,prev[0]+2,prev[1]+2),fill=hue)
                        prev=None;continue
                    curr=pos(s["xy"]);count+=1
                    if prev:draw.line([prev,curr],fill=hue,width=2)
                    prev=curr
                legend.append((p["id"],count,hue))
            for k,(name,count,hue) in enumerate(legend[:10]):
                text(draw,(x+5+(k%5)*70,y+191+19*(k//5)),f"{name}:{count}",13,hue)
            panels.append(dict(clip=cid,frames=[a,b],method=m,positions={n:k for n,k,_ in legend}))
    return save(sheet,file,dict(panels=panels))


def report(root):
    review=root/"review";audit=review/"visual_audit";audit.mkdir(parents=True,exist_ok=True)
    windows=read(root/"windows.json")["clips"]
    videos={};clips={};masks={};index={"clips":[],"audit":[dict(file=f,title=t) for f,t in AUDITS]}
    for cid in windows:
        c=read(root/"clips"/cid/"result.json")
        clips[cid]=c;videos[cid]=Frames(root,cid);masks[cid]=Masks(root,cid)
        write(review/"data"/(cid+".json"),compact(c,windows[cid],masks[cid].atlases(review)))
        index["clips"].append(fields(c,("id","title")))
    files=[audit/f for f,_ in AUDITS]
    images=[comparison(clips[MEN],videos[MEN],masks[MEN],CHECKS[MEN][:6],[8,9,11],files[0],
                       "男排 · 80 号拦网前后｜同一帧与裁剪，D 是原跟踪号，图下注明该方案分配的名额"),
            mask_sheet(clips[MEN],videos[MEN],masks[MEN],files[1]),
            tail_sheet(clips[MEN],videos[MEN],files[2]),
            comparison(clips[WOMEN],videos[WOMEN],masks[WOMEN],CHECKS[WOMEN],[2,5],files[3],
                       "女排 · D2（24 号）与 D5｜f168 附近检查掩码、出窗名额及后续是否持续断链",("A","AB")),
            part_sheet(root,windows,clips,videos,files[4]),court_sheet(clips,files[5])]
    write(audit/"manifest.json",dict(protocol="vnl_net_occlusion_ab_v1",quality_approved=False,images=images))
    write(review/"index.json",index)
    for source,dest in [(HERE/"net_ab_review.html","index.html"),(HERE/"net_ab_review.js","viewer.js"),
                        (HERE.parents[1]/"review_tools/client.js","client.js")]:
        shutil.copyfile(source,review/dest)
    if not (review/"approval.json").exists():
        write(review/"approval.json",dict(status="pending",quality_approved=False,items={}))
    for video in videos.values():video.cap.release()


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--experiment",type=Path,required=True)
    report(p.parse_args().experiment.resolve())
