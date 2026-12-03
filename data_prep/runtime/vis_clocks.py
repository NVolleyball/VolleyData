"""独立官方时钟。选型、断点和偏移均只由训练回合估计。"""
import numpy as np
from align_vis_scoreboard import fit as baseline_fit


def predict(params,row,clock):
    if not params or row.get(clock) is None:
        return None
    offset=params['offset']
    if 'offset_by_set' in params:
        offset=params['offset_by_set'].get(str(row['set']),offset)
    for segment in params.get('segments',[]):
        if row['rally']>=segment['first_rally']:
            offset=segment['offset']
    return params['slope']*row[clock]+offset


def metrics(rows,params,clock):
    if not rows or params is None:
        return {'n':0}
    p=np.array([predict(params,r,clock) for r in rows])
    lo=np.array([r['lo'] for r in rows])
    hi=np.array([r['hi'] for r in rows])
    distance=np.maximum(0,np.maximum(lo-p,p-hi))
    err=abs(p-(lo+hi)/2)
    return dict(n=len(rows),interval_distance_mae=float(distance.mean()),midpoint_mae=float(err.mean()),
                midpoint_abs_median=float(np.median(err)),midpoint_abs_p90=float(np.percentile(err,90)),
                interval_hit_rate=float(np.mean(distance==0)))


def segments(rows,clock,minimum=12):
    delta=np.array([(r['lo']+r['hi'])/2-r[clock] for r in rows])
    def split(a,b):
        base=delta[a:b]
        offset=float(np.median(base))
        candidates=[]
        for i in range(a+minimum,b-minimum+1):
            left,right=delta[a:i],delta[i:b]
            l,r=np.median(left),np.median(right)
            if abs(r-l)>=2:
                candidates.append((abs(left-l).sum()+abs(right-r).sum(),i))
        if candidates:
            error,i=min(candidates)
            if (abs(base-offset).sum()-error)/len(base)>.35:
                return split(a,i)+split(i,b)
        return [dict(first_rally=rows[a]['rally'],offset=offset)]
    return split(0,len(rows))


def select(rows,clock):
    rows=sorted((r for r in rows if r.get(clock) is not None),key=lambda r:r['rally'])
    train=[r for r in rows if r['rally']%5]
    test=[r for r in rows if not r['rally']%5]
    candidates={}
    if train:
        candidates['constant']=baseline_fit(train,clock,'constant')
    if len(train)>=24:
        candidates['affine']=baseline_fit(train,clock,'affine')
        sets={r['set'] for r in train}
        if len(sets)>1 and all(sum(r['set']==s for r in train)>=8 for s in sets):
            candidates['per_set_constant']=dict(candidates['constant'],**{
                'offset_by_set':baseline_fit(train,clock,'per_set_constant')['offset_by_set']})
        pieces=segments(train,clock)
        if len(pieces)>1:
            candidates['piecewise_constant']=dict(candidates['constant'],segments=pieces)
    scores={name:metrics(train,p,clock) for name,p in candidates.items()}
    chosen=None
    if candidates:
        chosen='constant'
        for name in candidates:
            baseline=scores[chosen]['midpoint_mae']
            gain=baseline-scores[name]['midpoint_mae']
            if gain>max(.25,.12*baseline):
                chosen=name
    params=candidates.get(chosen)
    return dict(selected=chosen,parameters=params,train_rallies=[r['rally'] for r in train],
                test_rallies=[r['rally'] for r in test],training_candidates=scores,
                test=metrics(test,params,clock))


def diagnostics(rows,models):
    rows=[r for r in rows if r['rally']%5 and None not in (r['last_action'],r['rally_end'])]
    def describe(block):
        mid=np.array([(r['lo']+r['hi'])/2 for r in block])
        end=np.array([r['rally_end'] for r in block])
        action=np.array([r['last_action'] for r in block])
        return dict(n=len(block),rally_offset=float(np.median(mid-end)),
                    action_offset=float(np.median(mid-action)),internal=float(np.median(end-action)))
    def compare(left,right):
        dr,da,di=[right[k]-left[k] for k in ('rally_offset','action_offset','internal')]
        cause='stable'
        if abs(di)>=2 and abs(dr)<1.8 and abs(da-di)<1.8:
            cause='official_action_clock_shift'
        elif abs(di)>=2 and abs(da)<1.8 and abs(dr+di)<1.8:
            cause='official_rally_clock_shift'
        elif abs(di)<1.8 and min(abs(dr),abs(da))>=2 and dr*da>0:
            cause='possible_video_edit'
        elif max(abs(dr),abs(da),abs(di))>=2:
            cause='uncertain'
        return dict(cause=cause,rally_delta=dr,action_delta=da,internal_delta=di)
    by_set={s:describe([r for r in rows if r['set']==s]) for s in sorted({r['set'] for r in rows})}
    boundaries=[]
    for a,b in zip(by_set,list(by_set)[1:]):
        if min(by_set[a]['n'],by_set[b]['n'])>=5:
            boundaries.append(dict(set=b,**compare(by_set[a],by_set[b])))
    cuts=set()
    for clock,model in models.items():
        cuts.update(s['first_rally'] for s in (model['parameters'] or {}).get('segments',[])[1:])
    for cut in sorted(cuts):
        left=[r for r in rows if r['rally']<cut][-12:]
        right=[r for r in rows if r['rally']>=cut][:12]
        if min(len(left),len(right))>=6:
            boundaries.append(dict(rally=cut,**compare(describe(left),describe(right))))
    return dict(by_set=by_set,boundaries=boundaries,split='train')
