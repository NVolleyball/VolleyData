"""只读评测入口。在独立对齐结束后，按回合号和官方队序比对先导归档。"""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from vis_sampling import load, save
from vis_clocks import metrics


def distribution(vals):
    if not vals:
        return {'n':0}
    return dict(n=len(vals),median=float(np.median(vals)),p90=float(np.percentile(vals,90)),
                mean=float(np.mean(vals)),maximum=float(max(vals)))


def anchor_stats(rows):
    errors=[r['error'] for r in rows if r.get('error') is not None]
    return dict(distribution=distribution(errors),total=len(rows),
                hits={str(w):sum(e<=w for e in errors) for w in [2,3,5]})


def gt_stats(rows):
    both=[r for r in rows if r['iou'] is not None]
    return dict(total=len(rows),same_score=sum(r['same_score'] for r in rows),
                gt_intervals=sum(r['gt'] is not None for r in rows),
                paired=len(both),overlap=sum(r['overlap'] for r in both),
                identical=sum(r['gt']==r['pred'] for r in both),
                midpoint_abs=distribution([r['midpoint_abs'] for r in both]),
                iou=distribution([r['iou'] for r in both]))


def compare(rows,gt,visible):
    predicted={r['rally']:r for r in rows}
    pairs,serves,contacts=[],[],[]
    for g in gt:
        no=g['rally']
        r=predicted[no]
        v=g['video_pts']
        display=visible.get(no)
        same=bool(display and display['points']==g['score_after'] and display['set']==g['set'] and
                  r['score_before']==g['score_before'])
        change=next(iter(v['score_changes']),None)
        bracket=(r['video_pts'] or {}).get('bracket')
        row=dict(match=g['match'],rally=no,same_score=same,gt=[change['lo'],change['hi']] if change else None,
                 pred=[bracket['lo'],bracket['hi']] if bracket else None,midpoint_abs=None,iou=None,overlap=None,
                 source=change['source'] if change else None)
        if change and bracket:
            a,b=row['gt']
            c,d=row['pred']
            row.update(midpoint_abs=abs(a+b-c-d)/2,overlap=same and max(a,c)<=min(b,d),
                       iou=max(0,min(b,d)-max(a,c))/max(b-a,d-c,max(b,d)-min(a,c),1e-9))
        pairs.append(row)
        actions={a['ordinal']:a for a in r['official_action_timeline']['actions']}
        def error(anchor,ordinal):
            t=actions[ordinal]['mapped_video_seconds']
            return abs(t-(anchor['lo']+anchor['hi'])/2) if t is not None else None
        if v['serve']:
            serves.append(dict(match=g['match'],rally=no,error=error(v['serve'],1)))
        if v['contacts']:
            for a in v['contacts']['actions']:
                contacts.append(dict(match=g['match'],rally=no,ordinal=a['ordinal'],skill=a['skill'],
                                     status=a['status'],usable=a['usable'],
                                     error=error(a,a['ordinal']) if a['usable'] else None))
    return pairs,serves,contacts


def evaluate(p,archive):
    plan=load(p/'plan.json')
    results=dict(protocol=plan['protocol'],matches={})
    pairs,serves,contacts=[],[],[]
    old={str(r['match']):r for r in load(archive/'mapping/results.json')}
    for group,bvids in plan['inputs'].items():
        for bvid in bvids:
            root=p/bvid
            rows=load(root/'aligned_rallies.json')
            s=load(root/'official/summary.json')
            meta=s['match']
            mid=meta['No']
            queue=load(root/'review_queue.json')
            info=dict(bvid=bvid,group=group,teams=[meta['TeamACode'],meta['TeamBCode']],date=meta['DateLocal'],
                      result=meta['MatchResultText'],sets=[r['score'] for r in s['sets']],
                      total=len(rows),actions=s['actions'],observed=sum(r['video_pts'] is not None for r in rows),
                      brackets=sum(bool((r['video_pts'] or {}).get('bracket')) for r in rows),
                      usable=sum(r['usable'] for r in rows),queue=len(queue),queue_counts=dict(Counter(a['kind'] for a in queue)),
                      clocks=load(root/'clock_models.json'),diagnostics=load(root/'clock_diagnostics.json'))
            if group=='development':
                gt=load(archive/'mapping'/(mid+'_aligned_rallies.json'))
                assert len(gt)==len(rows)
                states=load(root/'states.json')
                visible={}
                for o in load(root/'observations.json'):
                    if o.get('state') is not None:
                        state=states[o['state']]
                        visible[state['rally']]=dict(points=o['points'],set=state['set'])
                comp,sv,ct=compare(rows,gt,visible)
                old_test=[r for r in load(archive/'mapping'/(mid+'_transitions.json'))
                          if r['usable'] and not r['rally']%5]
                info['archived_holdout']={}
                for clock,model in info['clocks'].items():
                    name=model['selected']
                    old_key=clock+'/'+str(name)
                    archived=old[mid]['models'].get(old_key)
                    info['archived_holdout'][clock]=dict(
                        current=metrics(old_test,model['parameters'],clock),
                        historical=archived['test'] if archived else None,model=name)
                info.update(gt=gt_stats(comp),old_observed=old[mid]['score_after_observed'],
                            audited_gaps=gt_stats([r for r in comp if r['source']=='vis_mapping_audit_v1']),
                            serves=anchor_stats(sv))
                pairs+=comp
                serves+=sv
                contacts+=ct
            results['matches'][mid]=info
    results.update(gt=gt_stats(pairs),audited_gaps=gt_stats([r for r in pairs if r['source']=='vis_mapping_audit_v1']),
                   serves=anchor_stats(serves),contacts_clear=anchor_stats([c for c in contacts if c['usable']]),
                   contacts_nonserve=anchor_stats([c for c in contacts if c['usable'] and c['skill']!='Serve']),
                   excluded_contact_actions=[c for c in contacts if not c['usable']],
                   contact_by_rally={f"{mid}/{no}":anchor_stats([c for c in contacts if c['match']==mid and c['rally']==no and c['usable']])
                                     for mid,no in sorted({(c['match'],c['rally']) for c in contacts})})
    save(p/'gt_comparison.json',dict(rallies=pairs,serves=serves,contacts=contacts))
    save(p/'results.json',results)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment',type=Path,required=True)
    parser.add_argument('--archive',type=Path,required=True)
    args=parser.parse_args()
    evaluate(args.experiment,args.archive)
