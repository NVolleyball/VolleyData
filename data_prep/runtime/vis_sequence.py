"""VIS 单调隐状态路径、观测区间与自适应窗口。分数始终采用官方队序。"""
from itertools import groupby

import numpy as np


def skeleton(rallies):
    states = []
    sets = [0,0]
    for s, group in groupby(rallies, key=lambda r:r['set']):
        rows = list(group)
        states.append(dict(set=s,rally=None,points=[0,0],legal_sets=[sets.copy()]))
        for row in rows:
            states.append(dict(set=s,rally=row['rally'],points=row['score_after'],legal_sets=[sets.copy()]))
        final = rows[-1]['score_after']
        sets[int(final[1]>final[0])] += 1
        states[-1]['legal_sets'].append(sets.copy())
    return states


def match_path(states, observations):
    # 列为迄今最后一次观测到的官方状态（第 0 列为开场前）。
    # 离群分支可保持任一列。前缀最大值把所有允许的前驱压缩成线性复杂度。
    lookup = {}
    for i, state in enumerate(states,1):
        for sets in state['legal_sets']:
            lookup.setdefault((*sets,*state['points']),[]).append(i)
    n = len(states)+1
    score = np.full(n,-np.inf)
    score[0]=0
    history=[]
    coords=np.arange(n)
    last_pts=None
    for o in observations:
        if o['status']!='read':
            continue
        dt=0 if last_pts is None else o['pts']-last_pts
        penalty=.35 if dt<25 else .12
        last_pts=o['pts']
        prev = np.arange(n)
        matched=set()
        updated=score.copy()
        for i in lookup.get((*o['sets'],*o['points']),[]):
            values=score[:i+1]-penalty*np.maximum(0,i-coords[:i+1]-1)
            j=int(values.argmax())
            reward=2*o['quality'] if o['quality']>=.65 else .3
            if values[j]+reward>updated[i]:
                updated[i]=values[j]+reward
                prev[i]=j
                matched.add(i)
        score=updated
        history.append((o,prev,matched))
    col=int(score.argmax())
    for o,prev,matched in reversed(history):
        o['state']=col-1 if col in matched else None
        col=int(prev[col])
    return observations


def summarize(states, observations):
    groups={}
    for o in observations:
        if o.get('state') is not None:
            groups.setdefault(o['state'],[]).append(o)
    changes={}
    for i, group in groups.items():
        state=states[i]
        if state['rally'] is None:
            continue
        bracket=None
        if i-1 in groups:
            before,after=groups[i-1][-1],group[0]
            bracket=dict(lo=before['pts'],hi=after['pts'],images=[before['frame'],after['frame']],
                         quality=min(before['quality'],after['quality']))
        changes[state['rally']]=dict(first=group[0]['pts'],last=group[-1]['pts'],bracket=bracket)
    return groups,changes


def anomalies(states, observations):
    incidents=[]
    candidates=[]
    before=None
    run=[]
    def finish(after):
        if not run:
            return
        first,last=run[0],run[-1]
        context=[o for o in (before,first,last,after) if o]
        points=first.get('points')
        official=states[after['state']] if after else {}
        prev=states[before['state']] if before else {}
        persistent=len(run)>=2 and last['pts']-first['pts']>=.45 and min(o.get('quality',0) for o in run)>=.72
        correction=(persistent and points and prev.get('set')==official.get('set') and
                    official.get('points') and any(x>y for x,y in zip(points,official['points'])))
        incidents.append(dict(kind='possible_score_correction' if correction else
                              ('non_official' if points else 'low_confidence'),
                              rally=official.get('rally') or prev.get('rally'),display=points,
                              lo=first['pts'],hi=last['pts'],frames=len(run),before=prev,after=official,
                              evidence=[{'pts':o['pts'],'frame':o['frame']} for o in context]))
        if (incidents[-1]['kind']=='low_confidence' and last['pts']-first['pts']<.5
                and before and after and after['pts']-before['pts']<=8
                and min(before['quality'],after['quality'])>=.72
                and prev['set']==official['set'] and after['state']-before['state'] in (0,1)):
            candidates.append((incidents[-1], before['pts'], after['pts']))
        run.clear()
    following=[None]*len(observations)
    next_match=None
    for i in range(len(observations)-1,-1,-1):
        if observations[i].get('state') is not None:
            next_match=observations[i]
        following[i]=next_match
    for i,o in enumerate(observations):
        if o.get('state') is not None:
            finish(o)
            before=o
        elif o['status']=='read' or (o['status']=='uncertain' and
              all(o['fields'].get(s+'_team') for s in ('left','right'))):
            if run and (run[0].get('points')!=o.get('points') or o['pts']-run[-1]['pts']>45):
                finish(following[i])
            run.append(o)
    finish(None)
    conflicts=[a for a in incidents if a['kind'] in ('possible_score_correction','non_official')]
    for incident, left, right in candidates:
        if not any(a['hi']>=left and a['lo']<=right for a in conflicts):
            incident['kind']='transient_animation'
    return incidents


def windows(states, observations, duration, wide=8):
    groups,_=summarize(states,observations)
    anchors=sorted(groups)
    spans=[]
    def add(a,b):
        spans.append([max(0,int(np.floor(a))-2), min(duration,int(np.ceil(b))+2)])
    for i,j in zip(anchors, anchors[1:]):
        a,b=groups[i][-1]['pts'],groups[j][0]['pts']
        if j>i+1 or b-a>wide or len(states[j]['legal_sets'])>1:
            add(a,b)
    # 从局末倒数三分的可靠画面扫到下一局初次显示，含全场尾段。
    for end,s in enumerate(states):
        if len(s['legal_sets'])==1:
            continue
        left=next((k for k in reversed(anchors) if k<=end-3),None)
        right=next((k for k in anchors if k>end),None)
        add(groups[left][-1]['pts'] if left is not None else 0,
            groups[right][0]['pts'] if right is not None else duration)
    if anchors and anchors[0]>0:
        add(0,groups[anchors[0]][0]['pts'])
    for incident in anomalies(states,observations):
        times=[e['pts'] for e in incident['evidence']]
        add(min(times),max(times))
    merged=[]
    for lo,hi in sorted(spans):
        if hi<=lo:
            continue
        if merged and lo<=merged[-1][1]+2:
            merged[-1][1]=max(hi,merged[-1][1])
        else:
            merged.append([lo,hi])
    return merged
