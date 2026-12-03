"""将同场已标定的地面特征迁移至主镜头，复用四个标定缓存并自动选人。"""
import argparse
import os
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np

from court_jump import camera_motion, homography, project
from net_ab_experiment import read, save
from net_gen_geometry_lines import color_evidence, court_masks, refine_paint
from net_gen_geometry_teams import correct_sides
from rally_occlusion_algorithms import overlap_flags
from rally_occlusion_repair import configuration
from rally_tracking import associate_fragments, load_video, tracklets

CORNERS = np.array([[0, 0], [18, 0], [18, 9], [0, 9]], np.float64)
LINES = [[(0, 0), (18, 0)], [(0, 9), (18, 9)]] + [[(x, 0), (x, 9)] for x in (0, 6, 9, 12, 18)]


def exclude_people(mask, rows):
    for x, y, w, h in rows[:, 2:6] / 2:
        cv2.rectangle(mask, (int(x)-3, int(y)-3), (int(x+w)+3, int(y+h)+3), 0, -1)


def sift_points(image, rows):
    mask = np.full(image.shape[:2], 255, np.uint8)
    mask[-105:, :730] = 0
    mask[:60] = 0
    exclude_people(mask, rows)
    sift = cv2.SIFT_create(nfeatures=1700, contrastThreshold=.018)
    points, desc = sift.detectAndCompute(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), mask)
    return np.float32([p.pt for p in points]).reshape(-1, 2), desc


def projection_values(path):
    # 归档文件附带的球员/跳跃/人工标签等字段不进入任何计算。
    data = read(path)
    return {f['frame']: np.array(f['h_world_image_960']) for f in data['frames'] if f.get('h_world_image_960') is not None}


def make_bank(archive, match):
    bank = []
    root = archive/'20261202_ball_interaction_rally_linkage/clips'
    for folder in sorted(root.glob(f'{match}_r*')):
        mats = projection_values(folder/'projection.json')
        rows = np.loadtxt(folder/'tracks.txt', delimiter=',', ndmin=2)
        cap = cv2.VideoCapture(str(folder/'input.mp4'))
        for f in np.linspace(min(mats), max(mats), 5).astype(int):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(f))
            ok, image = cap.read()
            if not ok:
                raise RuntimeError(f'{folder.name} f{f} 读取失败')
            uv, d = sift_points(cv2.resize(image, (960, 540)), rows[rows[:, 0] == f+1])
            bank.append((folder.name, int(f), uv, d, mats[f]))
        cap.release()
    return bank


def transfer_frame(image, rows, bank):
    target, desc = sift_points(image, rows)
    if desc is None or len(desc) < 16:
        return None
    matcher = cv2.FlannBasedMatcher(dict(algorithm=1, trees=4), dict(checks=48))
    matcher.add([desc])
    matcher.train()
    best = None
    masks = court_masks(image)
    for cid, f, source, ref, prev in bank:
        pairs = matcher.knnMatch(ref, k=2)
        matches = [a for a, b in pairs if a.distance < .72*b.distance]
        if len(matches) < 12:
            continue
        a = source[[m.queryIdx for m in matches]]
        b = target[[m.trainIdx for m in matches]]
        t, keep = cv2.findHomography(a, b, cv2.RANSAC, 2.5, maxIters=2000)
        if t is None:
            continue
        keep = keep.reshape(-1).astype(bool)
        if keep.sum() < 12:
            continue
        ab = b[keep]
        spread = np.ptp(ab, axis=0)
        if spread[0] < 130 or spread[1] < 42 or cv2.contourArea(cv2.convexHull(ab)) < 3500:
            continue
        h = t @ prev
        corners = project(h, CORNERS)
        if not cv2.isContourConvex(corners.astype(np.float32)) or np.max(np.abs(corners)) > 3500:
            continue
        if not (corners[1, 0] > corners[0, 0] and corners[0, 1] > corners[3, 1]):
            continue
        agreement = color_evidence(h, masks)
        if agreement < .42:
            continue
        residual = np.linalg.norm(project(t, a[keep])-ab, axis=1)
        score = float(keep.sum() * agreement**2 * min(1., spread[0]/420) * min(1., spread[1]/110) /
                      (1.+np.median(residual)))
        if best is None or score > best[0]:
            best = (score, refine_paint(h/h[2, 2], masks), {'reference': cid, 'ref_frame': f, 'inliers': int(keep.sum()),
                                      'court_color_agreement':agreement, 'median_residual_px': float(np.median(residual)), 'spread_px': spread.tolist()})
    return best


def shot_segments(images, threshold):
    thumbs = np.array([cv2.resize(im, (96, 54)).astype(np.int16) for im in images])
    mad = np.abs(thumbs[1:]-thumbs[:-1]).mean(axis=(1, 2, 3))
    cuts = [0] + (np.flatnonzero(mad > threshold)+1).tolist() + [len(images)]
    return [(lo, end-1) for lo, end in zip(cuts[:-1], cuts[1:])], cuts[1:-1]


def select_segment(segments, frames):
    # 同机位重播可能再次通过匹配。按连续实播证据最多、起点最早裁决。
    ordered = sorted(segments, key=lambda span: (-sum(span[0] <= f <= span[1] for f in frames), span[0]))
    if not ordered or not any(ordered[0][0] <= f <= ordered[0][1] for f in frames):
        raise ValueError('未发现受同场地面参照支持的主镜头')
    return ordered[0]


def extend(images, rows, known, bounds, motion, bank):
    hs = dict(known)
    diag = []
    keys = sorted(known)
    lo, hi = bounds
    groups = [(keys[0], lo, -1), *[(a, b, 1) for a,b in zip(keys[:-1], keys[1:]) if b>a+1],
              (keys[-1], hi, 1)]
    for start, end, step in groups:
        anchor = hs.get(end)
        previous = start
        path = {}
        for f in range(start+step, end+step, step):
            g0, g1 = (cv2.cvtColor(images[j], cv2.COLOR_BGR2GRAY) for j in (previous, f))
            t, evidence = camera_motion(g0, g1, hs[previous], rows[rows[:, 0]==previous+1], rows[rows[:, 0]==f+1], motion)
            if t is None:
                recovered = transfer_frame(images[f], rows[rows[:, 0]==f+1], bank)
                if recovered is None:
                    diag.append({'frame': f, 'kind':'missing_klt_and_reference', **evidence})
                    break
                h = recovered[1]
                diag.append({'frame': f, 'kind': 'reference_recovered', **recovered[2]})
            else:
                h = t @ hs[previous]
            path[f] = h/h[2,2]
            hs[f] = path[f]
            previous = f
        if anchor is not None:
            # 两侧的标定锚都可用时，将累计漂移分摊至两者之间；相邻 KLT 仍主导逐帧运动。
            if end in path:
                delta = project(anchor, CORNERS)-project(path[end], CORNERS)
                for f, h in path.items():
                    alpha = (f-start)/(end-start)
                    hs[f] = homography(CORNERS, project(h, CORNERS)+alpha*delta)
            hs[end] = anchor
    return hs, diag


def estimate(images, rows, bank, motion, known):
    segments, cuts = shot_segments(images, 40)
    diagnostics = {}
    if known:
        bounds = select_segment(segments, known)
    else:
        for lo, hi in segments:
            probe = set(range(lo, hi+1, 28)) | {(lo+hi)//2, hi}
            for f in sorted(probe):
                got = transfer_frame(images[f], rows[rows[:, 0]==f+1], bank)
                if got is not None:
                    known[f] = got[1]
                    diagnostics[f] = got[2]
        bounds = select_segment(segments, known)
    known = {f:v for f,v in known.items() if bounds[0] <= f <= bounds[1]}
    hs, steps = extend(images, rows, known, bounds, motion, bank)
    return hs, bounds, {'cuts': cuts, 'matching': diagnostics, 'klt_exceptions': steps,
                        'missing': sorted(set(range(bounds[0],bounds[1]+1))-set(hs))}


def transition_length(scores):
    """边缘出现快速衰减的大范围颜色变化才视作转场，平移和球员运动作局部背景估计。"""
    if len(scores)<10:
        return 0
    background=float(np.median(scores[-6:]))
    if (scores[0]<max(.09, background+.08) or
            min(scores[1:4])>background+.48*(scores[0]-background)):
        return 0
    for i,score in enumerate(scores):
        if score<=background+.015:
            return i
    return 0


def trim_transitions(images, mats, bounds):
    lo,hi=bounds
    changed=[]
    small=np.diag([.5,.5,1.])
    if hi-lo<24:
        return list(bounds),changed
    for edge,step in ((lo,1),(hi,-1)):
        frames=[edge+i*step for i in range(24)]
        if any(f not in mats for f in frames):
            continue
        blurred={f:cv2.GaussianBlur(cv2.resize(images[f],(480,270)),(9,9),2.3) for f in frames}
        scores=[]
        for a,b in zip(frames[:14],frames[10:]):
            transform=small @ mats[a] @ np.linalg.inv(mats[b]) @ np.linalg.inv(small)
            other=cv2.warpPerspective(blurred[b],transform,(480,270))
            valid=cv2.warpPerspective(np.ones((270,480),'uint8'),transform,(480,270))>0
            valid[:24]=valid[-24:]=False
            delta=np.max(np.abs(blurred[a].astype('float32')-other),axis=2)
            scores.append(float(np.mean(delta[valid]>45)) if valid.any() else 0.)
        trimmed=transition_length(scores)
        changed.append({'edge':edge,'direction':step,'drop_frames':frames[:trimmed],
                        'registered_color_change':scores})
        if step==1:
            lo+=trimmed
        else:
            hi-=trimmed
    return [lo,hi],changed


def roster_score(t, total):
    points = np.array([o['xy'] for o in t['observations'].values()])
    dx = np.maximum(0, np.maximum(-points[:,0], points[:,0]-18))
    dy = np.maximum(0, np.maximum(-points[:,1], points[:,1]-9))
    dist = np.hypot(dx, dy)
    inside = float(np.mean(dist < .65))
    near = float(np.mean(dist < 1.8))
    # 允许场外发球/救球；位置长期停留在席位或裁判台上的轨迹不会有充分场内证据。
    return len(points)/total*(.16+.63*inside+.21*near), near


def raw_observations(candidates):
    # associate_fragments 会原地合并已选轨迹。先冻结原始行，保证每个 MOT 框只出现一次。
    obs = [dict(o) for t in candidates for o in t['observations'].values()]
    obs.sort(key=lambda o:(o['frame'],o['mot_id']))
    for i,o in enumerate(obs):
        o['feature_index'] = i
    return obs


def simultaneous_roster(tracks, bounds):
    lo, hi = bounds
    roster = []
    for side in ('L','R'):
        scored = [(t, *roster_score(t, hi-lo+1)) for t in tracks if t['side'] == side]
        scored = [(t,s) for t,s,near in scored if near > .12]
        per_frame = defaultdict(list)
        for t, score in scored:
            for f in t['observations']:
                per_frame[f].append((score,t))
        best, chosen = None, []
        for f, candidates in per_frame.items():
            top = sorted(candidates, key=lambda x:(-x[0],x[1]['mot_id']))[:6]
            key = (len(top), sum(s for s,_ in top), -f)
            if best is None or key > best:
                chosen, best = [t for _,t in top], key
        for i,t in enumerate(sorted(chosen, key=lambda t:t['mot_id'])):
            roster.append({**t, 'player_id': f'{side}{i+1}', 'aliases':[t['mot_id']], 'links':[]})
    used = {t['mot_id'] for t in roster}
    return roster, [t for t in tracks if t['mot_id'] not in used]


def make_sidecar(root, cid, video, mot):
    data = Path(os.environ['VOLLEY_DATA_ROOT'])
    archive = data/'Archived/eval'
    cfg = read(archive/'20261202_game_state_rally_tracking/plan.json')
    frozen = archive/'20261203_game_state_rally_occlusion_repair_v2'
    cache = data/'shared_assets/game_state_vnl10_20261203/calibration'/f'{cid}.json'
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS)
    frames = round(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if (round(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),round(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))) != (1920,1080):
        raise ValueError(f'输入必须匹配 1920×1080 MOT 坐标 {video}')
    cap.release()
    if (frozen/'inputs'/f'{cid}.json').exists():
        inputs = read(frozen/'inputs'/f'{cid}.json')
        base = read(archive/'20261202_game_state_rally_tracking/clips'/cid/'result.json')
        roster = [{k:p[k] for k in ('id','side','aliases','links')} for p in base['players']]
        bounds = base['main_shot']
        obs = inputs['observations']
        mats = inputs['homographies']
        source = str(frozen/'inputs'/f'{cid}.json')
        diagnostics = {'cuts':base['shot_detection']['cuts'], 'missing':base['camera']['missing']}
    else:
        images = load_video(video)
        if len(images) != frames:
            raise RuntimeError(f'视频实际解码 {len(images)} / {frames}')
        rows = np.loadtxt(mot,delimiter=',',ndmin=2)
        legacy = archive/'20261202_ball_interaction_rally_linkage/clips'/cid/'projection.json'
        cal = read(cache) if cache.exists() else {}
        if cal.get('version') in (2,3):
            hs = {int(f):np.asarray(h) for f,h in cal['homographies'].items()}
            bounds, diagnostics = cal['main_shot'], cal['camera']
        else:
            known = projection_values(legacy) if legacy.exists() else {}
            bank = make_bank(archive, cid.split('_')[0])
            hs, bounds, diagnostics = estimate(images, rows, bank, cfg['motion'], known)
        if cal.get('version') != 3:
            bounds,border_log=trim_transitions(images,hs,bounds)
            diagnostics['edge_transition_gate']=border_log
            hs={f:h for f,h in hs.items() if bounds[0]<=f<=bounds[1]}
            diagnostics['missing']=sorted(set(range(bounds[0],bounds[1]+1))-set(hs))
            save(cache, {'version':3, 'id':cid, 'frames':frames, 'fps':fps,'main_shot':bounds, 'camera':diagnostics,
                         'inherited':str(legacy) if legacy.exists() else None,
                         'homographies':{str(f):h.tolist() for f,h in hs.items()}})
        mats = {str(f):h.tolist() for f,h in hs.items()}
        candidates = tracklets(rows, hs, images, bounds)
        obs = raw_observations(candidates)
        slots, unused = simultaneous_roster(candidates, bounds)
        associate_fragments(slots, unused, fps, cfg['config'])
        roster = [{'id':p['player_id'], **{k:p[k] for k in ('side','aliases','links')}} for p in slots]
        # 即使全程只观察到五人，第六个名额也保持空缺。
        for side in ('L','R'):
            present = sum(p['side']==side for p in roster)
            roster += [{'id':f'{side}{i}', 'side':side, 'aliases':[], 'links':[]} for i in range(present+1,7)]
        source = str(cache)
    labels = {a:p['id'] for p in roster for a in p['aliases']}
    for o in obs:
        o['slot'] = labels.get(o['mot_id'])
    switches = []
    officials = []
    if not (frozen/'inputs'/f'{cid}.json').exists():
        switches,officials = correct_sides(obs, images, fps)
        overlap_flags(obs, configuration('vnl_rally_tracking_v2_1')['overlap'])
    result = {'cross_team_switches': switches, 'offcourt_rejections':officials,'id':cid, 'frames':frames,'fps':fps,'video':str(video.resolve()),'mot':str(mot.resolve()),
              'main_shot':bounds,'homographies':mats,'observations':obs,'roster':roster,
              'calibration_source':source,'camera':diagnostics}
    save(root/'geometry'/f'{cid}.json',result)
    print(cid, frames, bounds, 'H',len(mats),'人选', [x['aliases'] for x in roster],flush=True)


def audit_tile(data, f):
    cap = cv2.VideoCapture(data['video'])
    cap.set(cv2.CAP_PROP_POS_FRAMES, f)
    ok, image = cap.read()
    cap.release()
    if not ok:
        raise IOError(f)
    im = cv2.resize(image,(960,540))
    matrix = data['homographies'].get(str(f))
    if matrix:
        for pts in LINES:
            a,b = project(np.array(matrix), pts).astype(int)
            cv2.line(im, tuple(a), tuple(b), (255,0,255), 2, cv2.LINE_AA)
    for o in data['observations']:
        if o['frame'] != f or not o['slot']:
            continue
        x,y,w,h = np.rint(o['bbox']).astype(int)
        col = (20,245,30) if o['slot'][0]=='L' else (30,240,255)
        cv2.rectangle(im,(x,y),(x+w,y+h),col,2)
        cv2.putText(im,o['slot'],(x,y-2),0,.64,(0,0,0),4,cv2.LINE_AA)
        cv2.putText(im,o['slot'],(x,y-2),0,.64,col,1,cv2.LINE_AA)
    label = f"{data['id']}  f{f}   main {data['main_shot'][0]}..{data['main_shot'][1]}"
    cv2.rectangle(im,(0,0),(620,36),(20,20,20),-1)
    cv2.putText(im,label,(6,26),0,.76,(244,244,244),2,cv2.LINE_AA)
    return cv2.resize(im,(530,298))


def montage(root, clips):
    for match in sorted({c['match'] for c in clips}):
        rows = []
        boundaries = []
        for clip in [c for c in clips if c['match']==match]:
            data = read(root/'geometry'/f"{clip['id']}.json")
            lo,hi = data['main_shot']
            frames = [round(lo+(hi-lo)*fraction) for fraction in (.12,.50,.88)]
            rows.append(np.hstack([audit_tile(data,f) for f in frames]))
            ends=[max(0,lo-1),lo,hi,min(data['frames']-1,hi+1)]
            boundaries.append(np.hstack([cv2.resize(audit_tile(data,f),(380,214)) for f in ends]))
        dst = root/f'review/visual_audit/geometry_{match}.jpg'
        dst.parent.mkdir(parents=True,exist_ok=True)
        cv2.imwrite(str(dst),np.vstack(rows),[cv2.IMWRITE_JPEG_QUALITY,90])
        cv2.imwrite(str(dst.with_name(f'boundaries_{match}.jpg')),np.vstack(boundaries),[cv2.IMWRITE_JPEG_QUALITY,90])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment', type=Path, required=True)
    parser.add_argument('--clip')
    parser.add_argument('--montage',action='store_true')
    args = parser.parse_args()
    cv2.setNumThreads(2)
    cv2.setRNGSeed(0)
    clips = read(args.experiment/'plan.json')['clips']
    if args.montage:
        montage(args.experiment, clips)
        return
    archive = Path(os.environ['VOLLEY_DATA_ROOT'])/'Archived/eval/20261201_game_state_vnl_dual_baseline/clips'
    for clip in clips:
        cid = clip['id']
        if args.clip and cid != args.clip:
            continue
        folder = archive/cid
        if folder.is_dir():
            video, mot = folder/'input.mp4', folder/'deep-eiou/tracks.txt'
        else:
            folder = args.experiment/'clips'/cid
            video, mot = folder/'input.mp4', folder/'tracks.txt'
        make_sidecar(args.experiment, cid, video, mot)


if __name__ == '__main__':
    main()
