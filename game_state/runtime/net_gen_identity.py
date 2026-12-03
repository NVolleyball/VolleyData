"""对尚未建立过身份的回合开头，允许在首次稳定分离后初始化匿名场上名额。"""
from collections import defaultdict


def first_clean_seeds(observations, roster, windows, buffer):
    """初始化不等于回接。已有可靠历史的球员绝不能因一次拒绝而重新命名。"""
    lookup = {(r['frame'], r['mot_id']):r for r in observations}
    clean = defaultdict(list)
    by_frame = defaultdict(dict)
    for p in roster:
        for s in p['states']:
            if s.get('bbox') is None:
                continue
            row = lookup[s['frame'],s['mot_id']]
            by_frame[s['frame']][p['id']] = row
            if not row['raw_overlap_risk'] and not row['untrusted']:
                clean[p['id']].append(s['frame'])

    def overlap(a,b):
        x,y,w,h=a
        u,v,d,e=b
        return (max(0,min(x+w,u+d)-max(x,u))*max(0,min(y+h,v+e)-max(y,v))
                / max(1,min(w*h,d*e)))

    prior = set()
    births = {}
    for w in windows:
        lanes = set(w['lanes'])
        initial = (w['reason'] == 'no_clean_entry' and len(w['after']) >= buffer
                   and not (prior & lanes)
                   and all(sum(f < w['start'] for f in clean[lane]) < buffer for lane in lanes))
        prior.update(lanes)
        if not initial:
            continue
        # 首次建号需看见独立身体。沿用老式冲突阈值只证明框未达到高风险线，
        # 仍可能有两个框压在一人身上。推迟到连续三帧均有独立观测后再发号。
        busy = {f for other in windows if other is not w and lanes.intersection(other['lanes'])
                for f in range(other['start'],max([other['end'],*other['after']])+1)}
        streak = 0
        for f in range(w['after'][0],max(by_frame)+1):
            rows = by_frame[f]
            clear = (f not in busy and lanes <= rows.keys()
                     and all(not rows[l]['untrusted'] and not rows[l]['raw_overlap_risk']
                             and all(overlap(rows[l]['bbox'],peer['bbox']) < .12
                                     for k,peer in rows.items() if k != l) for l in lanes))
            streak = streak+1 if clear else 0
            if streak == buffer:
                births[w['id']] = dict(lanes=sorted(lanes),frame=f)
                break
    return births


def expand_closed_windows(windows):
    """四人团仅在所有名额及不同的进出口观测齐备时进入 KPR 排列比较。"""
    for w in windows:
        if (w['reason'] == 'large_group' and len(w['lanes']) == 4 and
                len(set(w['incoming'])) == len(set(w['outgoing'])) == 4 and
                w['before'] and w['after']):
            w.update(eligible=True, reason='ready')
    return windows


def four_person_partial(decision, config):
    """全排列失败时，保留四人团中 KPR 行列均明确、同 MOT 的局部边。

    跨 MOT 转接仍需完整排列；不以第四人缺失或其他三人的身份推断剩余人。
    """
    import numpy as np
    if decision['accepted'] or len(decision['incoming']) != 4 or 'appearance' not in decision:
        return decision
    cost = np.array(decision['appearance'], dtype=float)
    finite = np.isfinite(cost)
    margins = config['min_assignment_margin']
    mapping = {}
    for i, src in enumerate(decision['incoming']):
        if src not in decision['outgoing']:
            continue
        j = decision['outgoing'].index(src)
        value = cost[i,j]
        row = np.delete(cost[i],j)
        column = np.delete(cost[:,j],i)
        if (finite[i,j] and decision['combined'][i][j] is not None
                and value <= config['max_appearance_distance']
                and np.isfinite(row).all() and np.isfinite(column).all()
                and min(row.min(),column.min()) - value >= margins):
            mapping[str(src)] = src
    if mapping:
        return dict(decision,partial_mapping=mapping,full_rejection_reason=decision['reason'],
                    reason='independent_mutual_part_match')
    return decision


def fuse_window(a, b, window, revision, evidence=None):
    from net_ab_identity import choose
    if (revision.get('part_consensus') and a['accepted'] and b['accepted']
            and a['mapping'] != b['mapping']):
        if evidence and evidence['unanimous_kpr']:
            return {**b, 'route':'B', 'fallback_reason':'unanimous_visible_parts',
                    'pixel_proposal':a['mapping'], 'part_consensus':evidence}
        common = {k:v for k,v in a['mapping'].items() if b['mapping'][k]==v}
        return dict(accepted=False,mapping={},partial_mapping=common,route='AB',
                    reason='conflicting_full_permutations',pixel_proposal=a['mapping'],
                    part_proposal=b['mapping'],part_consensus=evidence)
    if (revision.get('temporal_confirmation') and a['accepted'] and
            min(len(window['before']),len(window['after'])) < 2 and
            (not b['accepted'] or a['mapping'] != b['mapping'])):
        return {**b, 'route':'B', 'fallback_reason':'single_boundary_observation',
                'pixel_proposal':a['mapping']}
    return choose('AB',a,b)


def competing_parts(a,b,features,config):
    """以相同可见部位比较两种完整排列；遮挡或不可见的部位不投票。"""
    from net_ab_parts import endpoint
    import numpy as np
    incoming = b['incoming']
    gallery = b['gallery_frames']
    lhs = {m:endpoint(gallery['before'][str(m)],m,features,config) for m in incoming}
    rhs = {m:endpoint(gallery['after'][str(m)],m,features,config) for m in b['outgoing']}
    if any(v is None for v in [*lhs.values(),*rhs.values()]):
        return {'gains':[],'unanimous_kpr':False}
    gains = []
    for part in range(config['network_parts']):
        if min(v[1][part] for v in [*lhs.values(),*rhs.values()]) < config['min_part_visibility']:
            continue
        def similarity(mapping):
            return np.mean([lhs[m][0][part] @ rhs[mapping[str(m)]][0][part] for m in incoming])
        gains.append(float(similarity(b['mapping'])-similarity(a['mapping'])))
    confirmed = (len(gains)>=config['min_visible_parts'] and all(g>0 for g in gains) and
                 np.mean(gains) >= config['min_assignment_margin'] and
                 (b.get('appearance_margin') or 0) >= config['min_assignment_margin'])
    return dict(gains=gains,unanimous_kpr=bool(confirmed))
