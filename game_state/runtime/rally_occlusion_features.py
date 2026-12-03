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
    plan = read(root/'plan.json'); cfg = plan['features']; cache = root/'features';cache.mkdir(exist_ok=True)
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


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--experiment',type=Path,required=True)
    extract(p.parse_args().experiment.resolve())
