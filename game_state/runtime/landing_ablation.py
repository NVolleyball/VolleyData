"""落地诊断：冻结既有标定，区分腾空滤波污染、边界及脚点影响。"""
import argparse
import json
import shutil
from pathlib import Path

import cv2
import numpy as np
from scipy.signal import butter, sosfiltfilt

from court_jump import project


def read(path):
    return json.loads(path.read_text())


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def prepare(root):
    events = read(root / 'source/annotations.json')['jumps']
    manifest = []
    for event in events:
        data = read(root / 'clips' / event['clip'] / 'projection.json')
        cap = cv2.VideoCapture(str(root / 'clips' / event['clip'] / 'input.mp4'))
        for boundary in ['takeoff', 'landing']:
            center = event[boundary]
            frames = list(range(center - 6, center + 10))
            rows = [next(p for p in data['frames'][f]['players'] if p['id'] == event['track_id']) for f in frames]
            feet = np.array([[p['bbox'][0] + p['bbox'][2] / 2, p['bbox'][1] + p['bbox'][3]] for p in rows]) * 2
            # 固定裁剪坐标，原片像素尺度；上下文保留到膝部以上。
            x0 = int(feet[:, 0].mean()) - 100
            y0 = int(feet[:, 1].mean()) - 140
            canvas = np.zeros((4 * 390, 4 * 300, 3), np.uint8)
            for i, f in enumerate(frames):
                cap.set(cv2.CAP_PROP_POS_FRAMES, f)
                ok, im = cap.read()
                if not ok:
                    raise ValueError(f'无法读取帧 {f}')
                crop = im[y0:y0 + 240, x0:x0 + 200].copy()
                name = f'{event["id"]}-{f}.jpg'
                cv2.imwrite(str(root / 'evidence' / name), crop)
                tile = cv2.resize(crop, (300, 360))
                tile = cv2.copyMakeBorder(tile, 30, 0, 0, 0, cv2.BORDER_CONSTANT)
                cv2.putText(tile, f'f{f} x{x0} y{y0}', (4, 22), cv2.FONT_HERSHEY_SIMPLEX, .55, (255,255,255), 1)
                canvas[(i//4)*390:(i//4+1)*390, (i%4)*300:(i%4+1)*300] = tile
                manifest.append({'event': event['id'], 'boundary': boundary, 'frame': f, 'crop_origin_1920': [x0,y0], 'crop_size': [200,240], 'image': name})
            cv2.imwrite(str(root / 'evidence' / f'{event["id"]}-{boundary}.jpg'), canvas)
        cap.release()
    write(root / 'evidence/manifest.json', manifest)


def smooth_track(raw, fps, config):
    filled = raw.copy()
    observed = np.where(np.isfinite(raw[:, 0]))[0]
    for a, b in zip(observed[:-1], observed[1:]):
        if 1 < b-a <= config['gap_fill_max_frames']+1:
            filled[a:b+1] = np.linspace(raw[a], raw[b], b-a+1)
    valid = np.where(np.isfinite(filled[:, 0]))[0]
    smooth = filled.copy()
    sos = butter(config['order'], config['cutoff_hz'], fs=fps, output='sos')
    for run in np.split(valid, np.where(np.diff(valid) > 1)[0]+1):
        if len(run) < 3:
            continue
        pad = config['edge_pad_frames']
        padded = np.pad(filled[run], ((pad,pad),(0,0)), mode='edge')
        smooth[run] = sosfiltfilt(sos, padded, axis=0, padtype=None)[pad:-pad]
    return smooth


def reconstruct(raw, a, b, fps, config, mask_air=True):
    """先消除腾空观测，再滤波，最后恢复区间内匀速；不额外平滑拼接。"""
    if not 0 <= a < b < len(raw) or not np.isfinite(raw[[a,b]]).all():
        raise ValueError('跳跃端点缺失或范围无效')
    clean = raw.copy()
    if mask_air:
        clean[a:b+1] = np.linspace(raw[a], raw[b], b-a+1)
    smooth = smooth_track(clean, fps, config)
    result = smooth.copy()
    result[a:b+1] = np.linspace(smooth[a], smooth[b], b-a+1)
    return result


def linear_points(frames, points, query):
    """分段线性补点，窗口端最多外推一帧；不读取留出点坐标。"""
    frames, points = np.asarray(frames), np.asarray(points)
    if len(frames) < 2 or min(query) < frames[0]-1 or max(query) > frames[-1]+1:
        raise ValueError('人工窗口至少两个拟合帧，端点最多外推一帧')
    result = np.column_stack([np.interp(query, frames, points[:,d]) for d in range(2)])
    for i, f in enumerate(query):
        if f < frames[0]:
            result[i] = points[0] + (f-frames[0])*(points[1]-points[0])/(frames[1]-frames[0])
        if f > frames[-1]:
            result[i] = points[-1] + (f-frames[-1])*(points[-1]-points[-2])/(frames[-1]-frames[-2])
    return result


def boundary_metrics(xy, b, fps):
    before, after = (xy[b]-xy[b-1])*fps, (xy[b+1]-xy[b])*fps
    return {'velocity_before_m_s': before.tolist(), 'velocity_after_m_s': after.tolist(),
            'velocity_change_m_s': float(np.linalg.norm(after-before)),
            'next_5_frames_displacement_m': float(np.linalg.norm(xy[b+5]-xy[b])),
            'max_step_around_landing_m': float(np.linalg.norm(np.diff(xy[b-3:b+6], axis=0),axis=1).max())}


def finite_list(array):
    return [p.tolist() if np.isfinite(p).all() else None for p in array]


def run(root):
    plan = read(root/'plan.json')
    annotations = read(root/'annotations.json')
    original = read(root/'source/annotations.json')['jumps']
    results = {'protocol':plan['protocol'], 'quality_approved':False, 'events':[]}
    for event in original:
        data = read(root/'clips'/event['clip']/'projection.json')
        ann = annotations['events'][event['id']]
        lo, hi = data['valid_frames']
        fps = data['clip']['fps']
        rows = [next((p for p in data['frames'][f]['players'] if p['id']==event['track_id']),None) for f in range(lo,hi+1)]
        raw = np.array([p['raw'] if p and p['raw'] else [np.nan,np.nan] for p in rows])
        a0,b0 = event['takeoff']-lo,event['landing']-lo
        a,b = ann['takeoff']-lo,ann['landing']-lo
        baseline = np.array([p['corrected'] if p else [np.nan,np.nan] for p in rows])
        reproduced = reconstruct(raw,a0,b0,fps,plan['filter'],mask_air=False)
        difference = float(np.nanmax(np.abs(baseline-reproduced)))
        if difference > 1e-8:
            raise ValueError(f'旧版本复现不一致 {difference}')
        methods = {'A':baseline,
                   'B':reconstruct(raw,a0,b0,fps,plan['filter']),
                   'C':reconstruct(raw,a,b,fps,plan['filter'])}
        observations=[]
        for p in ann['points']:
            h = np.array(data['frames'][p['frame']]['h_world_image_960'])
            image = np.array(p['image_1920'])/2
            world = project(np.linalg.inv(h),[image])[0]
            offsets = np.array([[s,t] for s in [-3,3] for t in [-3,3]])
            uncertainty = float(np.linalg.norm(project(np.linalg.inv(h),image+offsets)-world,axis=1).max())
            observations.append({**p,'world':world.tolist(),'pixel_uncertainty_world_radius_m':uncertainty})
        manual_raw=raw.copy()
        for side in ['pre','post']:
            pts=[p for p in observations if (p['frame']<=ann['takeoff'] if side=='pre' else p['frame']>=ann['landing'])]
            fit=[p for p in pts if p['role']=='fit']
            frames=list(range(min(p['frame'] for p in pts),max(p['frame'] for p in pts)+1))
            values=linear_points([p['frame'] for p in fit],[p['world'] for p in fit],frames)
            manual_raw[np.array(frames)-lo]=values
        methods['D']=reconstruct(manual_raw,a,b,fps,plan['filter'])
        scores={}
        for key,xy in methods.items():
            errors=[float(np.linalg.norm(xy[p['frame']-lo]-p['world'])) for p in observations if p['role']=='holdout']
            scores[key]={'reviewed_landing':boundary_metrics(xy,b,fps),
                         'legacy_landing':boundary_metrics(xy,b0,fps),
                         'holdout_contact_proxy':{'count':len(errors),'mean_m':float(np.mean(errors)),'max_m':max(errors)},
                         'holdout_errors_m':errors}
            start,end=min(b0,b)-3,max(b0,b)+5
            scores[key]['common_landing_window']={'frames':[start+lo,end+lo],
                'max_velocity_change_m_s':float(np.linalg.norm(np.diff(xy[start:end+1],n=2,axis=0)*fps,axis=1).max())}
        # 在复核区间内完整枚举边界，不按结果挑选。
        variants=[]
        for af in range(ann['takeoff_range'][0],ann['takeoff_range'][1]+1):
            for bf in range(ann['landing_range'][0],ann['landing_range'][1]+1):
                xy=reconstruct(raw,af-lo,bf-lo,fps,plan['filter'])
                window=slice(a-3,b+6)
                variants.append({'takeoff':af,'landing':bf,'max_difference_from_C_m':float(np.linalg.norm(xy[window]-methods['C'][window],axis=1).max())})
        output={**event,'reviewed':ann,'fps':fps,'valid_frames':[lo,hi],
                'raw':finite_list(raw),'methods':{k:finite_list(v) for k,v in methods.items()},
                'observations':observations,'scores':scores,'boundary_sensitivity':variants,
                'baseline_reproduction_max_abs_m':difference,
                'view_window':[min(event['takeoff'],ann['takeoff'])-10,max(event['landing'],ann['landing'])+12]}
        results['events'].append(output)
        # 标注叠加回原始裁剪，暴露选错脚或转录错误，不以指标大小反向改点。
        manifest=read(root/'evidence/manifest.json')
        tiles=[]
        for obs in observations:
            m=next(x for x in manifest if x['event']==event['id'] and x['frame']==obs['frame'])
            im=cv2.imread(str(root/'evidence'/m['image']))
            xy=np.array(obs['image_1920'])-m['crop_origin_1920']
            color=(220,140,255) if obs['role']=='fit' else (100,240,255)
            cv2.circle(im,tuple(xy.astype(int)),5,color,1)
            im=cv2.copyMakeBorder(im,26,0,0,0,cv2.BORDER_CONSTANT)
            cv2.putText(im,f"f{obs['frame']} {obs['role']}",(4,18),cv2.FONT_HERSHEY_SIMPLEX,.45,color,1)
            tiles.append(im)
        while len(tiles)%6:tiles.append(np.zeros_like(tiles[0]))
        sheet=cv2.vconcat([cv2.hconcat(tiles[i:i+6]) for i in range(0,len(tiles),6)])
        cv2.imwrite(str(root/'evidence'/f'{event["id"]}-annotations.jpg'),sheet)
        print(json.dumps({'id':event['id'],'scores':scores},ensure_ascii=False),flush=True)
    write(root/'results.json',results)
    shutil.copyfile(Path(__file__).with_name('landing_ablation_review.html'),root/'review/index.html')
    shutil.copyfile(Path(__file__).resolve().parents[2]/'review_tools/client.js',root/'review/client.js')
    if not (root/'review/approval.json').exists():
        write(root/'review/approval.json',{'status':'pending','human_approved':False,'events':{e['id']:{'decision':'pending','notes':''} for e in original}})
    for name in ['landing_ablation.py','landing_ablation_review.html','test_landing_ablation.py','test_landing_ablation_review.cjs','court_jump.py']:
        shutil.copyfile(Path(__file__).with_name(name),root/'source'/name)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment', type=Path, required=True)
    parser.add_argument('stage', choices=['prepare','run'])
    args = parser.parse_args()
    {'prepare':prepare,'run':run}[args.stage](args.experiment.resolve())
