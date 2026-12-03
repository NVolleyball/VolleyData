"""本实验共享外观缓存：原分辨率裁片、SportsMOT OSNet、三分区颜色/纹理。

不运行检测器或追踪器；不下载权重。OCR 探测与号码票据和纯段关联分开保存。
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]


def probe_ocr():
    modules = ['pytesseract', 'easyocr', 'paddleocr', 'rapidocr_onnxruntime']
    code = ('import importlib.util,json,sys; print(json.dumps({"python":sys.executable,"modules":'
            '{m:bool(importlib.util.find_spec(m)) for m in ' + repr(modules) + '}}))')
    environments = []
    for exe in [ROOT/'external-data/volley3d/envs/core/bin/python', ROOT/'external-data/volley3d/envs/wham/bin/python',
                os.environ.get('VOLLEY_BASE_PYTHON', sys.executable), shutil.which('python3')]:
        r = subprocess.run([str(exe), '-c', code], capture_output=True, text=True)
        environments.append(json.loads(r.stdout) if r.returncode == 0 else {'python': str(exe), 'error': r.stderr})
    binary = shutil.which('tesseract')
    languages = subprocess.run([binary, '--list-langs'], capture_output=True, text=True).stdout if binary else ''
    usable = bool(binary and 'eng' in languages.split())
    return {'environments': environments, 'binaries': {n: shutil.which(n) for n in ['tesseract','gocr','ocrad']},
            'languages': languages, 'usable': usable, 'engine': 'tesseract' if usable else None,
            'note': '未安装或下载OCR；Python包存在不等于已具备离线模型。' if not usable else '系统现有eng语言数据'}


def unit(x):
    x = np.asarray(x, dtype=np.float32)
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-12)


def local_features(rgb, cfg):
    vectors = []
    for a,b in cfg['regions']:
        part = rgb[int(len(rgb)*a):max(int(len(rgb)*a)+1,int(len(rgb)*b))]
        hsv = cv2.cvtColor(part, cv2.COLOR_RGB2HSV)
        hist = cv2.calcHist([hsv],[0,1,2],None,cfg['hist_bins'],[0,180,0,256,0,256]).ravel()
        hist = np.sqrt(hist / max(hist.sum(),1))
        gray = cv2.cvtColor(part, cv2.COLOR_RGB2GRAY).astype(np.float32)/255
        texture = cv2.resize(gray, tuple(cfg['texture_grid'])).ravel(); texture -= texture.mean()
        vectors.append(unit(np.r_[hist*cfg['hist_weight'],unit(texture)*cfg['texture_weight']]))
    return np.array(vectors)


def crop_box(frame, bbox, fractions=(0,0,1,1)):
    x,y,w,h = bbox; a,b,c,d = fractions
    x0,x1 = np.clip([x+a*w,x+c*w],0,frame.shape[1]).astype(int)
    y0,y1 = np.clip([y+b*h,y+d*h],0,frame.shape[0]).astype(int)
    return frame[y0:y1,x0:x1], [int(x0),int(y0),int(x1),int(y1)]


def extract(root):
    from rally_tracking import read, write
    plan = read(root/'plan.json')
    if plan['protocol']=='vnl_rally_tracking_v2_1':return extract_v21(root,plan)
    cfg = plan['features']; cache = root/'features';cache.mkdir(exist_ok=True)
    sys.path[:0] = [str(ROOT/'game_state/runtime/_upstream/Deep-EIoU'),str(ROOT/'game_state/runtime/_upstream/Deep-EIoU/reid')]
    import torch
    from torchreid.utils import FeatureExtractor
    torch.set_num_threads(cfg['threads'])
    extractor = FeatureExtractor(model_name='osnet_x1_0', model_path=plan['reid_checkpoint'],device=cfg['device'])
    for clip in plan['clips']:
        cid=clip['id'];target=cache/f'{cid}.npz'
        if target.exists():
            print('复用外观缓存',cid,flush=True);continue
        obs=read(root/'inputs'/f'{cid}.json')['observations']
        by_frame={}
        for i,o in enumerate(obs):by_frame.setdefault(o['frame'],[]).append((i,o))
        embeddings=np.zeros((len(obs),512),np.float32);local=[];diagnostics=[];crops=[];indices=[]
        local=np.zeros((len(obs),len(cfg['regions']),int(np.prod(cfg['hist_bins']))+int(np.prod(cfg['texture_grid']))),np.float32)
        cap=cv2.VideoCapture(str(root/'clips'/cid/'input.mp4'))
        def flush():
            if crops:
                embeddings[indices]=unit(extractor(crops).cpu().numpy());crops.clear();indices.clear()
        f=0
        while True:
            ok,frame=cap.read()
            if not ok:break
            for i,o in by_frame.get(f,[]):
                bbox=np.array(o['bbox'])*np.array([frame.shape[1]/960,frame.shape[0]/540]*2)
                crop,_=crop_box(frame,bbox)
                if not crop.size:raise ValueError(f'无效裁片 {cid} {f} {o["mot_id"]}')
                rgb=cv2.cvtColor(crop,cv2.COLOR_BGR2RGB);local[i]=local_features(rgb,cfg)
                crops.append(rgb);indices.append(i)
                if len(crops)>=cfg['batch_size']:flush()
                if not o['untrusted'] and f % cfg['ocr_stride_frames']==0:
                    jersey,box=crop_box(frame,bbox,cfg['jersey_crop'])
                    if not jersey.size:continue
                    h,w=jersey.shape[:2];sharp=float(cv2.Laplacian(cv2.cvtColor(jersey,cv2.COLOR_BGR2GRAY),cv2.CV_32F).var())
                    d={'frame':f,'mot_id':o['mot_id'],'width':w,'height':h,'laplacian_variance':sharp,'crop_box':box,
                       'readability_proxy':bool(w>=cfg['ocr_min_width'] and h>=cfg['ocr_min_height'] and sharp>=cfg['ocr_min_sharpness']),
                       'ocr':None,'confidence':None,'environment':plan['ocr']['engine'] or '无现成离线OCR'}
                    if plan['ocr']['usable'] and d['readability_proxy']:
                        # stdin/stdout 管道，不生成系统临时图片。
                        png=cv2.imencode('.png',cv2.resize(jersey,None,fx=cfg['ocr_scale'],fy=cfg['ocr_scale']))[1].tobytes()
                        out=subprocess.run([plan['ocr']['binaries']['tesseract'],'stdin','stdout','--psm',str(cfg['ocr_psm']),
                                            '-l','eng','-c','tessedit_char_whitelist=0123456789','tsv'],input=png,capture_output=True)
                        for line in out.stdout.decode(errors='replace').splitlines()[1:]:
                            fields=line.split('\t')
                            if len(fields)==12 and fields[-1].isdigit() and len(fields[-1])<=cfg['ocr_max_digits']:
                                confidence=float(fields[-2])/100
                                if confidence>=cfg['ocr_min_confidence'] and (d['confidence'] is None or confidence>d['confidence']):
                                    d.update(ocr=fields[-1],confidence=confidence)
                    diagnostics.append(d)
            f+=1
        cap.release();flush()
        assert np.allclose(np.linalg.norm(embeddings,axis=1),1,atol=1e-5)
        np.savez_compressed(target,keys=np.array([[o['frame'],o['mot_id']] for o in obs]),global_reid=embeddings,regions=local)
        write(cache/f'{cid}-jersey.json',diagnostics)
        print(json.dumps({'clip':cid,'observations':len(obs),'dimensions':list(embeddings.shape),'regions':list(local.shape),'jersey_samples':len(diagnostics)}),flush=True)


# CLI 放在文件末尾，确保新版辅助函数已定义。
def _main():
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--experiment',type=Path,required=True)
    extract(p.parse_args().experiment.resolve())


def torso_crop_diagnostic(keypoints,bbox,image_shape,cfg):
    """原图像素坐标中的四点躯干代理；不把缺关键点或明显侧身当作正背面。"""
    if keypoints is None:return {'crop_box':None,'geometry_accepted':False,'filter_reasons':['keypoints_unavailable']}
    kp=np.asarray(keypoints,float)[[5,6,11,12]];reasons=[]
    if not np.isfinite(kp).all() or np.min(kp[:,2])<cfg['keypoint_min_confidence']:
        return {'crop_box':None,'geometry_accepted':False,'filter_reasons':['keypoint_confidence_low']}
    shoulder=kp[:2,:2].mean(axis=0);hip=kp[2:,:2].mean(axis=0);vector=hip-shoulder;height=float(np.linalg.norm(vector))
    width=float(abs(kp[0,0]-kp[1,0]));ratio=width/max(height,1e-8);verticality=float(vector[1]/max(height,1e-8))
    x,y,w,h=bbox;relative=height/max(h,1e-8);margin=cfg['bbox_margin_fraction']
    if ratio<cfg['shoulder_ratio_min']:reasons.append('side_view_rejected')
    if ratio>cfg['shoulder_ratio_max'] or not cfg['height_bbox_min']<=relative<=cfg['height_bbox_max'] or verticality<cfg['verticality_min']:
        reasons.append('bent_or_truncated_torso_rejected')
    if np.any(kp[:,0]<x-margin*w) or np.any(kp[:,0]>x+(1+margin)*w) or np.any(kp[:,1]<y-margin*h) or np.any(kp[:,1]>y+(1+margin)*h):
        reasons.append('keypoints_outside_mot_rejected')
    fractions=cfg['crop_vertical_fractions'];top=shoulder+fractions[0]*vector;bottom=shoulder+fractions[1]*vector
    center=(top+bottom)/2;half=cfg['crop_width_fraction']*min(width,abs(kp[2,0]-kp[3,0]))/2
    x0=max(0,x,center[0]-half);x1=min(image_shape[1],x+w,center[0]+half)
    y0=max(0,y,min(top[1],bottom[1]));y1=min(image_shape[0],y+h,max(top[1],bottom[1]))
    box=[int(np.ceil(x0)),int(np.ceil(y0)),int(np.floor(x1)),int(np.floor(y1))]
    if box[2]-box[0]<cfg['min_crop_pixels'] or box[3]-box[1]<cfg['min_crop_pixels']:
        reasons.append('torso_crop_too_small');box=None
    return {'crop_box':box,'geometry_accepted':not reasons,'filter_reasons':reasons,'shoulder_width_px':width,
            'torso_height_px':height,'shoulder_width_torso_height_ratio':ratio,'torso_height_bbox_ratio':relative,
            'verticality':verticality,'torso_center_px':center.tolist(),'keypoints':kp.tolist()}


def keypoint_lookup(plan,clip):
    import joblib
    from rally_tracking import read
    source=Path(plan['paths']['wham']);cid=clip['id'];front=read(source/cid/'frontend.json')
    tracking=joblib.load(source/cid/cid/'tracking_results.pth')
    meta=next(c for c in read(Path(plan['paths']['grounding'])/'plan.json')['clips'] if c['id']==cid)
    return {(int(f)+meta['start_frame'],s['mot_id']):kp for s in front['segments']
            for f,kp in zip(tracking[s['segment_id']]['frame_id'],tracking[s['segment_id']]['keypoints'])}


def extract_v21(root,plan):
    """复用逐观测全局/区域特征，仅重做关键点球衣诊断，不加载OSNet。"""
    from rally_tracking import read,write
    previous=Path(plan['previous_experiment']);cfg=plan['features'];cache=root/'features';cache.mkdir(exist_ok=True)
    oldplan=read(previous/'plan.json')
    for key in ['regions','hist_bins','texture_grid','hist_weight','texture_weight']:
        if cfg[key]!=oldplan['features'][key]:raise ValueError('区域特征配置变化，不能冒充缓存复用')
    manifest={'global_and_regional_features':'只读复用首轮逐观测缓存，无模型前向','source':str(previous),'clips':[]}
    for clip in plan['clips']:
        cid=clip['id'];observations=read(root/'inputs'/f'{cid}.json')['observations']
        source=previous/'features'/f'{cid}.npz';features=np.load(source)
        assert np.array_equal(features['keys'],[[o['frame'],o['mot_id']] for o in observations])
        oldobs=read(previous/'inputs'/f'{cid}.json')['observations']
        assert all(a['bbox']==b['bbox'] for a,b in zip(observations,oldobs))
        destination=cache/f'{cid}.npz'
        if not destination.exists():shutil.copyfile(source,destination)
        oldbody=previous/'inputs'/f'{cid}-body.npz'
        if oldbody.exists() and not (root/'inputs'/oldbody.name).exists():shutil.copyfile(oldbody,root/'inputs'/oldbody.name)
        kp_cache=np.load(root/'inputs'/f'{cid}-keypoints.npz')
        kp={tuple(k):v for k,v in zip(kp_cache['keys'],kp_cache['keypoints'])};by_frame={}
        for o in observations:by_frame.setdefault(o['frame'],[]).append(o)
        cap=cv2.VideoCapture(str(root/'clips'/cid/'input.mp4'));f=0;diagnostics=[]
        while True:
            ok,frame=cap.read()
            if not ok:break
            if f%cfg['ocr_stride_frames']==0:
                for o in by_frame.get(f,[]):
                    # 也保留被遮挡过滤的记录，确保过滤前后分母清楚。
                    bbox=np.array(o['bbox'])*np.array([frame.shape[1]/960,frame.shape[0]/540]*2)
                    before,beforebox=crop_box(frame,bbox,cfg['jersey_crop'])
                    if not before.size:continue
                    bh,bw=before.shape[:2];before_sharp=float(cv2.Laplacian(cv2.cvtColor(before,cv2.COLOR_BGR2GRAY),cv2.CV_32F).var())
                    geo=torso_crop_diagnostic(kp.get((f,o['mot_id'])),bbox,frame.shape,cfg['torso'])
                    crop=before
                    if geo['crop_box']:
                        x0,y0,x1,y1=geo['crop_box'];crop=frame[y0:y1,x0:x1]
                    h,w=crop.shape[:2];sharp=float(cv2.Laplacian(cv2.cvtColor(crop,cv2.COLOR_BGR2GRAY),cv2.CV_32F).var())
                    reasons=list(geo['filter_reasons'])
                    if o['untrusted']:reasons.append('same_side_or_extreme_overlap_rejected')
                    size_ok=w>=cfg['ocr_min_width'] and h>=cfg['ocr_min_height'] and sharp>=cfg['ocr_min_sharpness']
                    if not size_ok:reasons.append('size_or_sharpness_rejected')
                    d={'frame':f,'mot_id':o['mot_id'],**geo,'width':w,'height':h,'laplacian_variance':sharp,
                       'before_crop_box':beforebox,'before_width':bw,'before_height':bh,'before_sharpness':before_sharp,
                       'before_readability_proxy':bool(bw>=cfg['ocr_min_width'] and bh>=cfg['ocr_min_height'] and before_sharp>=cfg['ocr_min_sharpness']),
                       'untrusted':o['untrusted'],'filter_reasons':reasons,'readability_proxy':not reasons,
                       'ocr':None,'confidence':None,'environment':plan['ocr']['engine'] or '无现成离线OCR'}
                    if plan['ocr']['usable'] and d['readability_proxy']:
                        png=cv2.imencode('.png',cv2.resize(crop,None,fx=cfg['ocr_scale'],fy=cfg['ocr_scale']))[1].tobytes()
                        out=subprocess.run([plan['ocr']['binaries']['tesseract'],'stdin','stdout','--psm',str(cfg['ocr_psm']),'-l','eng',
                                            '-c','tessedit_char_whitelist=0123456789','tsv'],input=png,capture_output=True)
                        for line in out.stdout.decode(errors='replace').splitlines()[1:]:
                            fields=line.split('\t')
                            if len(fields)==12 and fields[-1].isdigit() and len(fields[-1])<=cfg['ocr_max_digits']:
                                score=float(fields[-2])/100
                                if score>=cfg['ocr_min_confidence'] and (d['confidence'] is None or score>d['confidence']):d.update(ocr=fields[-1],confidence=score)
                    diagnostics.append(d)
            f+=1
        cap.release();write(cache/f'{cid}-jersey.json',diagnostics)
        counts=__import__('collections').Counter(reason for d in diagnostics for reason in d['filter_reasons'])
        item={'clip':cid,'reused_observations':len(observations),'jersey_candidates':len(diagnostics),
              'before_proxy_pass':sum(d['before_readability_proxy'] for d in diagnostics),
              'after_proxy_pass':sum(d['readability_proxy'] for d in diagnostics),'filter_reasons':dict(counts)}
        manifest['clips'].append(item);print(json.dumps(item,ensure_ascii=False),flush=True)
    write(cache/'manifest.json',manifest)


if __name__=='__main__':_main()
