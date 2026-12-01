#!/usr/bin/env python3
"""解析 VIS 原始导出；输出回合/动作检索表与可复查的一致性诊断，不校正时间。"""
import argparse
from collections import Counter
import json
from pathlib import Path
import statistics
import xml.etree.ElementTree as ET

SKILLS = {'1': 'Block', '2': 'Dig', '3': 'Reception', '4': 'Serve', '5': 'Set', '6': 'Spike'}


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2))


def distribution(values):
    values = sorted(values)
    if not values:
        return None
    return {'n': len(values), 'min': values[0], 'median': statistics.median(values), 'max': values[-1]}


def inspect(directory, output):
    root = ET.parse(directory / 'live.xml').getroot()
    match = root.find('.//Match')
    detail = ET.parse(directory / 'match.xml').find('.//VolleyballMatch')
    players = {}
    for team in root.findall('.//Team'):
        for p in team.findall('Player'):
            bio = p.find('VolleyballPlayer')
            players[p.get('No')] = dict(p.attrib, team=team.get('Code'), team_id=team.get('No'),
                                       name=bio.get('TeamNamePlayer'), bio=bio.attrib)
    rallies, actions, sets, errors = [], [], [], []
    offsets, durations, outside, lineup_warnings = [], [], [], []
    for s in root.findall('.//Set'):
        previous = (0, 0)
        sr = s.findall('./Events/Rally')
        for r in sr:
            score = tuple(int(r.get(k)) for k in ('PointsTeamA', 'PointsTeamB'))
            delta = tuple(a-b for a, b in zip(score, previous))
            if delta not in [(1, 0), (0, 1)]:
                errors.append({'kind': 'score_step', 'rally': r.get('No'), 'delta': delta})
            row = {'match': match.get('No'), 'set': int(s.get('No')), 'rally': int(r.get('No')),
                   'score_before': previous, 'score_after': score, 'raw': r.attrib,
                   'lineups': [x.attrib for x in r.findall('LineUp')],
                   'other_events': [{'type': x.tag, 'raw': x.attrib} for x in r if x.tag not in ('Action', 'LineUp')]}
            start, end = (int(r.get(k)) if r.get(k) is not None else None for k in ('TimeOffset', 'EndTimeOffset'))
            if None not in (start, end) and r.get('Duration') is not None and int(r.get('Duration')) != end-start:
                errors.append({'kind': 'duration', 'rally': row['rally']})
            times = []
            for ordinal, a in enumerate(r.findall('Action'), 1):
                p = players.get(a.get('NoPlayer'))
                if p is None:
                    errors.append({'kind': 'unknown_player', 'raw': a.attrib})
                t = int(a.get('TimeOffset')) if a.get('TimeOffset') is not None else None
                act = {'match': row['match'], 'set': row['set'], 'rally': row['rally'], 'ordinal': ordinal,
                       'skill': SKILLS.get(a.get('Skill'), a.get('Skill')), 'time_ms': t,
                       'team': p['team'] if p else None, 'shirt': p.get('NoShirt') if p else None,
                       'name': p['name'] if p else None, 'raw': a.attrib}
                actions.append(act)
                if t is not None:
                    times.append(t)
                    if None not in (start, end) and not start <= t <= end:
                        outside.append({'rally': row['rally'], 'ordinal': ordinal, 'time_ms': t,
                                        'start_ms': start, 'end_ms': end})
            row['actions'] = [a for a in actions if a['rally'] == row['rally']]
            lineup_ids = {v for line in row['lineups'] for k, v in line.items() if k.startswith('NoPlayer')}
            for action in row['actions']:
                if row['lineups'] and action['raw']['NoPlayer'] not in lineup_ids:
                    lineup_warnings.append({'rally': row['rally'], 'ordinal': action['ordinal'],
                                            'player': action['raw']['NoPlayer'], 'name': action['name']})
            if times and None not in (start, end):
                offsets.append(start-min(times))
                durations.append((end-start)-(max(times)-min(times)))
            rallies.append(row)
            previous = score
        expected = tuple(int(detail.get(f'PointsTeam{x}Set{s.get("No")}')) for x in 'AB')
        if previous != expected:
            errors.append({'kind': 'set_score', 'set': s.get('No'), 'actual': previous, 'expected': expected})
        sets.append({'set': int(s.get('No')), 'rallies': len(sr), 'score': previous, 'raw': s.attrib})
    count_checks, note_checks = 0, 0
    for st in match.findall('PlayerStatistics'):
        pa = [a for a in actions if a['raw']['NoPlayer'] == st.get('NoPlayer')]
        for code, skill in SKILLS.items():
            sa = [a for a in pa if a['raw']['Skill'] == code]
            count_checks += 1
            if len(sa) != int(st.get(skill + 'TotalAttempts', '0')):
                errors.append({'kind': 'skill_count', 'player': st.get('NoPlayer'), 'skill': skill,
                               'actions': len(sa), 'stat': st.get(skill + 'TotalAttempts', '0')})
            for note, suffix in [('1', 'Excellent'), ('2', 'Fault'), ('3', 'Point')]:
                note_checks += 1
                n = sum(a['raw'].get('Note') == note for a in sa)
                if n != int(st.get(skill+suffix, '0')):
                    errors.append({'kind': 'note_count', 'player': st.get('NoPlayer'), 'skill': skill,
                                   'note': note, 'actions': n, 'stat': st.get(skill+suffix, '0')})
    tags = Counter(e.tag for e in root.iter())
    summary = {'match': detail.attrib, 'sets': sets, 'players': len(players), 'rallies': len(rallies),
               'actions': len(actions), 'skill_counts': dict(Counter(a['skill'] for a in actions)),
               'action_fields': dict(Counter(k for a in actions for k in a['raw'])),
               'element_counts': dict(tags), 'checks': {'skill_count': count_checks, 'note_count': note_checks},
               'errors': errors, 'lineup_warnings': lineup_warnings, 'actions_outside_rally': len(outside),
               'rally_start_minus_first_action_ms': distribution(offsets),
               'rally_duration_minus_action_span_ms': distribution(durations)}
    output.mkdir(parents=True, exist_ok=True)
    write_json(output/'players.json', players)
    write_json(output/'rallies.json', rallies)
    write_json(output/'actions.json', actions)
    write_json(output/'summary.json', summary)
    write_json(output/'time_anomalies.json', outside)
    write_json(output/'statistics.json', {'match': [e.attrib for e in match.findall('PlayerStatistics')],
                                        'sets': [{'set': s.get('No'), 'players': [e.attrib for e in s.findall('PlayerStatistics')]} for s in root.findall('.//Set')]})
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--raw', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    for directory in sorted(args.raw.iterdir()):
        if not directory.is_dir():
            continue
        summary = inspect(directory, args.output/directory.name)
        print(json.dumps({k: v for k, v in summary.items() if k not in ('match', 'sets')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
