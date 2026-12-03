"""共享冻结输入的分片调度器。各 GPU 的模型任务串行，CPU 运动重建可并行。"""
import argparse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import os
from pathlib import Path
from queue import Queue
import subprocess
import sys
import time

from net_ab_experiment import read, save


def stages(anchor):
    if anchor:
        return {'prepare': (), 'compile': ('prepare',)}
    return {'prepare': (), 'pose': ('prepare',), 'features': ('prepare',), 'body': ('prepare',),
            'sam': ('pose',), 'parts': ('pose',), 'baseline': ('body','features'),
            'compile': ('baseline','sam','parts')}


def execute(root, cid, stage, devices):
    gpu = devices.get() if devices is not None else None
    env = dict(os.environ, TMPDIR=os.environ['VOLLEY_TMP_ROOT'], OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1',
               OMP_NUM_THREADS='2', OPENCV_FFMPEG_THREADS='2', TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD='1',
               MPLCONFIGDIR=str(Path(os.environ['VOLLEY_TMP_ROOT'])/'net-gen-mpl'))
    if gpu is not None:
        env['CUDA_VISIBLE_DEVICES'] = str(gpu)
    start = time.time()
    log = root/'logs'/f'{cid}-{stage}.log'
    print(cid, stage, '开始', gpu, flush=True)
    try:
        with log.open('a') as out:
            subprocess.run([sys.executable,str(Path(__file__).with_name('net_gen_experiment.py')),
                            '--experiment',str(root),'--clip',cid,stage],env=env,stdout=out,stderr=subprocess.STDOUT,check=True)
        save(root/'jobs'/cid/'completed'/f'{stage}.json', dict(stage=stage,start=start,end=time.time(),gpu=gpu))
        print(cid,stage,'完成',round(time.time()-start,1),flush=True)
    finally:
        if gpu is not None:
            devices.put(gpu)


def run(root, selected, gpu_ids, resume):
    plan = read(root/'plan.json')
    old = Path(__file__).resolve().parents[2]/plan['anchor_experiment']
    anchors = {c['id'] for c in read(old/'plan.json')['clips']}
    deps = {(c['id'],s): {(c['id'],d) for d in parents} for c in plan['clips']
            if not selected or c['id'] in selected for s,parents in stages(c['id'] in anchors).items()}
    if not deps:
        raise ValueError('没有匹配的冻结回合')
    devices = Queue()
    for device in gpu_ids:
        devices.put(device)
    done = {k for k in deps if resume and (root/'jobs'/k[0]/'completed'/f'{k[1]}.json').exists()}
    pending = set(deps)-done
    running, failed = {}, set()
    with ThreadPoolExecutor(max_workers=8) as cpu, ThreadPoolExecutor(max_workers=len(gpu_ids)) as cuda:
        while pending or running:
            for k in sorted(pending.copy()):
                if deps[k] & failed:
                    pending.remove(k)
                    failed.add(k)
                elif deps[k] <= done:
                    gpu = k[1] in ('pose','features','parts','sam')
                    fut = (cuda if gpu else cpu).submit(execute, root, *k, devices if gpu else None)
                    running[fut] = k
                    pending.remove(k)
            if running:
                finished, _ = wait(running, return_when=FIRST_COMPLETED)
                for fut in finished:
                    key = running.pop(fut)
                    if fut.exception() is not None:
                        print('阶段失败',key,fut.exception(),flush=True)
                        failed.add(key)
                    else:
                        done.add(key)
    if failed:
        raise RuntimeError(f'未完成阶段 {sorted(failed)}')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--experiment', type=Path, required=True)
    p.add_argument('--clip', action='append')
    p.add_argument('--gpus', type=int, nargs='+', required=True)
    p.add_argument('--resume', action='store_true', help='沿用本轮相同几何、配置与代码的已完成阶段')
    args = p.parse_args()
    run(args.experiment.resolve(), args.clip, args.gpus, args.resume)
