"""执行固定 WHAM 官方视频 demo，记录模式、完整性与原始结果。"""
import argparse
import json
import os
import runpy
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UPSTREAM = ROOT / 'external-data/volley3d/runtime/WHAM'

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--video', type=Path, required=True)
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--mode', choices=['local', 'global'], default='local')
    ap.add_argument('--calib', type=Path)
    ap.add_argument('--tracking-cache',type=Path,help='同一视频的已验证 WHAM tracking_results.pth')
    ap.add_argument('--slam-cache',type=Path,help='wham_slam.py 输出的同一视频 slam_results.pth')
    ap.add_argument('--validate-only',action='store_true',help='仅重新验证既有完整输出，不重跑模型或渲染')
    ap.add_argument('--mot-input', type=Path, help='冻结的逐帧 MOT 框与目标身份 JSON；替换官方检测追踪前端')
    args = ap.parse_args()
    video, output = args.video.resolve(), args.output.resolve()
    calibration = args.calib.resolve() if args.calib else None
    mot_input = args.mot_input.resolve() if args.mot_input else None
    output.mkdir(parents=True, exist_ok=True)
    if 'TMPDIR' not in os.environ:
        os.environ['TMPDIR'] = str(Path(os.environ['VOLLEY_TMP_ROOT']) / 'wham-runtime')
    os.environ.setdefault('MPLCONFIGDIR', str(output / 'mpl-cache'))
    os.environ.setdefault('YOLO_CONFIG_DIR', str(output / 'yolo-settings'))
    # 仅本进程中的已固定官方 checkpoint 使用旧版 pickle 加载协议。
    os.environ['TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD'] = '1'
    os.environ.setdefault('OMP_NUM_THREADS', '4')
    os.environ.setdefault('OPENBLAS_NUM_THREADS', '4')
    for key in ['TMPDIR', 'MPLCONFIGDIR', 'YOLO_CONFIG_DIR']:
        Path(os.environ[key]).mkdir(parents=True, exist_ok=True)
    import cv2
    import numpy as np
    import torch
    import joblib
    torch.set_num_threads(4)
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise ValueError(f'不能读取视频：{video}')
    frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = cap.get(cv2.CAP_PROP_FPS)
    width, height = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()
    record = {'video':str(video),'frames':frames,'fps':fps,'width':width,'height':height,
              'mode':args.mode,'flip_eval':True,'smplify':False,'quality_approved':False,
              'camera_intrinsics':'WHAM 人体投影沿用官方 CLIFF 焦距估计；SLAM 可单独使用给定标定',
              'slam_calibration':str(calibration) if calibration else None,
              'validation_only':args.validate_only,
              'mot_input':str(mot_input) if mot_input else None,
              'started_unix':time.time(),'status':'running'}
    state = output / 'run.json'
    if state.exists():
        previous = json.loads(state.read_text())
        if any(previous.get(k) != record[k] for k in ['video','frames','fps','mode','mot_input']):
            raise ValueError('输出目录已有不同输入或模式；请换新目录以免混用缓存')
    state.write_text(json.dumps(record, ensure_ascii=False, indent=2),encoding='utf-8')
    if args.tracking_cache or args.slam_cache:
        if not (args.tracking_cache and args.slam_cache and args.mode == 'global'):
            raise ValueError('global 缓存复用须同时指定 tracking-cache 与 slam-cache')
        tracking=args.tracking_cache.resolve();slam=args.slam_cache.resolve()
        tracking_info=json.loads((tracking.parent.parent/'run.json').read_text())
        slam_info=json.loads((slam.parent/'slam-run.json').read_text())
        assert tracking_info['video']==slam_info['video']==str(video)
        assert tracking_info['status']==slam_info['status']=='completed'
        assert slam_info.get('calib') == (str(calibration) if calibration else None)
        destination=output/video.stem;destination.mkdir(exist_ok=True)
        for src in [tracking,slam]:
            link=destination/src.name
            if not link.exists():link.symlink_to(src)
        record['reused_preprocessing']={'tracking':str(tracking),'slam':str(slam)}
    stop = threading.Event()
    def monitor():
        while not stop.is_set():
            sample = {'time':time.time()}
            try:
                sample['gpu'] = subprocess.check_output(['nvidia-smi','--query-gpu=index,memory.used,utilization.gpu','--format=csv,noheader'],text=True)
                sample['loadavg'] = os.getloadavg()
                with (output / 'resources.jsonl').open('a') as f:
                    f.write(json.dumps(sample)+'\n')
            except Exception as exc:
                print('资源采样失败：', exc, flush=True)
            stop.wait(300)
    thread = threading.Thread(target=monitor, daemon=True)
    thread.start()
    sys.path[:0] = [str(UPSTREAM), str(UPSTREAM / 'third-party/ViTPose')]
    os.chdir(UPSTREAM)
    try:
        if mot_input:
            from mot_frontend import make_detector
            import lib.models.preproc.detector as detector_module
            detector_module.DetectionModel = make_detector(mot_input, output / 'frontend.json', frames)
        if args.mode == 'global':
            # 不允许官方 demo 的宽泛 except 将 global 请求静默降为 local。
            from lib.models.preproc.slam import SLAMModel
        sys.argv = ['demo.py','--video',str(video),'--output_pth',str(output),'--save_pkl','--visualize']
        if args.mode == 'local':
            sys.argv.append('--estimate_local_only')
        if calibration:
            sys.argv.extend(['--calib',str(calibration)])
        if not args.validate_only:
            runpy.run_path(str(UPSTREAM / 'demo.py'), run_name='__main__')
        result_dir = output / video.stem
        results = joblib.load(result_dir / 'wham_output.pkl')
        if not results:
            raise RuntimeError('没有任何有效人物轨迹')
        subjects = []
        covered = set()
        joint_regressor = np.load(UPSTREAM / 'dataset/body_models/J_regressor_wham.npy')
        for sid, val in results.items():
            ids = np.asarray(val['frame_ids'])
            for key, array in val.items():
                if not np.isfinite(np.asarray(array)).all():
                    raise ValueError(f'人物 {sid} 的 {key} 存在非有限值')
            assert val['verts'].shape == (len(ids), 6890, 3)
            assert (np.diff(ids) > 0).all() and ids.min() >= 0 and ids.max() < frames
            joints = np.einsum('jv,fvc->fjc', joint_regressor, val['verts'])
            np.savez_compressed(result_dir / f'joints-camera-{sid}.npz', joints=joints, frame_ids=ids,
                                wrists=joints[:, [9,10]], ankles=joints[:, [15,16]])
            covered.update(ids.tolist())
            subjects.append({'id':int(sid),'frames':len(ids),'first_frame':int(ids.min()),'last_frame':int(ids.max())})
        cap = cv2.VideoCapture(str(result_dir / 'output.mp4'))
        rendered = 0
        while cap.read()[0]:
            rendered += 1
        cap.release()
        assert rendered == frames, f'渲染帧数 {rendered} != 输入帧数 {frames}'
        record.update(status='completed',subjects=subjects,covered_frames=len(covered),rendered_frames=rendered,
                      result_dir=str(result_dir),all_values_finite=True)
    except BaseException as exc:
        record.update(status='failed',error=repr(exc))
        raise
    finally:
        stop.set()
        thread.join(timeout=3)
        record.update(finished_unix=time.time(),elapsed_seconds=time.time()-record['started_unix'])
        state.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')

if __name__ == '__main__':
    main()
