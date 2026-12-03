"""边界排列表只改变实际参与者；三套身份映射共用冻结的运动重建。"""
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from net_ab_experiment import METHODS, PROTOCOL, read, save
from rally_occlusion_repair import compile_identity, summary


def choose(method, a, b):
    if method == 'A' or (method == 'AB' and a['accepted']):
        return {**a, 'route': 'A'}
    if method == 'AB' and a.get('partial_mapping'):
        pins = a['partial_mapping']
        if b['accepted'] and all(b['mapping'].get(k)==v for k,v in pins.items()):
            return {**b, 'route':'B', 'locked_by_a':pins}
        return {**a, 'route':'A', 'fallback_reason':b['reason'] if not b['accepted'] else 'conflict_with_pixel_evidence'}
    if method in ('B', 'AB'):
        return {**b, 'route': 'B'}
    raise ValueError(method)


def assign(observations, roster, windows, proposals, first_seeds=None):
    """每条未决分支拥有独立 U 编号，仅接受证据充分的局部双射。"""
    rows = defaultdict(dict)
    lanes = {p['id']: p['side'] for p in roster}
    lut = {(s['frame'], s['mot_id']):p['id'] for p in roster for s in p['states'] if s['bbox'] is not None}
    for o in observations:
        lane = lut.get((o['frame'],o['mot_id']), f"extra-{o['mot_id']}")
        rows[o['frame']][lane] = o

    n_unknown = 0
    side = dict(lanes)
    def unknown(team):
        nonlocal n_unknown
        n_unknown += 1
        label = f'U{n_unknown:03d}'
        side[label] = team
        return label

    # 同时存在时，即使不在 12 个锚定名额中，每个原始框也保留为可审查记录。
    current = {l:l for l in lanes}
    for f in sorted(rows):
        for lane, o in rows[f].items():
            if lane not in current:
                current[lane] = unknown(o['side'])

    first_seeds = first_seeds or {}
    seed_at = defaultdict(list)
    for key, seed in first_seeds.items():
        seed_at[seed['frame']].append(key)
        for lane in seed['lanes']:
            current[lane] = unknown(lanes[lane])

    starts, exits = defaultdict(list), defaultdict(list)
    for w in windows:
        starts[w['start']].append(w)
        if w['after']:
            exits[w['after'][0]].append(w)
    saved, affected = {}, {}
    decisions = {}
    grouped = defaultdict(list)
    for f in sorted(rows):
        for w in exits[f]:
            key = w['id']
            d = decisions[key]
            mapping = d['mapping'] if d['accepted'] else d.get('partial_mapping',{})
            if not mapping:
                continue
            dst_to_lane = {rows[f][l]['mot_id']:l for l in w['lanes']}
            assignment = {dst_to_lane[mapping[str(mid)]]:saved[key][lane]
                          for mid,lane in zip(w['incoming'],w['lanes']) if str(mid) in mapping}
            if len(assignment) != len(mapping):
                raise ValueError(f'冲突窗 {key} 的出口不是局部双射')
            current.update(assignment)
        for w in starts[f]:
            key = w['id']
            d = dict(proposals[key])
            if d['accepted'] and (not w['eligible'] or
                    set(map(int,d['mapping'])) != set(w['incoming']) or
                    sorted(d['mapping'].values()) != sorted(w['outgoing'])):
                raise ValueError(f'冲突窗 {key} 的匹配越界')
            mapping = d['mapping'] if d['accepted'] else d.get('partial_mapping',{})
            if mapping and (not w['eligible'] or not set(map(int,mapping)) <= set(w['incoming']) or
                            not set(mapping.values()) <= set(w['outgoing']) or len(set(mapping.values())) != len(mapping)):
                raise ValueError(f'冲突窗 {key} 的局部边不合法')
            decisions[key] = d
            saved[key] = {l:current[l] for l in w['lanes']}
            # 对同一进出通道获证实的局部连接，可沿用中间 MOT；L1 仍将脏观测置空。
            changed = set(w['lanes'])
            if mapping:
                changed = {l for l,src,dst in zip(w['lanes'],w['incoming'],w['outgoing'])
                           if mapping.get(str(src)) != dst}
            if key in first_seeds:
                changed = set()
                d['deferred_initialization'] = first_seeds[key]
            if w['reason'] == 'outside_roster':
                # 额外检测没有锚定名额，不能与场上清晰的第六个名额交换。
                changed = set()
            affected[key] = changed
            d['entry_owners'] = saved[key]
            d['cut_lanes'] = sorted(changed)
        for w in windows:
            if w['start'] <= f <= w['end']:
                key = w['id']
                for l in sorted(affected[key].copy()):
                    o = rows[f].get(l)
                    if o and o['same_side_risk'] and o['raw_overlap_risk']:
                        current[l] = unknown(w['side'])
                        affected[key].remove(l)
        for key in seed_at[f]:
            seed = first_seeds[key]
            if all(current[l].startswith('U') for l in seed['lanes']):
                current.update({l:l for l in seed['lanes']})
                decisions[key]['initialized_at_clean_exit'] = seed['lanes']
                decisions[key]['initialization_frame'] = f
        for lane,o in rows[f].items():
            grouped[current[lane]].append(o)
    return grouped, side, decisions


def validate_variant(variant, observations):
    pl = variant['players']
    assert Counter(p['side'] for p in pl) == {'L':6, 'R':6}
    owned = []
    for p in pl + variant['unassigned']:
        for s in p['states']:
            if s['bbox'] is not None:
                owned.append((s['frame'],s['mot_id']))
            if s['status'] in ['occlusion_untrusted','ground_rejected','outside_main_shot']:
                assert s['xy'] == [None,None]
        for e in p['events']:
            if e['status'] == 'corrected':
                assert not e['rejection_reasons']
    assert len(owned) == len(set(owned)) == len(observations)
    assert set(owned) == {(o['frame'],o['mot_id']) for o in observations}


def run(root):
    plan = read(root/'plan.json')
    v21 = Path(plan['v21'])
    methods = {k:read(root/p/'decisions.json')['clips'] for k,p in [('A','sam'),('B','parts')]}
    windows = read(root/'windows.json')['clips']
    competing = read(root/'competing-parts.json') if (root/'competing-parts.json').exists() else {}
    auto = {c['id']:c for c in read(Path(plan['paths']['grounding'])/'inference.json')['clips']}
    results = {'protocol': plan['protocol'], 'quality_approved':False, 'clips':[]}
    for clip in plan['clips']:
        cid = clip['id']
        source = read(v21/'clips'/cid/'result.json')
        l1 = source['variants']['L1']
        roster = l1['players']
        obs = source['observations']
        variants = {'L1': l1}
        base_keys = lambda p: tuple((s['frame'],s['mot_id']) for s in p['states'] if s['bbox'] is not None)
        # 完全相同的观测序列直接复用已算的 L1 运动结果。换名额只改画面标签。
        memo = {base_keys(p):p for p in roster}
        with np.load(v21/'features'/f'{cid}.npz') as data:
            assert np.array_equal(data['keys'],[[o['frame'],o['mot_id']] for o in obs])
            emb = data['global_reid']
        with np.load(v21/'inputs'/f'{cid}-body.npz') as data:
            body = dict(data)
        first_seeds = {}
        if plan.get('identity_revision', {}).get('deferred_initialization'):
            from net_gen_identity import first_clean_seeds
            first_seeds = first_clean_seeds(obs, roster, windows[cid], plan['window']['buffer'])
        for method in plan.get('methods', METHODS)[1:]:
            proposals = {}
            for w in windows[cid]:
                wid = w['id']
                a, b = methods['A'][cid][wid], methods['B'][cid][wid]
                if method == 'AB' and plan.get('identity_revision'):
                    from net_gen_identity import fuse_window
                    proposals[wid] = fuse_window(a, b, w, plan['identity_revision'], competing.get(wid))
                else:
                    proposals[wid] = choose(method, a, b)
            grouped,side,decisions = assign(obs,roster,windows[cid],proposals,first_seeds)
            players,others = [],[]
            for label, team in side.items():
                rows = grouped[label]
                if not rows and label.startswith('U'):
                    continue
                keys = tuple((o['frame'],o['mot_id']) for o in rows)
                if keys not in memo:
                    memo[keys] = compile_identity(label,team,rows,emb,body,clip,auto[cid],plan['gate'],
                                                  source['homographies'],[],obs)
                p = {**memo[keys], 'id':label,'side':team}
                (others if label.startswith('U') else players).append(p)
            links, refused = [], []
            for wid,d in decisions.items():
                pixels = d.get('locked_by_a',{})
                mapping = d['mapping'] if d['accepted'] else d.get('partial_mapping',{})
                links.extend({'window':wid,'from_mot':int(src),'to_mot':dst,
                              'route':'A' if src in pixels else d['route']}
                             for src,dst in mapping.items())
                if not d['accepted']:
                    refused.append({'window':wid,'reason':'ambiguity_rejected','detail':d['reason']})
            v = dict(players=players, unassigned=others, window_decisions=decisions,
                     association={'accepted':links,'rejected':refused})
            v['summary'] = summary(v,clip)
            v['summary'].update(windows=len(decisions), accepted_windows=sum(d['accepted'] for d in decisions.values()),
                                accepted_by_route=dict(Counter(d['route'] for d in decisions.values() if d['accepted'])),
                                rejected_windows=sum(not d['accepted'] for d in decisions.values()),
                                partially_confirmed_windows=sum(bool(d.get('partial_mapping')) for d in decisions.values()),
                                partial_edges=sum(len(d.get('partial_mapping',{})) for d in decisions.values()),
                                reordered_windows=sum(d['accepted'] and bool(d['cut_lanes']) for d in decisions.values()))
            validate_variant(v,obs)
            variants[method] = v
            print(cid,method,v['summary']['position_player_frames'],v['summary']['accepted_windows'],flush=True)
        assert variants['L1'] == read(v21/'clips'/cid/'result.json')['variants']['L1']
        result = {**clip,'observations':obs,'homographies':source['homographies'],'variants':variants}
        save(root/'clips'/cid/'result.json',result)
        results['clips'].append(dict(**clip,result=f'clips/{cid}/result.json',
                                     metrics={m:v['summary'] for m,v in variants.items()}))
    save(root/'results.json',results)


def evaluate(root):
    """真值只在四组均落盘后使用，沿用 v2.1 参考匹配器，另验假跳与锚定身份。"""
    from rally_occlusion_report import diagnostics
    plan = read(root/'plan.json')
    clips = [read(root/c['result']) for c in read(root/'results.json')['clips']]
    refs = diagnostics({'clips':clips}, {**plan,'audit_only':{}})['references']
    men = next(c for c in clips if c['id']=='18949_r143')
    false_jump = {}
    for method, v in men['variants'].items():
        candidates = []
        for p in v['players']+v.get('unassigned',[]):
            for e in p['events']:
                if e['a'] <= 173 <= e['b'] and any(s['mot_id']==9 for s in p['states'][max(161,e['a']):min(180,e['b'])+1]):
                    candidates.append({'identity':p['id'],'range':[e['a'],e['b']],'status':e['status'],
                                       'reasons':e['rejection_reasons']})
        false_jump[method] = {'candidates':candidates,'false_accepted':any(e['status']=='corrected' for e in candidates),
                              'dual_guard':any({'occlusion_swap_risk_rejected','landing_asymmetry_rejected'} <=
                                               set(e['reasons']) for e in candidates)}
    women = next(c for c in clips if c['id']=='16121_r001')
    continuity = {}
    for method, v in women['variants'].items():
        continuity[method] = {}
        for f in (164,169,180,195,210):
            continuity[method][f] = {s['mot_id']:p['id'] for p in v['players']+v.get('unassigned',[])
                                      for s in [p['states'][f]] if s['mot_id'] in (2,5)}
    save(root/'reference-regression.json',{'protocol':PROTOCOL,'references':refs,'false_jump':false_jump,
                                          'women_d2_d5':continuity})
    print([(r['label'], {m:(v['preserved'],(v['best_match'] or {}).get('identity')) for m,v in r['methods'].items()}) for r in refs])
