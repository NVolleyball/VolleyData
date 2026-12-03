"""从冻结的同侧 L1 风险观测构造局部进出窗，保留没有干净边界的窗口。"""
from collections import defaultdict


def conflict_windows(observations, players, main_shot, buffer=3, exit_horizon=30):
    # 槽位只限定可竞争的局部集合。即使 L1 已把后续新 MOT 挂到该槽位，
    # 进出两侧的不同 MOT 仍交给图像证据重新排列。
    keys = {(s['frame'], s['mot_id']): p['id']
            for p in players for s in p['states'] if s.get('bbox') is not None}
    by_frame = defaultdict(dict)
    for o in observations:
        lane = keys.get((o['frame'], o['mot_id']), f"extra-{o['mot_id']}")
        by_frame[o['frame']][lane] = o

    groups = []
    for frame, rows in sorted(by_frame.items()):
        lanes = {o['mot_id']: lane for lane, o in rows.items()}
        for lane, o in rows.items():
            if not o['same_side_risk']:
                continue
            for other in o['conflicts']:
                if other not in lanes or other <= o['mot_id']:
                    continue
                peer = lanes[other]
                if (rows[peer]['side'] != o['side'] or
                        not (rows[peer]['untrusted'] or o['untrusted'])):
                    continue
                groups.append({'start': frame, 'end': frame, 'lanes': {lane, peer},
                               'members': {o['mot_id'], other}, 'side': o['side']})

    def clean_at(frame, lanes):
        return all(lane in by_frame[frame] and not by_frame[frame][lane]['raw_overlap_risk']
                   for lane in lanes)

    def max_clean(frames, lanes):
        run = longest = 0
        for frame in frames:
            run = run + 1 if clean_at(frame, lanes) else 0
            longest = max(longest, run)
        return longest

    # 相交窗口共用球员时，须在两次冲突之间实际出现干净观测才可独立匹配。
    pending = []
    for group in groups:
        for older in reversed(pending.copy()):
            common = older['lanes'] & group['lanes']
            gap = group['start'] - older['end'] - 1
            if (not common or gap > exit_horizon or
                    (gap >= buffer and max_clean(range(older['end']+1, group['start']), common) >= buffer)):
                continue
            group['start'] = min(group['start'], older['start'])
            group['end'] = max(group['end'], older['end'])
            group['lanes'].update(older['lanes'])
            group['members'].update(older['members'])
            pending.remove(older)
        pending.append(group)

    result = []
    lo, hi = main_shot
    for i, g in enumerate(sorted(pending, key=lambda x: (x['start'], x['side'], sorted(x['lanes'])))):
        lanes = sorted(g['lanes'])

        def boundary(start, step):
            frames = []
            for offset in range(1, exit_horizon + 1):
                f = start + step * offset
                if not lo <= f <= hi:
                    break
                rows = by_frame[f]
                # 可跨漏检寻找纯段，不能穿过另一场同槽位的冲突去偷取端点。
                if any(rows[l]['untrusted'] for l in lanes if l in rows):
                    break
                if not clean_at(f, lanes):
                    if frames:
                        break
                    continue
                if frames and any(rows[l]['mot_id'] != by_frame[frames[0]][l]['mot_id'] for l in lanes):
                    break
                frames.append(f)
                if len(frames) == buffer:
                    break
            return sorted(frames)

        before = boundary(g['start'], -1)
        after = boundary(g['end'], 1)
        incoming = [by_frame[before[0]][l]['mot_id'] for l in lanes] if before else []
        outgoing = [by_frame[after[-1]][l]['mot_id'] for l in lanes] if after else []
        reason = ('outside_roster' if any(l.startswith('extra-') for l in lanes) else
                  'large_group' if len(lanes) > 3 else 'no_clean_entry' if not before else
                  'no_clean_exit' if not after else 'ready')
        result.append(dict(id=f'w{i+1:03d}', start=g['start'], end=g['end'], side=g['side'],
                           lanes=lanes, members=sorted(g['members']), before=before, after=after,
                           incoming=incoming, outgoing=outgoing, eligible=reason=='ready', reason=reason))
    return result
