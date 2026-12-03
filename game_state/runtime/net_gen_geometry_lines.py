"""用转播场地的内外色差和真实白色场线约束静态特征迁移。"""
import cv2
import numpy as np

from court_jump import project

COURT = np.float64([[0,0],[18,0],[18,9],[0,9]])


def color_evidence(h, masks):
    orange, blue, _ = masks
    measures=[]
    for y,mask in ((.5,orange),(8.5,orange),(-.5,blue),(9.5,blue)):
        pts=project(h, [[x,y] for x in np.linspace(.2,17.8,46)]).round().astype(int)
        pts=pts[(pts[:,0]>=0)&(pts[:,0]<960)&(pts[:,1]>=0)&(pts[:,1]<540)]
        if len(pts)>=8:
            measures.append(mask[pts[:,1],pts[:,0]].mean())
    return float(np.mean(measures)) if measures else 0.


def court_masks(image):
    hue,sat,val=cv2.split(cv2.cvtColor(image,cv2.COLOR_BGR2HSV))
    return ((hue>=4)&(hue<=29)&(sat>42)&(val>105),
            (hue>=90)&(hue<=122)&(sat>75)&(val>50),
            ((sat<64)&(val>154)).astype(np.float32))


def fit_painted_line(h, a, b, white):
    ends=project(h,[a,b])
    vec=ends[1]-ends[0]
    normal=np.array([-vec[1],vec[0]]) / max(np.linalg.norm(vec),1.e-6)
    uv=ends[0]+np.linspace(.025,.975,105)[:,None]*vec
    profiles=[]
    for offset in range(-9,10):
        p=np.rint(uv+normal*offset).astype(int)
        valid=(p[:,0]>=0)&(p[:,0]<960)&(p[:,1]>=0)&(p[:,1]<540)
        if valid.sum()<22:
            return None
        profiles.append(float(white[p[valid,1],p[valid,0]].mean()))
    best=int(np.argmax(profiles))
    if profiles[best] < .35 or profiles[best]-np.median(profiles)<.16:
        return None
    peak=np.array(profiles)
    near=np.abs(np.arange(19)-best)<=2
    offset=np.average(np.arange(-9,10)[near],weights=peak[near]+1.e-5)
    line=np.cross(np.r_[ends[0]+normal*offset,1],np.r_[ends[1]+normal*offset,1])
    return line/np.linalg.norm(line[:2])


def refine_paint(h, masks):
    white=masks[2]
    borders=[fit_painted_line(h,(0,y),(18,y),white) for y in (0,9)]
    if any(v is None for v in borders):
        return h
    vertical=[(x,fit_painted_line(h,(x,0),(x,9),white)) for x in (0,6,12,18)]
    vertical=[(x,line) for x,line in vertical if line is not None]
    if len(vertical)<2:
        return h
    world=[]
    image=[]
    for x,line in vertical:
        for y,border in zip((0,9),borders):
            p=np.cross(line,border)
            if abs(p[2])<1.e-6:
                return h
            world.append([x,y])
            image.append(p[:2]/p[2])
    candidate,_=cv2.findHomography(np.array(world),np.array(image))
    if candidate is None or np.max(np.linalg.norm(project(candidate,COURT)-project(h,COURT),axis=1))>19:
        return h
    return candidate
