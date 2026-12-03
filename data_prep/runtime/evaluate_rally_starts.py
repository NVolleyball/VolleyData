"""独立只读评测。核对旧队列的多重集合与三时间线，并用视觉夹帧中点评估提前量。"""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np
from evaluate_programmatic_vis import evaluate
from vis_sampling import load, save


def quantiles(values):
    if not values:
        return {}
    return dict(zip(('min','p10','median','p90','max'),map(float,np.percentile(values,[0,10,50,90,100]))))


def lead_stats(values):
    valid=[v for v in values if v is not None]
    covered=sum(v>=0 for v in valid)
    ideal=sum(.5<=v<=6.5 for v in valid)
    return dict(total=len(values),available=len(valid),covered=covered,ideal=ideal,
                coverage=covered/len(values),ideal_fraction=ideal/len(values),**quantiles(valid))


def signature(row):
    return json.dumps(row,sort_keys=True)


def evaluate_starts(root,gt,baseline):
    evaluate(root,gt)
    result=load(root/'results.json')
    matches={}
    anchors=[]
    for mid,summary in result['matches'].items():
        bvid=summary['bvid']
        path=root/bvid
        aligned=load(path/'aligned_rallies.json')
        previous=load(baseline/bvid/'aligned_rallies.json')
        assert len(aligned)==len(previous)
        for old,row in zip(previous,aligned):
            assert all(row[k]==v for k,v in old.items() if k!='refinements')
            clip=row['recommended_clip']
            assert clip['start'] is None or clip['previous_guard']<=clip['start']<=clip['current_guard'] and clip['start']<clip['end']
        queue=load(path/'review_queue.json')
        older=load(baseline/bvid/'review_queue.json')
        transient=load(path/'anomalies.json')['transient_segments']
        assert Counter(map(signature,older))==Counter(map(signature,queue+[dict(q,kind='low_confidence') for q in transient]))
        modes=Counter(r['recommended_clip']['mode'] for r in aligned)
        matches[mid]=dict(total=len(aligned),old_queue=len(older),queue=len(queue),transients=len(transient),
                          camera_modes=dict(modes),mode_fraction={k:v/len(aligned) for k,v in modes.items()},
                          reasons=dict(Counter(r['recommended_clip']['reason'] for r in aligned)),
                          preserved_queue=True,original_timelines_equal=True)
        if summary['group']=='development':
            for row,ref in zip(aligned,load(gt/'mapping'/(mid+'_aligned_rallies.json'))):
                anchor=ref['video_pts']['serve']
                if anchor:
                    t=(anchor['lo']+anchor['hi'])/2
                    clip=row['recommended_clip']
                    assert row['rally']==ref['rally']
                    old=clip['serve_pred']
                    new=clip['start']
                    anchors.append(dict(match=mid,rally=row['rally'],visual_interval=[anchor['lo'],anchor['hi']],
                           true_serve=t,old_serve_pred=old,recommended_start=new,
                           old_lead=t-old if old is not None else None,new_lead=t-new if new is not None else None,
                           mode=clip['mode']))
    required={'18949':73,'16121':22,'16058':57,'16146':91}
    for mid,no in required.items():
        path=root/result['matches'][mid]['bvid']
        old=load(baseline/path.name/'review_queue.json')
        kept=load(path/'review_queue.json')
        matches[mid]['protected']=dict(rally=no,kinds=[q['kind'] for q in kept if q['rally']==no])
        assert all(q in kept for q in old if q['rally']==no) and matches[mid]['protected']['kinds']
    def sum_group(group,key):
        return sum(m[key] for m in result['matches'].values() if m['group']==group)
    assert (sum_group('development','observed'),sum_group('development','total'))==(323,323)
    assert (sum_group('blind','observed'),sum_group('blind','total'))==(348,349)
    assert result['gt']['overlap']==result['gt']['gt_intervals']==319
    assert result['audited_gaps']['overlap']==result['audited_gaps']['total']==8 and len(anchors)==21
    late={mid:quantiles([-r['old_lead'] for r in anchors if r['match']==mid]) for mid in sorted({r['match'] for r in anchors})}
    report=dict(protocol=result['protocol'],matches=matches,anchors=anchors,
                old=lead_stats([r['old_lead'] for r in anchors]),recommended=lead_stats([r['new_lead'] for r in anchors]),
                pred_late_seconds_by_match=late)
    save(root/'start_evaluation.json',report)
    whistle=root/'whistle_diagnostics.json'
    if whistle.exists():
        data=load(whistle)
        data['visual_anchor_pred_late_seconds']=late
        save(whistle,data)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ['experiment','gt','baseline']:
        p.add_argument('--'+name,required=True,type=Path)
    a=p.parse_args()
    evaluate_starts(a.experiment,a.gt,a.baseline)
