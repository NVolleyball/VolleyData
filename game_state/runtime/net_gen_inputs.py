"""为已冻结的 VNL 泛化回合准备原片、MOT、WHAM 和接触缓存。"""
import argparse
import fcntl
import json
import os
import shutil
import subprocess
import threading
import time
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENV = ROOT / 'external-data/volley3d/envs'


def read(path):
    return json.loads(Path(path).read_text())


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f'.{os.getpid()}.{threading.get_ident()}.partial')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    tmp.replace(path)


def link(dest, src):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() or dest.is_symlink():
        if dest.resolve() != src.resolve():
            raise ValueError(f'输入位置已经指向另一资产 {dest}')
    else:
        dest.symlink_to(src.resolve())


def run(cmd, log, gpu=None):
    env = dict(os.environ, OMP_NUM_THREADS='3', OPENBLAS_NUM_THREADS='3', MKL_NUM_THREADS='3',
               TMPDIR=str(Path(os.environ['VOLLEY_TMP_ROOT'])/'vnl10'),
               TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD='1', OPENCV_FFMPEG_THREADS='2')
    if gpu is not None:
        env['CUDA_VISIBLE_DEVICES'] = str(gpu)
    Path(env['TMPDIR']).mkdir(parents=True, exist_ok=True)
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open('a') as f:
        print(json.dumps(list(map(str, cmd))), file=f, flush=True)
        subprocess.run(list(map(str, cmd)), env=env, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT, check=True)


def probe(video):
    raw = subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries',
                                   'stream=width,height,r_frame_rate,nb_frames','-of','json',video])
    s = json.loads(raw)['streams'][0]
    return dict(width=s['width'], height=s['height'], fps=float(Fraction(s['r_frame_rate'])),
                frames=int(s['nb_frames']))


def sources(root):
    data = Path(os.environ['VOLLEY_DATA_ROOT'])
    archive = data/'Archived/eval'
    shared = data/'shared_assets'
    cache = shared/'game_state_vnl10_20261203'
    pose = archive/'20261202_pose_motion_wham_mot'
    second = shared/'volley3d/rally_linkage_20261202'
    existing = read(archive/'20261202_ball_interaction_rally_linkage/inference-plan.json')
    offsets = {c['id']:c['pose_start_frame'] for c in existing['clips']}
    items = []
    for c in read(root/'plan.json')['clips']:
        cid = c['id']
        old = archive/'20261201_game_state_vnl_dual_baseline/clips'/cid
        video = old/'input.mp4' if old.exists() else cache/'video'/f'{cid}.mp4'
        mot = old/'deep-eiou/tracks.txt' if old.exists() else cache/'mot'/cid/'tracks.txt'
        wham = next((base/cid for base in (pose,second) if (base/cid/'run.json').is_file()), cache/'wham'/cid)
        old_contact = archive/'20261202_game_state_auto_grounding/contacts'/cid
        contacts = old_contact if old_contact.is_dir() else cache/'contacts'/cid
        items.append(dict(id=cid, video=str(video), mot=str(mot), wham=str(wham),
                          contacts=str(contacts), pose_start_frame=offsets.get(cid,0),
                          reuse_video=old.is_dir(), reuse_wham=wham.parent!=cache/'wham',
                          reuse_contacts=contacts==old_contact))
    return cache, items


def manifest(root):
    cache, clips = sources(root)
    audit = root/'upstream-decode.json'
    decoded = {v['id']:v['frames'] for v in read(audit)['clips']} if audit.is_file() else {}
    for c in clips:
        video = Path(c['video'])
        if video.is_file():
            c.update(probe(video))
            if c['id'] in decoded:
                if decoded[c['id']] != c['frames']:
                    raise ValueError(f'原片解码帧数已变化 {video}')
                c['decoded_frames'] = decoded[c['id']]
            link(root/'clips'/c['id']/'input.mp4',video)
            record = Path(c['wham'])/'run.json'
            c['pose_end_frame'] = c['pose_start_frame'] + (read(record)['frames'] if record.is_file() else c['frames']) - 1
        mot = Path(c['mot'])
        if mot.is_file():
            link(root/'clips'/c['id']/'tracks.txt',mot)
        c['mot_ready'] = mot.is_file()
        c['wham_ready'] = (Path(c['wham'])/'run.json').is_file() and read(Path(c['wham'])/'run.json')['status']=='completed'
        c['contacts_ready'] = c['reuse_contacts'] or (cache/'contact-runs'/c['id']/'output/manifest.json').is_file()
    write(root/'inputs.json',dict(protocol='vnl_net_occlusion_gen_v1', shared_cache=str(cache),clips=clips))
    return clips


def video_and_mot(root, cache, c, gpu):
    if c['reuse_video']:
        return
    cid = c['id']
    config = next(item for item in read(root/'plan.json')['clips'] if item['id']==cid)
    video = Path(c['video'])
    if not video.is_file():
        video.parent.mkdir(parents=True,exist_ok=True)
        tmp = video.with_suffix('.partial.mp4')
        run(['ffmpeg','-nostdin','-v','error','-y','-ss',config['start_seconds'],'-i',config['source_video'],
             '-t',config['duration_seconds'],'-an','-r',config['source_probe']['r_frame_rate'],'-c:v','libx264',
             '-preset','fast','-crf','18','-pix_fmt','yuv420p','-threads','4','-movflags','+faststart',tmp],
            root/'logs'/f'{cid}-extract.log')
        tmp.replace(video)
    link(root/'clips'/cid/'input.mp4',video)
    mot = Path(c['mot'])
    if not mot.is_file():
        out = root/'clips'/cid/'new-mot'
        frames = probe(video)['frames']
        run([ENV/'core/bin/python','-u',ROOT/'game_state/runtime/run.py','--video',video,
             '--output',out,'--frames',frames], root/'logs'/f'{cid}-mot.log',gpu)
        if read(out/'result.json')['frames'] != frames:
            raise ValueError(f'{cid} 跟踪输出帧数不完整')
        mot.parent.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(out,mot.parent)
    link(root/'clips'/cid/'tracks.txt',mot)


def compute(root, cache, c, gpu):
    import numpy as np
    cid = c['id']
    video, mot, wham = (Path(c[k]) for k in ('video','mot','wham'))
    info = probe(video)
    if not c['reuse_wham'] and not ((wham/'run.json').exists() and read(wham/'run.json')['status']=='completed'):
        rows = np.loadtxt(mot,delimiter=',',ndmin=2)
        obs = [dict(frame=int(r[0])-1,mot_id=int(r[1]),bbox_xyxy=[r[2],r[3],r[2]+r[4],r[3]+r[5]]) for r in rows]
        config = {'visibility_threshold':.3,'minimum_joints':6,'minimum_segment_frames':2,
                  'frames':info['frames'],'target_ids':sorted(set(int(r[1]) for r in rows)), 'observations':obs}
        write(wham/'mot-input.json',config)
        run([ENV/'wham/bin/python','-u',ROOT/'game_state/runtime/net_gen_wham.py','--video',video,
             '--output',wham,'--mot-input',wham/'mot-input.json'], root/'logs'/f'{cid}-wham.log',gpu)
    if c['reuse_contacts']:
        return
    replay = cache/'contact-runs'/cid
    contacts = Path(c['contacts'])
    contacts.mkdir(parents=True,exist_ok=True)
    link(replay/'source'/cid,wham)
    link(replay/'output'/cid,contacts)
    run_info = read(wham/'run.json')
    if run_info['status'] != 'completed':
        raise ValueError(f'{cid} 的 WHAM 尚未结束')
    write(replay/'source/plan.json',{'clips':[dict(id=cid,start_frame=c['pose_start_frame'],
          end_frame=c['pose_start_frame']+run_info['frames']-1,fps=run_info['fps'])]})
    if not (replay/'output/manifest.json').is_file():
        run([ENV/'wham/bin/python','-u',ROOT/'pose_motion/runtime/export_wham_contacts.py','--source',
             replay/'source','--output',replay/'output'],root/'logs'/f'{cid}-contacts.log',gpu)


def verify(root):
    """核对全片解码、MOT 帧源、WHAM 连续段与接触重放的完整性。"""
    cache, clips = sources(root)
    media, body = [], []
    for c in clips:
        cid = c['id']
        raw = subprocess.check_output(['ffprobe','-threads','2','-v','error','-select_streams','v:0',
                                       '-count_frames','-show_entries','stream=nb_read_frames,codec_name',
                                       '-of','json',c['video']])
        stream = json.loads(raw)['streams'][0]
        frames = int(stream['nb_read_frames'])
        mot = Path(c['mot'])
        result = read(mot.parent/'result.json')
        with mot.open() as f:
            rows = sum(1 for _ in f)
        if frames != probe(Path(c['video']))['frames'] or frames != result['frames'] or rows != result['track_rows']:
            raise ValueError(f'{cid} 的原片、预测帧计数或轨迹总数不一致')
        media.append(dict(id=cid,frames=frames,codec=stream['codec_name'],mot_rows=rows,
                          metadata_matches_decoded=True))
        front = read(Path(c['wham'])/'frontend.json')['segments']
        expected = {s['segment_id']:len(s['frames']) for s in front}
        target = Path(c['contacts'])
        replay = target.parent/'manifest.json' if c['reuse_contacts'] else cache/'contact-runs'/cid/'output/manifest.json'
        segment_rows = next(v for v in read(replay)['clips'] if v['id']==cid)['segments']
        if expected != {s['segment_id']:s['frames'] for s in segment_rows} or any(
                not (target/f'contact-{sid}.npz').is_file() for sid in expected):
            raise ValueError(f'{cid} 的接触段不完整')
        body.append(dict(id=cid,segments=len(expected),pose_rows=sum(expected.values()),
                         max_mesh_replay_deviation_m=max(s['mesh_replay_max_abs_m'] for s in segment_rows)))
    write(root/'upstream-decode.json',dict(clips=media,frames=sum(v['frames'] for v in media)))
    write(root/'upstream-body-verification.json',dict(clips=body,pose_rows=sum(v['pose_rows'] for v in body),
                                                    segments=sum(v['segments'] for v in body)))
    manifest(root)


def monitor(root):
    while True:
        clips = sources(root)[1]
        gpu = subprocess.run(['nvidia-smi','--query-gpu=index,name,memory.used,utilization.gpu',
                              '--format=csv,noheader'],capture_output=True,text=True)
        sample = dict(unix=time.time(),loadavg=os.getloadavg(),gpu=gpu.stdout.splitlines(),
                      mot_ready=[c['id'] for c in clips if Path(c['mot']).is_file()],
                      wham_ready=[c['id'] for c in clips if (Path(c['wham'])/'run.json').is_file()
                                  and read(Path(c['wham'])/'run.json')['status']=='completed'])
        with (root/'resources.jsonl').open('a') as f:
            f.write(json.dumps(sample,ensure_ascii=False)+'\n')
        time.sleep(300)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--experiment',type=Path,required=True)
    p.add_argument('stage',choices=['manifest','mot','compute','monitor','verify'])
    p.add_argument('--gpu',type=int)
    p.add_argument('--clip',action='append')
    a = p.parse_args()
    root = a.experiment.resolve()
    if a.stage == 'monitor':
        monitor(root)
    elif a.stage == 'verify':
        verify(root)
    elif a.stage == 'manifest':
        manifest(root)
    else:
        cache, items = sources(root)
        for c in items:
            if a.clip and c['id'] not in a.clip:
                continue
            if a.stage == 'mot':
                video_and_mot(root, cache,c,a.gpu)
            else:
                lock = cache/'locks'/f'{c["id"]}.lock'
                lock.parent.mkdir(parents=True,exist_ok=True)
                with lock.open('a') as f:
                    fcntl.flock(f,fcntl.LOCK_EX)
                    compute(root,cache,c,a.gpu)
