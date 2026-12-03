"""独立比较归档哨声与窄窗 STFT 候选。所有偏移以原有发球预测为零点。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess

import numpy as np
from scipy.signal import stft

from vis_camera import serve_clock
from vis_sampling import load, save, probe


def detect(video, lo, hi, p):
    rate=p['rate']
    audio=subprocess.check_output(['ffmpeg','-nostdin','-v','error','-ss',str(lo),'-i',str(video),
            '-t',str(hi-lo),'-map','0:a:0','-ac','1','-ar',str(rate),'-f','s16le','pipe:1'])
    x=np.frombuffer(audio,dtype='<i2').astype('float32')
    if len(x)<p['fft']:
        return []
    freq,t,z=stft(x,rate,nperseg=p['fft'],noverlap=p['fft']-p['hop'],boundary=None,padded=False)
    power=np.abs(z)**2
    band=power[(freq>=p['band_hz'][0])&(freq<=p['band_hz'][1])]
    peak=band.max(axis=0)
    mask=((peak>=10**(p['min_tone_db']/10)*np.maximum(1e-10,np.median(band,axis=0)))
          &(band.sum(axis=0)>=p['min_band_fraction']*power.sum(axis=0)))
    hits=np.flatnonzero(mask)
    centers=[]
    for group in np.split(hits,np.where(np.diff(hits)*p['hop']/rate>p['merge_gap_seconds'])[0]+1):
        if len(group) and p['min_seconds'] <= (group[-1]-group[0]+1)*p['hop']/rate <= p['max_seconds']:
            centers.append(float(lo+t[group[np.argmax(peak[group])]]))
    return centers


def stats(times, centers, p):
    a,b=p['window']
    bins=np.arange(a,b+p['bin_seconds']/2,p['bin_seconds'])
    all_deltas=[]
    rows=[]
    for no,t in times:
        offsets=[] if t is None else [x-t for x in centers if t+a<=x<=t+b]
        rows.append(dict(rally=no,pred=t,deltas=offsets))
        all_deltas.extend(offsets)
    counts,_=np.histogram(all_deltas,bins)
    top=int(counts.max())
    peaks=np.flatnonzero(counts==top) if top else []
    # 并列最高箱均报告。背景仅剔除第一个最高箱，避免并列时抬高峰噪比。
    background=float(np.median(np.delete(counts,peaks[0]))) if top else 0
    return dict(total=len(rows),with_candidates=sum(bool(r['deltas']) for r in rows),
                fraction=sum(bool(r['deltas']) for r in rows)/len(rows),pairs=len(all_deltas),
                bin_edges=bins.tolist(),counts=counts.tolist(),
                peak_centers=[float((bins[i]+bins[i+1])/2) for i in peaks],
                peak_count=top,background_median=background,peak_noise=top/background if background else None,
                rows=rows)


def diagnose(root, archive, videos, workers):
    p=load(root/'protocol.json')['whistle']
    def one(base):
        rows=load(base/'aligned_rallies.json')
        mid=str(rows[0]['match'])
        video=videos/(base.name+'_p1')/'match.mp4'
        duration=probe(video)[2]
        times=[(r['rally'],serve_clock(r)[0]) for r in rows]
        windows=sorted((max(0,t+p['window'][0]),min(duration,t+p['window'][1])) for _,t in times if t is not None)
        spans=[]
        for lo,hi in windows:
            if hi<=lo:
                continue
            if spans and lo<=spans[-1][1] and hi-spans[-1][0]<=26:
                spans[-1][1]=max(hi,spans[-1][1])
            else:
                spans.append([lo,hi])
        events=[]
        for lo,hi in spans:
            events.extend(detect(video,lo,hi,p))
        # 长串交叠窗口分批时去掉同一谱峰的重复命中。
        unique=[]
        for t in sorted(events):
            if not unique or t-unique[-1]>p['hop']/p['rate']:
                unique.append(t)
        info=dict(stft=stats(times,unique,p),decoded_windows=len(spans),
                  decoded_seconds=sum(h-l for l,h in spans),max_decode_seconds=max(h-l for l,h in spans))
        source=archive/'outputs'/mid/'whistles.json'
        if source.exists():
            info['archive_source']=str(source)
            info['archived']=stats(times,load(source)['centers'],p)
            info['min_peak_separation_seconds']=min((abs(a-b) for a in info['archived']['peak_centers']
                    for b in info['stft']['peak_centers']),default=None)
        return mid,info
    with ThreadPoolExecutor(workers) as pool:
        matches=dict(pool.map(one,sorted(root.glob('BV*'))))
    out=dict(protocol=load(root/'plan.json')['protocol'],parameters=p,matches=matches)
    evaluation=root/'start_evaluation.json'
    if evaluation.exists():
        out['visual_anchor_pred_late_seconds']=load(evaluation)['pred_late_seconds_by_match']
    save(root/'whistle_diagnostics.json',out)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ['experiment','archive','videos']:
        parser.add_argument('--'+name,required=True,type=Path)
    parser.add_argument('--workers',type=int,default=4)
    args=parser.parse_args()
    diagnose(args.experiment,args.archive,args.videos,args.workers)
