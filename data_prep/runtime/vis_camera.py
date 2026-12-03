"""用全场低分辨率帧学习常见机位，在受比分变化保护的局部窗口查找切镜。"""
import re
import subprocess

import cv2
import numpy as np

from vis_sampling import load, save

CAMERA = dict(width=96, height=54, hz=3, mask_y=.82, training_stride_seconds=5,
              descriptor_grid=[6, 8], clusters=8, random_seed=372,
              member_percentile=90, margin=4., min_members=12, min_fraction=.10,
              history_seconds=9., future_seconds=1.5, stable_seconds=.5,
              pre_cut_frames=2, buffer_seconds=.2, fallback_lead=5.5,
              previous_guard_seconds=.5, end_tail_seconds=1.)


def sample_video(video, directory):
    """全场仅一次顺序解码；聚类和所有窄窗均按采样帧真实 PTS 取同一缓存。"""
    directory.mkdir(exist_ok=True, parents=True)
    spec = dict(video=str(video.resolve()), size=video.stat().st_size,
                mtime_ns=video.stat().st_mtime_ns, width=CAMERA['width'],
                height=CAMERA['height'], hz=CAMERA['hz'])
    index = directory / 'frames.json'
    binary = directory / 'frames.bgr'
    frame_bytes = spec['width'] * spec['height'] * 3
    if index.exists() and binary.exists():
        data = load(index)
        if data['source'] == spec and binary.stat().st_size == frame_bytes * len(data['pts']):
            return data['pts'], binary
    # select precedes scale; skip non-reference pictures to bound CPU at low sampling rates.
    filters = (f"select='isnan(prev_selected_t)+gt(floor(t*{spec['hz']}),floor(prev_selected_t*{spec['hz']}))',"
               f"scale={spec['width']}:{spec['height']}:flags=area,format=bgr24,showinfo")
    cmd = ['ffmpeg','-nostdin','-hide_banner','-copyts','-threads','5','-skip_frame','noref',
           '-i',str(video),'-map','0:v:0','-an','-vf',filters,'-filter_threads','1',
           '-vsync','0','-threads','1','-f','rawvideo','-y',str(binary.with_suffix('.partial'))]
    log = directory / 'decode.log'
    with log.open('w') as stream:
        subprocess.run(cmd, stderr=stream, stdout=subprocess.DEVNULL, check=True)
    with log.open() as stream:
        pts = [float(m[1]) for line in stream if (m := re.search(r'\bn:\s*\d+.*?pts_time:([\d.eE+-]+)',line))]
    partial = binary.with_suffix('.partial')
    if not pts or partial.stat().st_size != len(pts)*frame_bytes or np.any(np.diff(pts)<=0):
        raise ValueError(f'镜头缓存与源 PTS 不一致 {directory}')
    partial.replace(binary)
    save(index, dict(source=spec, pts=pts))
    return pts, binary


def serve_clock(row):
    for action in row['official_action_timeline']['actions']:
        if action['skill']=='Serve' and action['mapped_video_seconds'] is not None:
            return action['mapped_video_seconds'], 'serve_action'
    return row['official_rally_timeline']['rally_start'], 'mapped_rally_start'


def descriptor(frame):
    small = cv2.resize(frame[:int(len(frame)*CAMERA['mask_y'])],
                       tuple(CAMERA['descriptor_grid']), interpolation=cv2.INTER_AREA).astype(np.float32)
    return small.ravel()


def classify(pts, distances, threshold, window, reliable=True):
    mode = 'uncertain_camera'
    entry = None
    reason = 'unstable_or_occluded'
    if not reliable:
        reason = 'weak_template'
    elif (len(pts)<3 or pts[0]-window[0] > 2/CAMERA['hz']
          or window[1]-pts[-1] > 2/CAMERA['hz'] or np.any(np.diff(pts)>2/CAMERA['hz'])
          or pts[-1]-pts[0] < CAMERA['stable_seconds']):
        reason = 'insufficient_samples'
    else:
        main = distances <= threshold
        outside = distances > threshold+CAMERA['margin']
        if main.all():
            return 'already_main_cam', None, 'main_throughout'
        # 只接受延续到窗尾的稳定主镜头。过渡允许一帧处于双阈值之间。
        indices = np.flatnonzero(~main)
        first = int(indices[-1])+1
        if first<len(pts) and pts[-1]-pts[first]>=CAMERA['stable_seconds']:
            stop = first if outside[first-1] else first-1
            count = CAMERA['pre_cut_frames']
            if stop>=count and outside[stop-count:stop].all():
                mode,entry,reason='cut_to_main_cam',float(pts[first]),'stable_entry'
    return mode, entry, reason


class MainCamera:
    def __init__(self, video, directory):
        pts, binary = sample_video(video, directory)
        self.pts = np.asarray(pts)
        frames = np.memmap(binary,mode='r',dtype='uint8').reshape(-1,CAMERA['height'],CAMERA['width'],3)
        features = np.asarray([descriptor(frame) for frame in frames])
        grid=np.arange(pts[0],pts[-1],CAMERA['training_stride_seconds'])
        train=np.unique(self.pts.searchsorted(grid)) if len(grid) else np.array([0])
        samples = features[train]
        # 转播主机位通常在画面上部呈现看台，在中下部横跨较大宽度显示场地。
        # 选择反复出现、空间布局稳定且符合这一构图的簇，避免把静止片头选为主机位。
        cv2.setRNGSeed(CAMERA['random_seed'])
        k=min(CAMERA['clusters'],len(samples))
        if k==1:
            labels=np.zeros(len(samples),dtype=int)
            centers=samples[:1]
        else:
            criteria=(cv2.TERM_CRITERIA_EPS+cv2.TERM_CRITERIA_MAX_ITER,60,.2)
            _,labels,centers=cv2.kmeans(samples,k,None,criteria,4,cv2.KMEANS_PP_CENTERS)
            labels=labels.ravel()
        candidates=[]
        for i in range(k):
            mask=labels==i
            positions=train[mask]
            candidate=np.median(frames[positions],axis=0).astype(np.uint8)
            gray=cv2.cvtColor(candidate,cv2.COLOR_BGR2GRAY).astype(float)
            contrast=float(np.percentile(gray[26:42].mean(0)-gray[:15].mean(0),25))
            spread=float(np.median(np.abs(samples[mask]-centers[i]).mean(axis=1)))
            score=len(positions)*max(0.,contrast)/(1.+spread)
            candidates.append((score,positions,candidate))
        score,members,template=max(candidates,key=lambda v:v[0])
        self.distance=np.abs(features-descriptor(template)).mean(axis=1)
        self.threshold=float(np.percentile(self.distance[members],CAMERA['member_percentile']))
        self.reliable=bool(score>0 and len(members)>=max(CAMERA['min_members'],len(train)*CAMERA['min_fraction']))
        preview=template.copy()
        preview[int(len(template)*CAMERA['mask_y']):]=0
        if not cv2.imwrite(str(directory/'template.png'),cv2.resize(preview,(480,270))):
            raise OSError('机位模板写入失败')
        self.summary=dict(training_frames=len(train), members=len(members),threshold=self.threshold,
                          reliable=self.reliable,selected_cluster_score=score,member_fraction=len(members)/len(train),sets={})
        self.directory=directory

    def refine(self, rally, window):
        lo=self.pts.searchsorted(window[0],side='left')
        hi=self.pts.searchsorted(window[1],side='right')
        pts=self.pts[lo:hi]
        dist=self.distance[lo:hi]
        mode,entry,reason=classify(pts,dist,self.threshold,window,self.reliable)
        return dict(signal='main_camera',mode=mode,main_cam_entry=entry,reason=reason,
                    window=window,threshold=self.threshold,
                    samples=[[float(t),round(float(d),3)] for t,d in zip(pts,dist)])

    def describe_sets(self, aligned):
        for number in sorted({r['set'] for r in aligned}):
            centers=[serve_clock(r)[0] for r in aligned if r['set']==number]
            centers=[t for t in centers if t is not None]
            if not centers:
                continue
            lo,hi=self.pts.searchsorted([min(centers),max(centers)])
            dist=self.distance[lo:hi]
            main=dist[dist<=self.threshold]
            self.summary['sets'][number]=dict(samples=len(dist),main_fraction=len(main)/max(1,len(dist)),
                    main_distance_median=float(np.median(main)) if len(main) else None)
        save(self.directory/'model.json',self.summary)


def boundary(row, side, default):
    video=row['video_pts'] or {}
    bracket=video.get('bracket')
    if bracket:
        return bracket[side], 'bracket_'+side
    if video.get('first') is not None:
        return video['first'], 'first_observation'
    end=row['official_rally_timeline']['rally_end']
    return (end,'mapped_rally_end') if end is not None else (default,'video_limit')


def recommend(camera, row, previous, duration):
    left,left_source=boundary(previous,'hi',0) if previous else (0,'video_start')
    right,right_source=boundary(row,'lo',duration)
    change,_=boundary(row,'hi',duration)
    t,source=serve_clock(row)
    lo=max(0,left,t-CAMERA['history_seconds']) if t is not None else left
    hi=min(duration,right,t+CAMERA['future_seconds']) if t is not None else left
    signal=camera.refine(row,[lo,hi])
    end=min(duration,change+CAMERA['end_tail_seconds'])
    # 相互矛盾的边界保留原因；不可安全成片时用 null 表示。
    fallback=None
    if t is not None and left < min(right,end):
        candidate=min(right,max(left+CAMERA['previous_guard_seconds'],t-CAMERA['fallback_lead']))
        if candidate<end:
            fallback=candidate
    if t is None or fallback is None or hi<lo:
        signal.update(mode='uncertain_camera',main_cam_entry=None,reason='unavailable_or_conflicting_bounds')
    entry=signal['main_cam_entry']
    start=max(left,entry-CAMERA['buffer_seconds']) if entry is not None else fallback
    row['refinements']=[s for s in row.get('refinements',[]) if s.get('signal')!='main_camera']+[signal]
    row['recommended_clip']=dict(start=start,end=end if start is not None else None,
            mode=signal['mode'],main_cam_entry=entry,fallback_start=fallback,serve_pred=t,
            prediction_source=source,previous_guard=left,previous_guard_source=left_source,
            current_guard=right,current_guard_source=right_source,reason=signal['reason'])


def refine_products(video, output, duration):
    rows=load(output/'aligned_rallies.json')
    camera=MainCamera(video,output/'camera')
    previous=None
    for row in rows:
        recommend(camera,row,previous,duration)
        previous=row
    camera.describe_sets(rows)
    save(output/'aligned_rallies.json',rows)
    windows=load(output/'action_windows.json')
    windows['refinement_hooks']=True
    save(output/'action_windows.json',windows)
