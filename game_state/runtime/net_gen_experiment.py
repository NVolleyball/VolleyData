"""10 回合局部遮挡协议。按片暂存，可分别执行 prepare、外观、人体、L1 和关联阶段。"""
import argparse
from collections import defaultdict
import os
from pathlib import Path
import subprocess

import numpy as np

from net_ab_experiment import read, save
from net_ab_windows import conflict_windows

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
ENVS = REPO/'external-data'
PROGRAMS = {'pose': ('volley3d/envs/wham', 'net_ab_pose.py'),
            'features': ('volley3d/envs/core', 'net_gen_osnet.py'),
            'sam': ('game_state/envs/sam21', 'net_ab_sam.py'),
            'parts': ('game_state/envs/kpr', 'net_ab_parts.py')}


def link(origin, dest):
    origin = origin.resolve(strict=True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        if origin != dest.resolve():
            raise ValueError(f'已有不同来源的缓存 {dest}')
    else:
        dest.symlink_to(origin)


def asset_for(root, cid):
    return next(c for c in read(root/'inputs.json')['clips'] if c['id'] == cid)


def setup(root, cid):
    geo_path = root/'geometry'/f'{cid}.json'
    geo = read(geo_path)
    plan = read(root/'plan.json')
    old = (REPO/plan['anchor_experiment']).resolve()
    old_plan = read(old/'plan.json')
    job = root/'jobs'/cid
    source = job/'source'
    for name in ['inputs', 'features', 'grounding']:
        (source/name).mkdir(parents=True, exist_ok=True)
    clip = {k:geo[k] for k in ['id','fps','frames','main_shot']}
    clip['title'] = next(c['title'] for c in plan['clips'] if c['id']==cid)
    link(Path(geo['video']), source/'clips'/cid/'input.mp4')
    link(Path(geo['video']), job/'clips'/cid/'input.mp4')
    old_inputs = read(old/'inputs.json')['clips']
    anchor = cid in old_inputs
    if anchor:
        m = old_inputs[cid]
        real_obs = read(Path(m['observations']))
        if not (real_obs['homographies'] == geo['homographies'] and real_obs['observations'] ==
                [{k:v for k,v in o.items() if k != 'slot'} for o in geo['observations']]):
            raise ValueError(f'锚点上游回归 {cid}')
        for k,name in [('observations',f'inputs/{cid}.json'), ('keypoints', f'inputs/{cid}-keypoints.npz'),
                       ('signals', f'inputs/{cid}-body.npz'), ('reid_for_l1_gate', f'features/{cid}.npz'),
                       ('auto_candidates', 'grounding/inference.json'), ('frozen_result',f'clips/{cid}/result.json')]:
            link(Path(m[k]), source/name)
        base = read(Path(m['frozen_result']))
        roster = base['variants']['L1']['players']
    else:
        link(geo_path, source/'inputs'/f'{cid}.json')
        groups = defaultdict(list)
        for o in geo['observations']:
            groups[o['slot']].append(o)
        roster = [dict(id=p['id'], side=p['side'], states=groups[p['id']]) for p in geo['roster']]
    windows = conflict_windows(geo['observations'], roster, geo['main_shot'], **plan['window'])
    revisions = root/'iterations/method.json'
    revision = read(revisions) if revisions.exists() else {}
    if revision.get('closed_four'):
        from net_gen_identity import expand_closed_windows
        windows = expand_closed_windows(windows)
    save(job/'windows.json', {'clips': {cid:windows}})
    save(job/'plan.json', dict(protocol=plan['protocol'], clips=[clip], methods=plan['methods'],
                              paths=dict(grounding=str(source/'grounding'), wham=old_plan['paths']['wham']),
                              gate=plan['gate'], v21=str(source), frozen_model_evidence=anchor,
                              window=plan['window'],identity_revision=revision))
    parts_config = read(HERE/'net_ab_parts_config.json')
    if revision.get('closed_four'):
        parts_config.update(max_group_size=4, closed_four_partial=True)
    save(job/'parts/config.json', parts_config)
    if anchor:
        if windows != read(old/'windows.json')['clips'][cid]:
            raise ValueError(f'锚点窗口回归 {cid}')
        for route in ['sam','parts']:
            save(job/route/'decisions.json', {'clips': {cid: read(old/route/'decisions.json')['clips'][cid]}})
        link(old/'sam'/cid, job/'sam'/cid)
    print(cid, len(windows), '个冲突窗', flush=True)


def body(root, cid):
    from net_gen_body import export_body
    geo = read(root/'geometry'/f'{cid}.json')
    job = root/'jobs'/cid
    src = job/'source'
    ground = Path(os.environ['VOLLEY_DATA_ROOT'])/'Archived/eval/20261202_game_state_auto_grounding'
    export_body(asset_for(root, cid), geo, src, read(ground/'plan.json'))


def run_model(root, cid, stage):
    job = root/'jobs'/cid
    src = job/'source'
    env, script = PROGRAMS[stage]
    args = [str(ENVS/env/'bin/python'), str(HERE/script)]
    if stage == 'features':
        args += [str(src), cid]
    else:
        args += ['--experiment', str(job)]
        if stage == 'pose':
            from net_gen_body import export_pose
            geo = read(src/'inputs'/f'{cid}.json')
            export_pose(asset_for(root, cid), geo['observations'], src/'inputs'/f'{cid}-keypoints.npz')
        else:
            args += ['--archive', str(src)]
        if stage == 'parts':
            args += ['--source', str(ENVS/env/'source'), '--supplemental-pose', str(job/'supplemental_pose')]
    subprocess.run(args, check=True)


def baseline(root, cid):
    from rally_occlusion_repair import compile_identity, summary
    job = root/'jobs'/cid
    src = job/'source'
    geo = read(src/'inputs'/f'{cid}.json')
    obs = geo['observations']
    with np.load(src/'features'/f'{cid}.npz') as data:
        if not np.array_equal(data['keys'], [[o['frame'], o['mot_id']] for o in obs]):
            raise ValueError('OSNet帧/人索引不匹配')
        emb = data['global_reid']
    with np.load(src/'inputs'/f'{cid}-body.npz') as data:
        signals = dict(data)
    auto = read(src/'grounding/inference.json')['clips'][0]
    plan = read(job/'plan.json')
    clip = plan['clips'][0]
    groups = defaultdict(list)
    for o in obs:
        groups[o['slot']].append(o)
    players = []
    for p in geo['roster']:
        rows = groups[p['id']]
        if len(set(o['frame'] for o in rows)) != len(rows):
            raise ValueError(f'名额同时占多框 {cid} {p["id"]}')
        players.append(compile_identity(p['id'],p['side'],rows,emb,signals,clip,auto,plan['gate'],
                                        geo['homographies'],p['links'],obs))
    v = dict(players=players, unassigned=[])
    v['summary'] = summary(v,clip)
    save(src/'clips'/cid/'result.json', {**clip,'observations':obs,'homographies':geo['homographies'],
                                         'variants':{'L1':v}})


def compile_job(root, cid):
    from net_ab_identity import run
    job = root/'jobs'/cid
    if read(job/'plan.json')['identity_revision'].get('part_consensus'):
        from net_gen_identity import competing_parts
        a, b = [read(job/k/'decisions.json')['clips'][cid] for k in ('sam','parts')]
        different = [k for k in a if a[k]['accepted'] and b[k]['accepted'] and a[k]['mapping']!=b[k]['mapping']]
        evidence = {}
        if different:
            cfg = read(job/'parts/config.json')
            with np.load(job/'parts'/f'{cid}-parts.npz') as data:
                feat = {tuple(k):(e,v) for k,e,v in zip(data['keys'],data['embeddings'],data['visibility'])}
            evidence = {k:competing_parts(a[k],b[k],feat,cfg) for k in different}
        save(job/'competing-parts.json',evidence)
    run(job)
    link(job/'clips'/cid/'result.json', root/'clips'/cid/'result.json')
    link(job/'sam'/cid, root/'sam'/cid)


def aggregate(root):
    plan = read(root/'plan.json')
    windows, clips = {}, []
    for c in plan['clips']:
        cid = c['id']
        job = root/'jobs'/cid
        clip = read(job/'results.json')['clips'][0]
        ws = read(job/'windows.json')['clips'][cid]
        data = read(root/clip['result'])
        b, ab = (data['variants'][m]['window_decisions'] for m in ['B','AB'])
        def edges(d):
            return d['mapping'] if d['accepted'] else d.get('partial_mapping', {})
        diff = [w['id'] for w in ws if edges(b[w['id']]) != edges(ab[w['id']])]
        owners = {}
        for method in ('B', 'AB'):
            variant = data['variants'][method]
            owners[method] = {(s['frame'], s['mot_id']): player['id'] for player in variant['players']
                              for s in player['states'] if s['mot_id'] is not None}
        keys = owners['B'].keys() | owners['AB'].keys()
        different = [k for k in keys if owners['B'].get(k) != owners['AB'].get(k)]
        clip.update(different_windows=diff, windows=len(ws),
                    different_owned_observations=len(different),
                    different_named_slots=sum(k in owners['B'] and k in owners['AB'] for k in different),
                    different_binding=sum((k in owners['B']) != (k in owners['AB']) for k in different),
                    same_mapping_different_route=sum(edges(b[w['id']]) == edges(ab[w['id']])
                        and bool(edges(b[w['id']])) and ab[w['id']]['route'] == 'A' for w in ws))
        clips.append(clip)
        windows[cid] = ws
    save(root/'windows.json', dict(clips=windows))
    save(root/'results.json', dict(protocol=plan['protocol'], methods=plan['methods'], clips=clips, quality_approved=False))


def regression(root):
    from rally_occlusion_report import diagnostics
    plan = read(root/'plan.json')
    old = REPO/plan['anchor_experiment']
    old_plan = read(old/'plan.json')
    checks = {}
    anchors = []
    for meta in old_plan['clips']:
        cid = meta['id']
        actual = read(root/'clips'/cid/'result.json')
        prior = read(old/'clips'/cid/'result.json')
        anchors.append(actual)
        checks[cid] = {m:actual['variants'][m]==prior['variants'][m] for m in plan['methods']}
    refs = diagnostics({'clips':anchors},{**old_plan,'audit_only':{}})['references']
    owners = {(c['id'],m):{(s['frame'],s['mot_id']):p['id'] for p in v['players'] for s in p['states']
                          if s['mot_id'] is not None} for c in anchors for m,v in c['variants'].items()}
    targets = {}
    for method in ['B','AB']:
        men = owners['18949_r143',method]
        women = owners['16121_r001',method]
        targets[method] = dict(men80=all(men.get((f,8))=='L3' for f in (187,193,205)) and men.get((140,9))=='L3',
                women24=all(women.get((f,2))=='R1' and women.get((f,5))=='R4' for f in (164,169,180,195)))
    false_jump = {}
    men_clip = next(c for c in anchors if c['id']=='18949_r143')
    for m, v in men_clip['variants'].items():
        candidates = [e for p in v['players'] + v.get('unassigned',[]) for e in p['events'] if e['a'] <= 173 <= e['b']
                      and any(s['mot_id']==9 for s in p['states'][max(161,e['a']):min(180,e['b'])+1])]
        false_jump[m] = bool(candidates) and all(e['status']!='corrected' for e in candidates)
    save(root/'reference-regression.json', dict(variants_equal=checks,references=refs,targets=targets,d9_rejected=false_jump))
    if not (all(all(x.values()) for x in checks.values()) and all(all(x.values()) for x in targets.values()) and
            all(false_jump.values()) and all(all(v['preserved'] for v in r['methods'].values()) for r in refs)):
        raise ValueError('锚点对照或原参考回归，查看 reference-regression.json')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment', type=Path, required=True)
    parser.add_argument('--clip')
    parser.add_argument('stage', choices=['prepare','body','baseline','compile','aggregate','regression',*PROGRAMS])
    args = parser.parse_args()
    root = args.experiment.resolve()
    if args.stage in ('aggregate','regression'):
        return {'aggregate':aggregate,'regression':regression}[args.stage](root)
    cid = args.clip
    if not cid:
        parser.error('按片执行需要 --clip')
    if args.stage == 'prepare':
        setup(root,cid)
    elif args.stage == 'compile':
        compile_job(root,cid)
    elif read(root/'jobs'/cid/'plan.json')['frozen_model_evidence']:
        print('锚点复用已冻结的特征与决策', cid, args.stage)
    elif args.stage in PROGRAMS:
        run_model(root,cid,args.stage)
    else:
        {'baseline':baseline,'body':body}[args.stage](root,cid)


if __name__ == '__main__':
    main()
