"""标记被身份或接地门控挡住的腾空证据，保留原方案的轨迹与事件判定。"""
import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.signal import find_peaks

from net_ab_experiment import read, save


def occluded_arcs(frames, normalized, risk, fps):
    """稳定相机中的双足/髋信号必须都抬升、回落，起点和终点都有真实人体观测。"""
    valid = np.isfinite(normalized).all(axis=1)
    ids = np.flatnonzero(valid)
    arcs = []
    if not len(ids):
        return arcs
    gap = max(1, round(.16*fps))
    for run in np.split(ids,np.flatnonzero(np.diff(frames[ids])>gap+1)+1):
        steps = np.arange(frames[run[0]],frames[run[-1]]+1)
        if len(steps)<max(7,round(fps*.32)):
            continue
        coords = np.stack([np.interp(steps,frames[run],normalized[run,j]) for j in (0,1)],axis=1)
        # 只用插值定位峰；支撑及端点以实测样本计算。
        signal = coords.mean(axis=1)
        peaks, info = find_peaks(signal,prominence=.11,distance=max(3,round(.28*fps)),
                                 wlen=max(7,2*round(.70*fps)+1))
        for index,peak in enumerate(peaks):
            l,r = info['left_bases'][index], info['right_bases'][index]
            peak_frame = steps[peak]
            if not any(abs(frames[run]-peak_frame)<=1):
                continue
            lift = np.minimum(coords[peak]-coords[l],coords[peak]-coords[r])
            if lift[0]<.10 or lift[1]<.09 or lift.max()>.95:
                continue
            left = np.flatnonzero(signal[l:peak+1] <= signal[peak]-.72*info['prominences'][index])+l
            right = np.flatnonzero(signal[peak:r+1] <= signal[peak]-.72*info['prominences'][index])+peak
            if not len(left) or not len(right):
                continue
            a,b = int(steps[left[-1]]),int(steps[right[0]])
            actual = run[(frames[run]>=a)&(frames[run]<=b)]
            if (not len(actual) or frames[actual[-1]]-frames[actual[0]] < .20*fps or
                    len(actual)/(b-a+1)<.70 or np.mean(risk[actual])<.25 or
                    min(peak_frame-a,b-peak_frame)<.07*fps):
                continue
            if np.argmax(coords[l:r+1,0]) - np.argmax(coords[l:r+1,1]) not in range(-round(.18*fps),round(.18*fps)+1):
                continue
            arcs.append(dict(start=int(frames[actual[0]]),peak=int(peak_frame),end=int(frames[actual[-1]]),
                            foot_hip_lift_body=lift.round(3).tolist(),overlap_fraction=round(float(risk[actual].mean()),3)))
    return arcs


def report(root):
    for meta in read(root/'results.json')['clips']:
        cid = meta['id']
        clip = read(root/meta['result'])
        obs = clip['observations']
        groups = defaultdict(list)
        for o in obs:
            groups[o['mot_id']].append(o)
        people = clip['variants']['AB']['players']+clip['variants']['AB']['unassigned']
        owners = {(s['mot_id'],s['frame']):p for p in people for s in p['states'] if s['mot_id'] is not None}
        candidates = []
        with np.load(root/'jobs'/cid/'source/inputs'/f'{cid}-body.npz') as data:
            q = data['q']/data['height'][:,None]
            q[data['hip_conf']<.3] = np.nan
        for mid,rows in groups.items():
            rows.sort(key=lambda o:o['frame'])
            frames = np.asarray([o['frame'] for o in rows])
            risk = np.asarray([bool(o['untrusted']) for o in rows])
            ids = [r['feature_index'] for r in rows]
            for arc in occluded_arcs(frames,q[ids],risk,clip['fps']):
                f = int(frames[np.argmin(abs(frames-arc['peak']))])
                owner = owners[mid,f]
                events = [e for e in owner['events'] if e['a'] <= f <= e['b']]
                passed = any(e['status']=='corrected' for e in events)
                if passed:
                    continue
                candidates.append(dict(**arc,mot_id=mid,owner=owner['id'],linked_corrected=False,
                                       status='遮挡中腾空待核',gate_reasons=sorted({r for e in events for r in e['rejection_reasons']})))
        candidates.sort(key=lambda c:(c['peak'],c['mot_id']))
        save(root/'review/visual_audit'/f'{cid}_occluded_jumps.json',
             dict(clip=cid,origin='WHAM相机稳定双足/髋同步抬升与回落；只标记未修正的遮挡候选，名额和坐标沿用本轮结果',
                  candidates=candidates))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--experiment',type=Path,required=True)
    report(p.parse_args().experiment.resolve())
