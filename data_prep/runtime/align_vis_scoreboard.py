#!/usr/bin/env python3
"""按队名、局数、比分单调关联官方回合，再独立比较两种时钟映射。"""
import argparse
from collections import Counter
import json
from pathlib import Path
import numpy as np


def fit(rows, clock, model):
    x=np.array([r[clock] for r in rows]);y=np.array([(r['lo']+r['hi'])/2 for r in rows]);sets=np.array([r['set'] for r in rows])
    if model=='constant':return {'slope':1.,'offset':float(np.median(y-x))}
    if model=='per_set_constant':return {'slope':1.,'offset_by_set':{str(s):float(np.median((y-x)[sets==s])) for s in sorted(set(sets))}}
    design=np.stack([x,np.ones(len(x))],axis=1);beta=np.array([1.,np.median(y-x)])
    for _ in range(20):
        residual=y-design@beta;scale=max(.5,1.4826*np.median(abs(residual-np.median(residual))))
        w=np.minimum(1.,1.345*scale/np.maximum(abs(residual),1e-9));beta=np.linalg.lstsq(design*np.sqrt(w[:,None]),y*np.sqrt(w),rcond=None)[0]
    return {'slope':float(beta[0]),'offset':float(beta[1])}


def predict(params,r,clock):
    return params['slope']*r[clock]+(params['offset_by_set'][str(r['set'])] if 'offset_by_set' in params else params['offset'])


def metrics(rows,params,clock):
    if not rows:return {'n':0}
    err=np.array([predict(params,r,clock)-(r['lo']+r['hi'])/2 for r in rows]);distance=np.array([max(r['lo']-predict(params,r,clock),predict(params,r,clock)-r['hi'],0) for r in rows])
    return {'n':len(rows),'interval_distance_mae':float(distance.mean()),'midpoint_abs_median':float(np.median(abs(err))),'midpoint_abs_p90':float(np.percentile(abs(err),90)),'interval_hit_rate':float((distance==0).mean())}


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--experiment',type=Path,required=True);args=parser.parse_args();p=args.experiment
    obs=json.loads((p/'scoreboards/observations.json').read_text());protocol=json.loads((p/'protocol.json').read_text());reports=[]
    out=p/'mapping';out.mkdir(exist_ok=True)
    for mid,A,B in [('16121','USA','JPN'),('18949','JPN','CAN')]:
        rallies=json.loads((p/'derived'/mid/'rallies.json').read_text());byid={r['rally']:r for r in rallies}
        lookup={(r['set'],*r['score_after']):r['rally'] for r in rallies}
        for s in set(r['set'] for r in rallies):lookup[s,0,0]=min(r['rally'] for r in rallies if r['set']==s)-1
        mapped=[];rejected=[];last=-1
        for o in [r for r in obs if r['match']==mid]:
            row=dict(o)
            if not o['valid']:row['reason']='visual_reader_uncertain';rejected.append(row);continue
            if {o['left_team'],o['right_team']}!={A,B}:row['reason']='team_mismatch';rejected.append(row);continue
            scores=[o[s+'_points'] for t in [A,B] for s in ['left','right'] if o[s+'_team']==t]
            sets=o['left_sets']+o['right_sets'];keys=[(sets+1,*scores)]
            if max(scores)>=25 and abs(scores[0]-scores[1])>=2:keys.append((sets,*scores))
            candidates=[(k,lookup[k]) for k in keys if k in lookup]
            candidates=[(k,v) for k,v in candidates if v>=last]
            if not candidates:row['reason']='score_not_in_monotone_sequence';rejected.append(row);continue
            k,no=candidates[0];last=no;row.update(set=k[0],rally_after=no,score_A_B=scores);mapped.append(row)
        # 相邻有效观测必须对应同局相邻比分，才形成计分变化区间。
        transitions=[]
        for prev,cur in zip(mapped,mapped[1:]):
            no=cur['rally_after']
            if no!=prev['rally_after']+1 or cur['set']!=prev['set'] or no not in byid:continue
            r=byid[no]
            if prev['score_A_B']!=r['score_before'] or cur['score_A_B']!=r['score_after']:continue
            transitions.append({'match':mid,'rally':no,'set':r['set'],'lo':prev['video_seconds'],'hi':cur['video_seconds'],
                                'last_action':max(a['time_ms'] for a in r['actions'])/1000,'rally_end':int(r['raw']['EndTimeOffset'])/1000,
                                'before_frame':prev['frame'],'after_frame':cur['frame'],
                                'usable':cur['video_seconds']-prev['video_seconds']<=protocol['max_transition_bracket_seconds'],
                                'split':'test' if no%5==0 else 'train'})
        used=[r for r in transitions if r['usable']];train=[r for r in used if r['split']=='train'];test=[r for r in used if r['split']=='test'];models={}
        for clock in protocol['separate_clocks']:
            for model in protocol['models']:
                params=fit(train,clock,model);models[clock+'/'+model]={'parameters':params,'test':metrics(test,params,clock),'train':metrics(train,params,clock)}
        covered={o['rally_after'] for o in mapped if o['rally_after']>0 and o['score_A_B']==byid[o['rally_after']]['score_after'] and o['set']==byid[o['rally_after']]['set']}
        result={'match':mid,'protocol':protocol['id'],'total_rallies':len(rallies),'score_after_observed':len(covered),
                'unobserved_rallies':[r['rally'] for r in rallies if r['rally'] not in covered],'matched_frames':len(mapped),'rejected_frames':len(rejected),
                'rejection_reasons':dict(Counter(r['reason'] for r in rejected)),'transitions':len(transitions),'usable_transitions':len(used),'models':models}
        (out/f'{mid}_observations.json').write_text(json.dumps({'matched':mapped,'rejected':rejected},ensure_ascii=False,indent=2))
        (out/f'{mid}_transitions.json').write_text(json.dumps(transitions,indent=2));reports.append(result);print(json.dumps(result,ensure_ascii=False))
    (out/'results.json').write_text(json.dumps(reports,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
