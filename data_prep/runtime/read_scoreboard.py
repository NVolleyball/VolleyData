#!/usr/bin/env python3
"""本批 VNL 固定版式比分读取：视觉聚类校准字形，不读取官方数据或时间。"""
import argparse
from collections import Counter
import json
from pathlib import Path
import cv2
import numpy as np

BOXES = {'left_sets': (278, 329), 'left_points': (350, 417),
         'right_points': (506, 573), 'right_sets': (590, 642)}


def white(im):
    lo, hi = im.min(axis=2), im.max(axis=2)
    return ((lo > 160) & (hi.astype(int)-lo < 75)).astype('uint8')


def normalize(mask, size=(24, 36)):
    y, x = np.where(mask)
    if not len(x):
        return None
    return cv2.resize(mask[y.min():y.max()+1, x.min():x.max()+1], size, interpolation=cv2.INTER_AREA)


def glyphs(im):
    hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
    for x0, x1 in [(350,417),(506,573)]:
        patch=hsv[:42,x0:x1]
        red=((patch[:,:,0]<12)|(patch[:,:,0]>172))&(patch[:,:,1]>110)&(patch[:,:,2]>100)
        if red.mean()<0.5:return None
    out={}
    for name,(x0,x1) in BOXES.items():
        mask=white(im[:42,x0:x1]);n,labels,stats,_=cv2.connectedComponentsWithStats(mask)
        good=[(stats[i][0],normalize((labels==i).astype('uint8'))) for i in range(1,n)
              if 15<=stats[i][3]<=38 and stats[i][4]>=40 and 3<=stats[i][2]<=35]
        if not 1<=len(good)<=2:return None
        out[name]=[g for x,g in sorted(good,key=lambda v:v[0])]
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--directory',type=Path,required=True)
    p.add_argument('--mode',choices=['calibrate','read'],required=True)
    args=p.parse_args();base=args.directory
    rows=[];vectors=[];records=[]
    for mid in ['16121','18949']:
        for row in json.loads((base/mid/'index.json').read_text()):
            im=cv2.imread(str(base/mid/row['frame']));g=glyphs(im)
            if g is None:continue
            item=dict(row,match=mid,digits={})
            for box,chars in g.items():
                item['digits'][box]=[]
                for ordinal,ch in enumerate(chars):
                    item['digits'][box].append(len(vectors));vectors.append(ch.flatten())
                    records.append({'match':mid,'frame':row['frame'],'box':box,'ordinal':ordinal})
            rows.append(item)
    arr=np.array(vectors,dtype=np.float32)
    if args.mode=='calibrate':
        cv2.setRNGSeed(42)
        _,labels,centers=cv2.kmeans(arr,20,None,(cv2.TERM_CRITERIA_EPS+cv2.TERM_CRITERIA_MAX_ITER,100,.01),3,cv2.KMEANS_PP_CENTERS)
        np.savez_compressed(base/'glyphs.npz',vectors=arr,labels=labels,centers=centers)
        (base/'glyph_records.json').write_text(json.dumps(records))
        sheet=np.full((20*66,900,3),255,dtype='uint8')
        for k in range(20):
            ids=np.where(labels[:,0]==k)[0];cv2.putText(sheet,f'{k}: n={len(ids)}',(5,k*66+40),cv2.FONT_HERSHEY_SIMPLEX,.6,(0,0,0),1)
            for j,i in enumerate(ids[::max(1,len(ids)//12)][:12]):
                glyph=(255-arr[i].reshape(36,24)*255).astype('uint8');glyph=cv2.resize(glyph,(36,54))
                sheet[k*66:k*66+54,170+j*55:206+j*55]=glyph[:,:,None]
        cv2.imwrite(str(base/'glyph_clusters.jpg'),sheet)
        print('有效比分牌',len(rows),'字形',len(arr));return
    calibrated=np.load(base/'glyphs.npz');centers=calibrated['centers']
    mapping=json.loads((base/'digit_labels.json').read_text())
    templates=[]
    for mid,num,side,name in [('16121',180,'left','JPN'),('16121',180,'right','USA'),('18949',180,'left','CAN'),('18949',180,'right','JPN'),('18949',600,'left','JPN'),('18949',600,'right','CAN')]:
        im=cv2.imread(str(base/mid/f'{num:06d}.jpg'));x0,x1=(115,215) if side=='left' else (705,810)
        templates.append((name,normalize(white(im[:40,x0:x1]),(100,36))))
    output=[]
    for row in rows:
        read={};errors=[]
        for box,ids in row.pop('digits').items():
            chars=[]
            for i in ids:
                dist=((centers-arr[i])**2).mean(axis=1);k=int(dist.argmin());value=mapping[str(k)]
                if value is None:errors.append('unknown_digit')
                chars.append(str(value));errors.append(float(dist[k]))
            read[box]=int(''.join(chars)) if all(c.isdigit() for c in chars) else None
        im=cv2.imread(str(base/row['match']/row['frame']))
        for side,(x0,x1) in [('left',(115,215)),('right',(705,810))]:
            mask=normalize(white(im[:40,x0:x1]),(100,36))
            if mask is None:
                read[side+'_team']=None;read[side+'_team_distance']=1.;continue
            ds=[float(np.mean((mask.astype(float)-a)**2)) for name,a in templates]
            k=int(np.argmin(ds));read[side+'_team']=templates[k][0];read[side+'_team_distance']=ds[k]
        row.update(read);row['max_digit_distance']=max([x for x in errors if isinstance(x,float)],default=1)
        row['valid']=all(read[k] is not None for k in BOXES) and row['max_digit_distance']<.18 and all(read[s+'_team_distance']<.25 for s in ['left','right']) and read['left_team']!=read['right_team']
        if row['valid']:row['valid']=read['left_sets']<=3 and read['right_sets']<=3 and read['left_points']<=35 and read['right_points']<=35
        output.append(row)
    (base/'observations.json').write_text(json.dumps(output,ensure_ascii=False,indent=2))
    print(Counter((r['match'],r['valid']) for r in output))


if __name__=='__main__':main()
