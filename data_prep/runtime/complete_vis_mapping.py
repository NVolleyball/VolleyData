#!/usr/bin/env python3
"""复用冻结比分评测与独立视觉标注，生成三时间轴映射及解释性诊断。"""
import argparse
import json
import os
import shutil
from collections import Counter
from pathlib import Path

import numpy as np
from align_vis_scoreboard import fit, predict, metrics


def read(path):
    return json.loads(path.read_text())


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def distribution(values):
    return dict(n=len(values), **{k: float(np.percentile(values, q))
                                 for k, q in [('p10', 10), ('median', 50), ('p90', 90)]})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment', required=True, type=Path)
    p = parser.parse_args().experiment.resolve()
    out = p / 'mapping'
    baseline = read(out / 'results.json')  # 本程序绝不写原 v1 观测、拟合或协议。
    anchors = read(out / 'serve_anchors.json')
    contacts = read(out / 'contact_anchors.json')
    gaps = read(out / 'gap_audit.json')
    rejected = read(out / 'rejected_frame_audit.json')
    plan = read(p / 'plan.json')
    served, diagnostics, matches, anomalies = [], [], [], []
    for base, source in zip(baseline, plan['matches']):
        mid = base['match']
        rallies = read(p / 'derived' / mid / 'rallies.json')
        source_warnings = read(p / 'derived' / mid / 'summary.json')['lineup_warnings']
        trans = read(out / (mid + '_transitions.json'))
        observations = read(out / (mid + '_observations.json'))
        rows = [a for a in anchors if a['match'] == mid]
        train = [r for r in rows if r['split'] == 'train']
        test = [r for r in rows if r['split'] == 'test']
        models = {}
        for clock in ['first_action', 'rally_start']:
            for model in ['constant', 'affine', 'per_set_constant']:
                params = fit(train, clock, model)
                models[clock + '/' + model] = dict(parameters=params, train=metrics(train, params, clock),
                                                  test=metrics(test, params, clock))
        train_mae = {}
        for model in ['constant', 'per_set_constant']:
            params = models['first_action/' + model]['parameters']
            train_mae[model] = float(np.mean([abs(predict(params, a, 'first_action') -
                                                    (a['lo'] + a['hi']) / 2) for a in train]))
        selected = 'per_set_constant' if train_mae['constant'] - train_mae['per_set_constant'] > .5 else 'constant'
        action_params = models['first_action/' + selected]['parameters']
        served.append(dict(match=mid, protocol='serve_anchor_v1', models=models, selected_model=selected,
                           selection_train_midpoint_mae=train_mae,
                           selection_rule='仅训练中点 MAE 改善 > 0.5 秒才用分局；留出点不用于选型',
                           anchor_revision='contact_visual_audit_2'))
        score_offset = base['models']['rally_end/constant']['parameters']['offset']
        action_score_offset = base['models']['last_action/constant']['parameters']['offset']
        points = []
        for t in trans:
            y = (t['lo'] + t['hi']) / 2
            points.append(dict(t, video_midpoint=y, rally_offset=y-t['rally_end'],
                               action_offset=y-t['last_action'],
                               rally_residual=y-t['rally_end']-score_offset,
                               action_residual=y-t['last_action']-action_score_offset,
                               official_clock_gap=t['rally_end']-t['last_action']))
        sets = []
        for s in sorted({r['set'] for r in rallies}):
            group = [q for q in points if q['set'] == s and q['usable']]
            stats = {k: distribution([q[k] for q in group]) for k in
                     ['rally_offset', 'action_offset', 'rally_residual', 'action_residual', 'official_clock_gap']}
            blocks = [group[i:i+10] for i in range(0, len(group), 10)]
            sets.append(dict(set=s, stats=stats, blocks=[dict(first=b[0]['rally'], last=b[-1]['rally'],
                **{k: float(np.median([q[k] for q in b])) for k in ['rally_offset', 'action_offset', 'official_clock_gap']}) for b in blocks]))
        jumps = []
        usable = [q for q in points if q['usable']]
        for a, b in zip(usable, usable[1:]):
            jumps.append(dict(previous=a['rally'], rally=b['rally'], set_boundary=a['set'] != b['set'],
                              **{k: b[k]-a[k] for k in ['rally_offset', 'action_offset', 'official_clock_gap']}))
        shifts = [dict(from_set=a['set'], to_set=b['set'], **{
            k: b['stats'][k]['median']-a['stats'][k]['median'] for k in
            ['rally_offset', 'action_offset', 'official_clock_gap']}) for a, b in zip(sets, sets[1:])]
        diagnostics.append(dict(match=mid, protocol='vis_mapping_audit_v1', points=points, sets=sets,
                                set_median_shifts=shifts, adjacent_jumps=jumps,
                                interpretation='偏移=视频计分区间中点-官方时钟；残差=偏移-原v1常量。局间差为分布比较，不是精确断点估计。'))
        contact_group = [c for c in contacts if c['match'] == mid]
        for c in contact_group:
            raw = rallies[c['rally']-1]['actions']
            serve = c['actions'][0]
            sm = (serve['lo'] + serve['hi']) / 2
            for item, action in zip(c['actions'], raw):
                official_relative = (action['time_ms'] - raw[0]['time_ms']) / 1000
                item['official_relative_seconds'] = official_relative
                item['visual_relative_interval'] = [item['lo']-serve['hi'], item['hi']-serve['lo']]
                item['official_minus_visual_relative_midpoint'] = official_relative - ((item['lo']+item['hi'])/2-sm)
                item['metric_included'] = item['usable'] and item['ordinal'] != 1
        assembled = []
        for raw in rallies:
            no, s = raw['rally'], raw['set']
            tags = []
            sa = next((a for a in rows if a['rally'] == no), None)
            co = next((c for c in contact_group if c['rally'] == no), None)
            gap = next((g for g in gaps if g['match'] == mid and g['rally'] == no), None)
            transitions = [t for t in trans if t['rally'] == no]
            if gap:
                tags.append('score_gap_recovered')
            if any(not t['usable'] for t in transitions):
                tags.append('score_bracket_wide')
            if not transitions:
                tags.append('no_v1_score_transition')
            if mid == '18949' and no == 73:
                tags.append('visible_score_correction')
            start, end = (int(raw['raw'][key])/1000 for key in ['TimeOffset', 'EndTimeOffset'])
            acts = []
            for a in raw['actions']:
                visual = next((x for x in co['actions'] if x['ordinal'] == a['ordinal']), None) if co else None
                if a['ordinal'] == 1 and sa:
                    visual = dict(sa, status='serve_anchor', usable=True)
                # 沿用解析器已考虑自由人的告警；不把正常自由人替换当作阵容错误。
                warnings = [w for w in source_warnings if w['rally'] == no and w['ordinal'] == a['ordinal']]
                if warnings:
                    tags.append('lineup_warning')
                acts.append(dict(a, official_action_seconds=a['time_ms']/1000,
                    mapped_video_seconds=predict(action_params, dict(first_action=a['time_ms']/1000, set=s), 'first_action'),
                    visual_pts=visual, alignment_status='visual_interval' if visual and visual.get('usable') else 'inferred',
                    lineup_warnings=warnings,
                    raw_clock_outside_rally=not start <= a['time_ms']/1000 <= end))
            score_pts = [dict(lo=t['lo'], hi=t['hi'], source='vis_mapping_v1', usable=t['usable'],
                images=['scoreboards/'+mid+'/'+t['before_frame'], 'scoreboards/'+mid+'/'+t['after_frame']]) for t in transitions]
            if gap:
                score_pts.append(dict(lo=gap['lo'], hi=gap['hi'], source='vis_mapping_audit_v1', images=gap['images']))
            if co and any(not a['usable'] for a in co['actions']):
                tags.append('contact_uncertain')
            item = dict(match=mid, rally=no, set=s, score_before=raw['score_before'], score_after=raw['score_after'],
                video_pts=dict(serve=sa, score_changes=score_pts, contacts=co,
                               note='仅含实际视觉观察；未观测不以模型推断填充'),
                official_rally_timeline=dict(start_seconds=start, end_seconds=end, mapped_start_seconds=start+score_offset,
                    mapped_end_seconds=end+score_offset, model='rally_end/constant', offset=score_offset,
                    semantics='计分锚点校准，起止不是物理发球/死球真值'),
                official_action_timeline=dict(model='serve_anchor_v1/'+selected, parameters=action_params, actions=acts,
                    semantics='以首动作发球校准；其他技术时间可能是记录/评价时间，不保证触球精度'),
                raw=raw['raw'], lineups=raw['lineups'], other_events=raw['other_events'], anomalies=sorted(set(tags)))
            assembled.append(item)
            if tags:
                anomalies.append(dict(match=mid, rally=no, categories=item['anomalies'], video_seconds=acts[0]['mapped_video_seconds']))
        write(out / (mid + '_aligned_rallies.json'), assembled)
        matches.append(dict(id=mid, title=source['title'], duration=source['duration'], video='../videos/'+mid+'.mp4',
            teams=['USA', 'JPN'] if mid == '16121' else ['JPN', 'CAN'], rallies=assembled,
            coverage=dict(baseline=base['score_after_observed'], total=len(rallies),
                          recovered=[g['rally'] for g in gaps if g['match'] == mid],
                          audit_union=base['score_after_observed']+len([g for g in gaps if g['match'] == mid]),
                          note='原v1自动关联覆盖与8项补读的并集；未逐一人工复核所有被接受帧'),
            observations=observations))
        (p/'videos').mkdir(exist_ok=True)
        video = p/'videos'/(mid+'.mp4')
        if not video.exists():
            video.symlink_to(os.path.relpath(source['path'], video.parent))
    contact_errors = [a['official_minus_visual_relative_midpoint'] for c in contacts for a in c['actions'] if a['metric_included']]
    contact_report = dict(protocol='local_contact_v1', rallies=len(contacts), total_actions=sum(len(c['actions']) for c in contacts),
        clear_nonserve=distribution(contact_errors), absolute_error=distribution([abs(e) for e in contact_errors]),
        excluded=[dict(match=c['match'], rally=c['rally'], ordinal=a['ordinal'], status=a['status'])
                  for c in contacts for a in c['actions'] if not a['usable']],
        semantics='正值=官方相对时间比视觉触球晚；5个选定诊断回合，不能外推全场')
    write(out/'serve_results.json', served)
    write(out/'contact_results.json', contact_report)
    write(out/'contact_anchors.json', contacts)
    write(out/'clock_diagnostics.json', diagnostics)
    anomaly_doc = dict(rallies=anomalies, rejected_frames=rejected,
        raw_clock_anomalies={m['id']:read(p/'derived'/m['id']/'time_anomalies.json') for m in matches},
        score_correction=dict(match='18949', rally=73, interval=[3241,3274],
            observed_temporary=[13,10], official_final=[12,11],
            note='回放与裁判过程后改分，other_events为空；不臆断挑战类型；旧单调拒帧保留'),
        rejected_counts=dict(Counter(r['audit_category'] for r in rejected)))
    write(out/'anomalies.json', anomaly_doc)
    review = p/'review'
    write(review/'data.json', dict(matches=matches, baseline=baseline, serves=served, anchors=anchors,
        contacts=contacts, contact_results=contact_report, gaps=gaps, diagnostics=diagnostics, anomalies=anomaly_doc,
        protocols=dict(baseline=read(p/'protocol.json'), extensions=read(p/'protocol_extensions.json'))))
    here = Path(__file__).resolve().parent
    for src, dst in [('alignment_review.html','index.html'), ('alignment_review.js','alignment-review.js'),
                     ('alignment_review.css','alignment-review.css')]:
        shutil.copyfile(here/src, review/dst)
    shutil.copyfile(here.parent.parent/'review_tools/client.js', review/'review-client.js')
    if not (review/'approval.json').exists():
        write(review/'approval.json', dict(status='pending', note='', items={}, human_approved=False))
    print(json.dumps(dict(serve_selection=[dict(match=s['match'], selected=s['selected_model'],
        test=s['models']['first_action/'+s['selected_model']]['test']) for s in served], contacts=contact_report), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
