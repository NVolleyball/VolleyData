"""单独运行 WHAM 的 DPVO 预处理，以便与同一输入的图像特征缓存复用。"""
import argparse
import json
import os
import sys
import time
import faulthandler
from pathlib import Path

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--video', type=Path, required=True)
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--calib', type=Path)
    args = ap.parse_args()
    faulthandler.dump_traceback_later(120, repeat=True)
    video, output = args.video.resolve(), args.output.resolve()
    calib = str(args.calib.resolve()) if args.calib else None
    output.mkdir(parents=True, exist_ok=True)
    os.environ['TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD'] = '1'
    os.environ.setdefault('MPLCONFIGDIR', str(output / 'mpl-cache'))
    if 'TMPDIR' not in os.environ:
        os.environ['TMPDIR'] = str(Path(os.environ['VOLLEY_TMP_ROOT']) / 'wham-runtime')
    upstream = Path(__file__).resolve().parents[2] / 'external-data/volley3d/runtime/WHAM'
    sys.path.insert(0,str(upstream))
    os.chdir(upstream)
    import cv2
    import torch
    import numpy as np
    import joblib
    from lib.models.preproc.slam import SLAMModel
    torch.set_num_threads(4)
    torch.manual_seed(0)
    np.random.seed(0)
    cap=cv2.VideoCapture(str(video))
    length=int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    w,h=cap.get(cv2.CAP_PROP_FRAME_WIDTH),cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
    cap.release()
    started=time.time()
    record={'video':str(video),'calib':calib,'frames':length,'seed':0,'status':'running'}
    state=output/'slam-run.json'
    state.write_text(json.dumps(record,indent=2))
    try:
        slam=SLAMModel(str(video),str(output),w,h,calib)
        with torch.no_grad():
            for frame in range(length):
                slam.track()
                if frame<10 or frame%60==0:print(f'SLAM {frame+1}/{length}',flush=True)
            trajectory=slam.process()
        assert trajectory.shape==(length,7) and np.isfinite(trajectory).all()
        joblib.dump(trajectory,output/'slam_results.pth')
        record.update(status='completed',shape=list(trajectory.shape),all_values_finite=True)
    except BaseException as exc:
        record.update(status='failed',error=repr(exc))
        if 'slam' in locals() and slam.reader.is_alive():
            slam.reader.terminate()
            slam.reader.join()
        raise
    finally:
        faulthandler.cancel_dump_traceback_later()
        record['elapsed_seconds']=time.time()-started
        state.write_text(json.dumps(record,indent=2))

if __name__=='__main__':
    main()
