"""为冻结的两场 VNL 整场实验生成官方逐分对照报告。"""
import argparse
import json
from pathlib import Path
import shutil


def build(exp):
    plan = json.loads((exp/'plan.json').read_text())
    source = Path(plan['reference_source'])
    review = exp/'review'; review.mkdir(exist_ok=True)
    reference = exp/'reference'; reference.mkdir(exist_ok=True)
    data = {'matches': [], 'reference_approval': json.loads((source/'review/approval.json').read_text()),
            'review_policy': plan['review_policy']}
    for m in plan['matches']:
        mid = m['id']; out = exp/'outputs'/mid
        summary = json.loads((out/'summary.json').read_text())
        assert summary['status'] == 'complete'
        predictions = json.loads((out/'rallies.json').read_text())
        uncertain = json.loads((out/'hitl.json').read_text())
        f = f'{mid}_aligned_rallies.json'
        if not (reference/f).exists():
            shutil.copyfile(source/'mapping'/f, reference/f)
        raw = json.loads((reference/f).read_text())
        official = []
        for r in raw:
            t = r['official_rally_timeline']
            actions = r['official_action_timeline']['actions']
            serves = [a for a in actions if a['skill'] == 'Serve']
            start, end = t['mapped_start_seconds'], t['mapped_end_seconds']
            official.append({'id': r['rally'], 'set': r['set'], 'before': r['score_before'], 'after': r['score_after'],
                             'start': start, 'end': end, 'serve': serves[0]['mapped_video_seconds'] if serves else None,
                             'visual_serve': r['video_pts']['serve'], 'score_changes': r['video_pts']['score_changes'],
                             'anomalies': r['anomalies'],
                             'overlap_predictions': [i for i,p in enumerate(predictions) if min(end,p['end']) > max(start,p['start'])]})
        for rows in [predictions, uncertain]:
            for i,p in enumerate(rows):
                assert 0 <= p['start'] < p['end'] <= m['duration'] + .2
                p['id'] = i
                p['overlap_official'] = [r['id'] for r in official if min(r['end'],p['end']) > max(r['start'],p['start'])]
        # 原始 5 fps 概率留在 NPZ；页面仅抽取 1 fps 供浏览，不影响判定。
        import numpy as np
        with np.load(out/'timeline.npz') as timeline:
            curve = [[round(float(t),2), round(float(p),4), round(float(b),4)]
                     for t,p,b in zip(timeline['t'][::5],timeline['p'][::5],timeline['ball_conf'][::5])]
        data['matches'].append({**m, 'summary': summary, 'official': official, 'predictions': predictions,
                                'uncertain': uncertain, 'curve': curve,
                                'whistles': json.loads((out/'whistles.json').read_text())['centers']})
    (review/'data.json').write_text(json.dumps(data,ensure_ascii=False,separators=(',',':'))+'\n')
    summary = {'status': 'complete', 'quality_approved': False,
               'matches': [dict(m['summary'], official_rallies=len(m['official'])) for m in data['matches']],
               'reference_approval': data['reference_approval'], 'review_policy': plan['review_policy']}
    (exp/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
    runtime = Path(__file__).parent
    for suffix in ['html','css','js']:
        shutil.copyfile(runtime/f'volleylitics_vnl_review.{suffix}', review/('index.html' if suffix=='html' else f'review.{suffix}'))
    shutil.copyfile(runtime.parents[1]/'review_tools/client.js',review/'review-client.js')
    if not (review/'approval.json').exists():
        (review/'approval.json').write_text(json.dumps({'status':'pending','note':'','items':{},'human_approved':False},ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(summary,ensure_ascii=False,indent=2))


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--experiment',type=Path,required=True)
    build(p.parse_args().experiment.resolve())
