"""SAM 2.1 局部视频过桥。推理只读冻结 MOT、ViTPose、原片与自动冲突窗。"""
import argparse
import itertools
import json
import os
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np


SHAPE = (540, 960)
CONFIG = {
    'model': 'SAM 2.1 Hiera base+',
    'config': 'configs/sam2.1/sam2.1_hiera_b+.yaml',
    'checkpoint': 'sam2.1_hiera_base_plus.pt',
    'source': 'https://dl.fbaipublicfiles.com/segment_anything_2/092824/sam2.1_hiera_base_plus.pt',
    'crop_margin_heights': 1.15,
    'keypoint_confidence': 0.45,
    'seed_modes': ['box', 'positive', 'signed'],
    'max_positive_points': 4,
    'max_negative_points': 3,
    'seed_mask_box_min': 0.12,
    'min_area_ratio': 0.15,
    'max_area_ratio': 3.2,
    'max_contested_fraction': 0.55,
    'component_fraction_min': 0.65,
    'partial_policy': '仅接受逐目标双向像素一致、进出口行列均唯一的边，其余保留歧义',
    'reverse_pixel_iou_floor': 0.50,
    'reverse_pixel_iou_median': 0.70,
    'min_exit_score': 0.53,
    'min_assignment_margin': 0.11,
    'exit_weights_with_pose': [0.35, 0.25, 0.40],
    'exit_weights_without_pose': [0.6, 0.4],
}


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix('.partial')
    part.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False))
    part.replace(path)


def rect(box, shape=SHAPE):
    x, y, w, h = box
    xx = np.clip([np.floor(x), np.ceil(x+w)], 0, shape[1]).astype(int)
    yy = np.clip([np.floor(y), np.ceil(y+h)], 0, shape[0]).astype(int)
    return int(xx[0]), int(yy[0]), int(xx[1]), int(yy[1])


def crop_region(rows):
    boxes = np.asarray([o['bbox'] for o in rows])
    pad = max(24, np.median(boxes[:, 3]) * CONFIG['crop_margin_heights'])
    x, y = boxes[:, :2].min(axis=0) - pad
    x2, y2 = (boxes[:, :2]+boxes[:, 2:]).max(axis=0) + pad
    return rect((x, y, x2-x, y2-y))


def exclusive_masks(logits, reference_areas):
    """先记录原始互抢，再唯一分配正 logit；零前景和小碎片不会被填回。"""
    claims = logits > 0
    overlap = claims.sum(axis=0) > 1
    winners = np.where(claims.any(axis=0), logits.argmax(axis=0)+1, 0).astype(np.uint8)
    metrics = []
    for i, original in enumerate(claims):
        mask = (winners == i+1).astype(np.uint8)
        area = int(mask.sum())
        disputed = float((original & overlap).sum() / max(1, original.sum()))
        count, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        largest = float(stats[1:, cv2.CC_STAT_AREA].max()/area) if count > 1 else 0.
        ratio = float(area / max(1, reference_areas[i])) if reference_areas is not None else 1.
        flags = []
        if area == 0 or ratio < CONFIG['min_area_ratio']:
            flags.append('collapse')
        if ratio > CONFIG['max_area_ratio']:
            flags.append('area_expansion')
        if disputed >= CONFIG['max_contested_fraction']:
            flags.append('mutual_claim')
        if area and largest < CONFIG['component_fraction_min']:
            flags.append('fragmented')
        metrics.append({'pixels':area,'area_ratio':round(ratio,3),'contested':round(disputed,3),
                        'largest_component':round(largest,3),'flags':flags})
    return winners, metrics


def points_in_box(kp, box):
    if kp is None:
        return np.empty((0, 2), dtype=np.float32)
    x, y, w, h = box
    pts = np.asarray(kp)
    good = ((pts[:,2] >= CONFIG['keypoint_confidence']) & (pts[:,0] >= x) &
            (pts[:,0] < x+w) & (pts[:,1] >= y) & (pts[:,1] < y+h))
    return pts[good,:2]


def prompt(kp_by_id, by_id, obj, roi):
    """可靠、落入自身框的头肩/躯干点作正提示；邻人独占的可靠点作负提示。"""
    x,y,x2,y2 = rect(by_id[obj]['bbox'])
    rx,ry,rx2,ry2 = roi
    ids = [0,5,6,11,12,13,14]
    def selected(mot):
        pose = kp_by_id.get(mot)
        return points_in_box(pose[ids] if pose is not None else None, by_id[mot]['bbox'])
    positive = selected(obj)
    negative = []
    for other in by_id:
        if other == obj:
            continue
        for px, py in selected(other):
            if (rx <= px < rx2 and ry <= py < ry2 and not (x <= px < x2 and y <= py < y2)
                    and x-(x2-x) <= px <= x2+(x2-x) and y-(y2-y)/2 <= py <= y2+(y2-y)/2):
                negative.append([px,py])
    # 相邻关节可能投影到同一像素。每位目标只留少量分散的提示；
    # 避免邻人密集负点淹没主体，或者将同一个关节当多票。
    def diverse(points, maximum):
        selected = []
        for point in points:
            if all(np.linalg.norm(np.asarray(point)-p) >= 5 for p in selected):
                selected.append(np.asarray(point))
            if len(selected) == maximum:
                break
        return np.asarray(selected).reshape(-1,2)
    positive = diverse(positive, CONFIG['max_positive_points'])
    negative = sorted(negative,key=lambda p:(p[0]-(x+x2)/2)**2+(p[1]-(y+y2)/2)**2)
    negative = diverse(negative, CONFIG['max_negative_points'])
    points = np.concatenate([positive,np.array(negative).reshape(-1,2)]) - [rx,ry]
    labels = [1]*len(positive) + [0]*len(negative)
    return (np.asarray([x-rx,y-ry,x2-rx,y2-ry], np.float32), points.astype(np.float32), labels)


def exit_score(mask, box, kp):
    x,y,x2,y2 = rect(box)
    area = int(mask.sum())
    inter = int(mask[y:y2,x:x2].sum())
    box_area = (x2-x)*(y2-y)
    purity = inter/max(1,area)
    iou = inter/max(1,box_area+area-inter)
    points = points_in_box(kp,box)
    # 960 宽标签图，2px 容差覆盖像素化及关键点靠近人体边缘。
    if len(points) >= 3:
        support = cv2.dilate(mask.astype(np.uint8),np.ones((5,5),np.uint8))
        xx = points[:,0].astype(int).clip(0,SHAPE[1]-1)
        yy = points[:,1].astype(int).clip(0,SHAPE[0]-1)
        return float(np.dot(CONFIG['exit_weights_with_pose'], [purity,iou,support[yy,xx].mean()]))
    return float(np.dot(CONFIG['exit_weights_without_pose'], [purity,iou]))


def assignment(matrices, src, dst):
    if not matrices or len(src) != len(dst) or len(src) not in (2,3):
        return {},'no_closed_exit',None,None
    scores = np.mean(matrices,axis=0)
    rows = np.arange(len(src))
    ranked = sorted(((float(scores[rows,list(p)].mean()),p) for p in itertools.permutations(range(len(dst)))), reverse=True)
    best, order = ranked[0]
    margin = round(best-ranked[1][0],5)
    weakest = float(min(scores[rows,list(order)]))
    if weakest < CONFIG['min_exit_score'] or margin < CONFIG['min_assignment_margin']:
        return {},'ambiguous_exit',weakest,margin
    return {str(a):dst[b] for a,b in zip(src,order)},'mask_exit',weakest,margin


def seed_quality(logits, sources, rows, poses, roi):
    x,y,x2,y2 = roi
    small = np.stack([cv2.resize(v,(x2-x,y2-y)) for v in logits])
    label, metrics = exclusive_masks(small,None)
    values = []
    for i, (mot, d) in enumerate(zip(sources,metrics)):
        full = np.zeros(SHAPE,np.uint8)
        full[y:y2,x:x2] = label == i+1
        box = rows[mot]['bbox']
        score = exit_score(full, box, poses.get(mot))
        fraction = d['pixels']/max(1,box[2]*box[3])
        quality = score * d['largest_component'] * (1.-d['contested']) * min(1.,fraction/0.22)
        values.append(quality)
    return 0.65*min(values)+0.35*float(np.mean(values))


def initialize(model,state,src,rows,poses,roi,scale,frame_idx=0):
    prompts = {m:prompt(poses,rows,m,roi) for m in src}

    def apply(mode):
        model.reset_state(state)
        info = {}
        for m in src:
            box, pts, labels = prompts[m]
            wanted = [i for i,lbl in enumerate(labels) if mode=='signed' or (mode=='positive' and lbl)]
            active = [labels[i] for i in wanted]
            _,ids,raw = model.add_new_points_or_box(
                state,frame_idx,m,box=box*np.tile(scale,2),
                points=pts[wanted]*scale if wanted else None,labels=active if wanted else None)
            info[str(m)] = {'bbox':rows[m]['bbox'],'positive':active.count(1),'negative':active.count(0)}
        if list(ids) != src:
            raise ValueError('SAM 初始化的对象顺序与提示不一致')
        return info,raw[:,0].float().cpu().numpy()

    # 所有候选仅比较同一干净入口的像素、检测框和关键点，不读取出口。
    scores = {}
    for mode in CONFIG['seed_modes']:
        _,raw = apply(mode)
        scores[mode]=seed_quality(raw,src,rows,poses,roi)
    best = max(scores,key=scores.get)
    info,_ = apply(best)
    return info,best,scores


def consistent_return(pixel_ious, forward, backward, bad):
    if not pixel_ious or not forward or bad - {'fragmented'}:
        return False
    if {str(v):int(k) for k,v in forward.items()} != backward:
        return False
    ious=np.asarray(pixel_ious)
    return bool(ious.min() >= CONFIG['reverse_pixel_iou_floor'] and
                np.min(np.median(ious,axis=0)) >= CONFIG['reverse_pixel_iou_median'])


def individual_edges(src, dst, forward, scores, back_scores, ious, forward_flags, reverse_flags):
    """单人的正反掩码及双向行列均可分辨，才允许在他人的拒绝窗内保留该边。"""
    found = {}
    def isolated(matrix, i, j):
        score = matrix[i,j]
        competing = max(np.delete(matrix[i], j).max(), np.delete(matrix[:,j], i).max())
        return score >= CONFIG['min_exit_score'] and score - competing >= CONFIG['min_assignment_margin']
    for i, mid in enumerate(src):
        j = dst.index(forward[str(mid)])
        flags = forward_flags[mid] | reverse_flags[dst[j]]
        if flags - {'fragmented', 'area_expansion'}:
            continue
        overlap = np.asarray(ious)[:,i]
        if (overlap.min() >= CONFIG['reverse_pixel_iou_floor']
                and np.median(overlap) >= CONFIG['reverse_pixel_iou_median']
                and isolated(scores,i,j) and isolated(back_scores,j,i)):
            found[str(mid)] = dst[j]
    return found


def check_return(model,state,src,dst,first,last,roi,scale,by_frame,poses,window,forward,root,record,forward_scores):
    # 再从独立的出口框初始化。为每个前景逐帧验证像素方向一致，禁止以
    # 再次识别到同一出框、面积恢复或 MOT 同号来覆盖中途的掩码坍缩。
    x,y,x2,y2 = roi
    last_pose = {m:poses.get((last,m)) for m in by_frame[last]}
    _,mode,_=initialize(model,state,dst,by_frame[last],last_pose,roi,scale,last-first)
    scores=[]
    ious=[]
    bad=set()
    forward_flags = {m: {flag for row in record['frames'] for flag in row['flags'].get(str(m),[])} for m in src}
    reverse_flags = {m:set() for m in dst}
    reference=None
    for local,ids,raw in model.propagate_in_video(state,start_frame_idx=last-first,reverse=True):
        if list(ids) != dst:
            raise ValueError('SAM 逆向传播对象顺序变化')
        f=first+local
        logits=np.stack([cv2.resize(v,(x2-x,y2-y)) for v in raw[:,0].float().cpu().numpy()])
        labels,metrics=exclusive_masks(logits,reference)
        if reference is None:
            reference=[d['pixels'] for d in metrics]
            for m,d in zip(dst,metrics):
                box=by_frame[f][m]['bbox']
                if d['pixels'] < box[2]*box[3]*CONFIG['seed_mask_box_min']:
                    d['flags'].append('poor_seed')
        bad.update(flag for d in metrics for flag in d['flags'])
        for m,d in zip(dst,metrics):
            reverse_flags[m].update(d['flags'])
        row=record['frames'][local]
        fwd=cv2.imread(str(root/row['mask']),cv2.IMREAD_GRAYSCALE)[y:y2,x:x2]
        aligned=[]
        for i,m in enumerate(src):
            fm=fwd==i+1
            bm=labels==dst.index(forward[str(m)])+1
            aligned.append(float((fm & bm).sum()/max(1,(fm | bm).sum())))
        ious.append(aligned)
        row['reverse_iou']={str(m):round(v,3) for m,v in zip(src,aligned)}
        if f in window['before']:
            full=np.zeros(SHAPE,np.uint8)
            full[y:y2,x:x2]=labels
            scores.append([[exit_score(full==i+1,by_frame[f][m]['bbox'],poses.get((f,m)))
                            for m in src] for i in range(len(dst))])
    reverse,reason,_,margin=assignment(scores,dst,src)
    independently_confirmed = individual_edges(src,dst,forward,forward_scores,np.mean(scores,axis=0),
                                               ious,forward_flags,reverse_flags)
    return {'accepted':consistent_return(ious,forward,reverse,bad),'mode':mode,
            'independent':independently_confirmed,'reverse_flags':{str(k):sorted(v) for k,v in reverse_flags.items()},
            'mapping':reverse,'reason':reason,'margin':margin,'flags':sorted(bad),
            'min_iou':float(np.min(ious)),'median_iou':np.median(ious,axis=0).round(3).tolist()}


def process_window(model, window, clip, root, cap, by_frame, poses, scale, tmp):
    wid = window['id']
    src = list(window['incoming'])
    dst = list(window['outgoing'])
    a,b = window['start'],window['end']
    candidates = [f for f in window['before'] if f <= a and src and all(m in by_frame.get(f,{}) for m in src)]
    result = {'id':wid,'start':a,'end':b,'sources':src,'frames':[]}
    decision = {'accepted':False,'mapping':{},'reason':'no_clean_seed'}
    if not candidates:
        # 无干净入口时保留窗及原因供核查，绝不在重叠框上冒充纯净初始化。
        return result,decision
    first = min(candidates)
    last = max([b, *window['after']])
    members = set(src+dst+window['members'])
    rows = [o for f in range(first,last+1) for m,o in by_frame.get(f,{}).items() if m in members]
    roi = crop_region(rows)
    x,y,x2,y2 = roi
    seed = by_frame[first]
    crop = np.rint(np.array(roi)*np.tile(scale,2)).astype(int)
    # 冻结原片全分辨率裁切，保持局部细节，最后只将导出标签缩回 MOT 坐标。
    with tempfile.TemporaryDirectory(dir=tmp) as folder:
        cap.set(cv2.CAP_PROP_POS_FRAMES,first)
        for f in range(first,last+1):
            ok, frame = cap.read()
            if not ok:
                raise RuntimeError(f'{clip} 缺少原始帧 {f}')
            if not cv2.imwrite(str(Path(folder)/f'{f:06}.jpg'),frame[crop[1]:crop[3],crop[0]:crop[2]],
                               [cv2.IMWRITE_JPEG_QUALITY,97]):
                raise IOError('写入 SAM 输入裁片失败')
        state = model.init_state(video_path=folder,offload_video_to_cpu=True)
        seed_pose = {m:poses.get((first,m)) for m in seed}
        result.update(seed_frame=first,roi=list(roi),prompts={})
        info,best,scores_by_mode = initialize(model,state,src,seed,seed_pose,roi,scale)
        result.update(prompts=info,seed_mode=best,seed_scores=scores_by_mode)
        reference = None
        scores = []
        bad = set()
        outdir = root/'sam'/clip/wid
        outdir.mkdir(parents=True,exist_ok=True)
        for local_idx,ids,sam_logits in model.propagate_in_video(state):
            if list(ids) != src:
                raise ValueError('SAM 返回的对象顺序与提示不一致')
            f = first+local_idx
            logits = sam_logits[:,0].float().cpu().numpy()
            small = np.stack([cv2.resize(v,(x2-x,y2-y)) for v in logits])
            labels,metrics = exclusive_masks(small,reference)
            if reference is None:
                reference = [d['pixels'] for d in metrics]
                for m,d in zip(src,metrics):
                    _,_,bw,bh=seed[m]['bbox']
                    if d['pixels'] < bw*bh*CONFIG['seed_mask_box_min']:
                        d['flags'].append('poor_seed')
            full = np.zeros(SHAPE,np.uint8)
            full[y:y2,x:x2]=labels
            mask_path = outdir/f'f{f}.png'
            if not cv2.imwrite(str(mask_path),full):
                raise IOError('标签图导出失败')
            flags = {str(m):d['flags'] for m,d in zip(src,metrics) if d['flags']}
            bad.update(reason for reasons in flags.values() for reason in reasons)
            result['frames'].append({'frame':f,'mask':str(mask_path.relative_to(root)),'flags':flags,
                                     'metrics':dict(zip(map(str,src),metrics))})
            if f in window['after'] and dst and all(m in by_frame.get(f,{}) for m in dst):
                scores.append([[exit_score(full == i+1,by_frame[f][m]['bbox'],poses.get((f,m)))
                                for m in dst] for i in range(len(src))])
        model.reset_state(state)
        mapping,reason,weakest,margin=assignment(scores,src,dst)
        reverse={}
        if bad and mapping and window['eligible'] and last>first:
            reverse=check_return(model,state,src,dst,first,last,roi,scale,by_frame,poses,window,mapping,root,result,np.mean(scores,axis=0))
    recovered = bad == {'fragmented'} and reverse.get('accepted')
    if bad:
        reason = 'bidirectional_pixels' if recovered else '+'.join(sorted(bad))
    if not window['eligible']:
        reason = 'window_'+window['reason'] + ('+'+reason if bad else '')
    accepted = bool(mapping and (not bad or recovered) and window['eligible'])
    decision.update(accepted=accepted,mapping=mapping if accepted else {},reason=reason,
                    partial_mapping={} if accepted else reverse.get('independent',{}),
                    exit_proposal=mapping, reverse=reverse, min_score=weakest,margin=margin, scores=np.mean(scores,axis=0).round(3).tolist() if scores else [])
    return result,decision


def run(root, archive, weights, tmp):
    import torch
    from sam2.build_sam import build_sam2_video_predictor
    model = build_sam2_video_predictor(CONFIG['config'],str(weights),device='cuda',
        hydra_overrides_extra=['++model.fill_hole_area=0','++model.non_overlap_masks=false'],
        apply_postprocessing=False)
    torch.set_num_threads(3)
    cv2.setNumThreads(1)
    windows = json.loads((root/'windows.json').read_text())['clips']
    all_decisions = {'clips':{}}
    source_commit = subprocess.check_output(['git','-C',str(Path(__file__).resolve().parents[2]/
        'external-data/game_state/envs/sam2-official'),'rev-parse','HEAD'],text=True).strip()
    save(root/'sam'/'config.json',{**CONFIG,'repo':'https://github.com/facebookresearch/sam2',
                                    'commit':source_commit,'gpu':os.environ.get('CUDA_VISIBLE_DEVICES')})
    save(root/'sam'/'model.json',{**CONFIG,'weights':str(weights),'predictor':'facebookresearch/sam2',
        'commit':source_commit,'torch':torch.__version__, 'precision':'bfloat16',
        'non_overlap_masks':False,'fill_hole_area':0,'note':'关闭内置互斥以测量原始互抢；导出标签时执行互斥。'})
    with torch.inference_mode(), torch.autocast('cuda',dtype=torch.bfloat16):
        for cid,grp in windows.items():
            cap=cv2.VideoCapture(str(archive/'clips'/cid/'input.mp4'))
            scale=np.array([cap.get(cv2.CAP_PROP_FRAME_WIDTH)/SHAPE[1],cap.get(cv2.CAP_PROP_FRAME_HEIGHT)/SHAPE[0]])
            if min(scale)<=0:
                raise ValueError('原片未打开')
            pk=np.load(archive/'inputs'/f'{cid}-keypoints.npz')
            poses={tuple(key):np.asarray(kp)/[*scale,1] for key,kp in zip(pk['keys'],pk['keypoints'])}
            supplement=root/'supplemental_pose'/f'{cid}.npz'
            if supplement.is_file():
                extra=np.load(supplement)
                for key,kp in zip(extra['keys'],extra['keypoints']):
                    poses.setdefault(tuple(key),np.asarray(kp)/[*scale,1])
            obs=json.loads((archive/'inputs'/f'{cid}.json').read_text())['observations']
            by_frame={}
            for row in obs:
                by_frame.setdefault(row['frame'],{})[row['mot_id']]=row
            records=[]
            decisions={}
            for window in grp:
                print(cid,window['id'],window['start'],window['end'],flush=True)
                record,decision=process_window(model,window,cid,root,cap,by_frame,poses,scale,tmp)
                records.append(record)
                decisions[window['id']]=decision
            cap.release()
            save(root/'sam'/cid/'results.json',{'windows':records})
            all_decisions['clips'][cid]=decisions
    save(root/'sam'/'decisions.json',all_decisions)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment',type=Path,required=True)
    parser.add_argument('--archive',type=Path,required=True)
    parser.add_argument('--checkpoint',type=Path)
    args=parser.parse_args()
    default=Path(os.environ['VOLLEY_DATA_ROOT'])/'shared_assets/game_state_net_occlusion'/CONFIG['checkpoint']
    run(args.experiment,args.archive,args.checkpoint or default,Path(os.environ['VOLLEY_TMP_ROOT']))
