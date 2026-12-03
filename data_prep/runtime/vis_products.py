"""组装三条时间轴、检索窗、复核证据和可选的局部精修接口。"""
from typing import Protocol

from vis_clocks import diagnostics, predict, select
from vis_sampling import save
from vis_sequence import anomalies, summarize


class AuxiliarySignal(Protocol):
    def refine(self, rally: dict, window: list) -> dict:
        """返回局部弱信号证据，原始计分读数单独保留。"""


def build_products(output,rallies,summary,states,obs,duration,wide,signals=()):
    groups,changes=summarize(states,obs)
    incidents=anomalies(states,obs)
    transients=[s for s in incidents if s['kind']=='transient_animation']
    queue=[s for s in incidents if s['kind']!='transient_animation']
    display_segments=list(queue)
    aligned=[]
    usable=[]
    for i,state in enumerate(states):
        no=state['rally']
        if no is None:
            continue
        r=rallies[len(aligned)]
        change=changes.get(no,{})
        bracket=change.get('bracket')
        row=dict(r,video_pts=change or None,
                 rally_end=seconds(r['raw'].get('EndTimeOffset')),
                 rally_start=seconds(r['raw'].get('TimeOffset')),
                 last_action=max((a['time_ms']/1000 for a in r['actions'] if a['time_ms'] is not None),default=None))
        reason=None
        if not change:
            reason='unobserved'
        elif not bracket:
            reason='missing_predecessor'
        elif bracket['hi']-bracket['lo']>wide:
            reason='wide_bracket'
        elif bracket['quality']<.72:
            reason='low_confidence_bracket'
        elif any(a['kind'] in ('non_official','possible_score_correction') and
                 bracket['lo']<=a['lo']<=bracket['hi'] for a in incidents):
            reason='conflicted_bracket'
        row['status']='unobserved' if not change else ('uncertain' if reason else 'observed')
        row['usable']=reason is None
        if reason:
            before=next((groups[k][-1] for k in range(i-1,-1,-1) if k in groups),None)
            after=next((groups[k][0] for k in range(i,len(states)) if k in groups),None)
            evidence=[dict(pts=o['pts'],frame=o['frame']) for o in (before,after) if o]
            queue.append(dict(kind=reason,rally=no,evidence=evidence))
        else:
            usable.append(dict(row,**bracket))
        aligned.append(row)
    models={c:select(usable,c) for c in ('rally_end','last_action')}
    diag=diagnostics(usable,models)
    actions=[]
    for r in aligned:
        def mapped(clock,t):
            return predict(models[clock]['parameters'],dict(r,**{clock:t}),clock)
        r['official_rally_timeline']={k:mapped('rally_end',r[k]) for k in ['rally_start','rally_end']}
        mapped_actions=[]
        for a in r.pop('actions'):
            t=mapped('last_action',seconds(a['time_ms']))
            window=[max(0,t-5),min(duration,t+5)] if t is not None and -5<=t<=duration+5 else None
            action=dict(a,mapped_video_seconds=t,window=window)
            mapped_actions.append(action)
            actions.append(action)
        r['official_action_timeline']=dict(actions=mapped_actions)
        r['refinements']=[]
        if mapped_actions:
            first=mapped_actions[0]['window']
            last=mapped_actions[-1]['window']
            if first and last:
                r['refinements']=[s.refine(r,[first[0],last[1]]) for s in signals]
    warnings=summary['lineup_warnings']
    for w in warnings:
        queue.append(dict(kind='lineup_warning',**w))
    save(output/'aligned_rallies.json',aligned)
    save(output/'clock_models.json',models)
    save(output/'clock_diagnostics.json',diag)
    save(output/'action_windows.json',dict(semantics='动作级粗检索窗（秒）',refinement_hooks=bool(signals),actions=actions))
    save(output/'review_queue.json',queue)
    save(output/'anomalies.json',dict(display_segments=display_segments,transient_segments=transients,lineup_warnings=warnings))


def seconds(ms):
    return int(ms)/1000 if ms is not None else None
