"""复用WHAM前端缓存，重放运动网络并导出原demo未保存的四足接触分数。"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UPSTREAM = ROOT/'external-data/volley3d/runtime/WHAM'


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--source',type=Path,required=True,help='WHAM-MOT完整实验目录')
    ap.add_argument('--output',type=Path,required=True)
    args=ap.parse_args()
    source,output=args.source.resolve(),args.output.resolve()
    output.mkdir(parents=True,exist_ok=True)
    os.environ['TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD']='1'
    import joblib
    import numpy as np
    import torch
    torch.set_num_threads(4)
    sys.path.insert(0,str(UPSTREAM))
    os.chdir(UPSTREAM)
    from configs.config import get_cfg_defaults
    from lib.models import build_network,build_body_model
    from lib.data.datasets import CustomDataset
    from lib.utils.imutils import avg_preds
    cfg=get_cfg_defaults();cfg.merge_from_file('configs/yamls/demo.yaml')
    if not Path(cfg.TRAIN.CHECKPOINT).exists():raise FileNotFoundError(cfg.TRAIN.CHECKPOINT)
    model=build_network(cfg,build_body_model(cfg.DEVICE,cfg.TRAIN.BATCH_SIZE*cfg.DATASET.SEQLEN))
    model.eval()
    plan=json.loads((source/'plan.json').read_text())
    manifest={'source':str(source),'checkpoint':str(Path(cfg.TRAIN.CHECKPOINT).resolve()),
              'mode':'local','flip_eval':True,'contact_order':['左足点1','左足点2','右足点1','右足点2'],
              'quality_approved':False,'clips':[]}
    for clip in plan['clips']:
        cid=clip['id'];start=time.time();cache=source/cid/cid
        target=output/cid;target.mkdir(exist_ok=True)
        run=json.loads((source/cid/'run.json').read_text())
        assert run['mode']=='local' and run['flip_eval'] and not run['smplify']
        tracks=joblib.load(cache/'tracking_results.pth')
        old=joblib.load(cache/'wham_output.pkl')
        dataset=CustomDataset(cfg,tracks,joblib.load(cache/'slam_results.pth'),run['width'],run['height'],clip['fps'])
        rows=[]
        with torch.no_grad():
            for subj in range(len(dataset)):
                sid,x,inits,features,mask,init_root,angvel,ids,kwargs=dataset.load_data(subj,True)
                flip=model(x,inits,features,mask=mask,init_root=init_root,cam_angvel=angvel,return_y_up=True,**kwargs)
                sid,x,inits,features,mask,init_root,angvel,ids,kwargs=dataset.load_data(subj)
                pred=model(x,inits,features,mask=mask,init_root=init_root,cam_angvel=angvel,return_y_up=True,**kwargs)
                pose,shape=avg_preds(pred['pose'].squeeze(0).reshape(-1,24,6),pred['betas'].squeeze(0),
                                     flip['pose'].squeeze(0).reshape(-1,24,6),flip['betas'].squeeze(0))
                contact=(flip['contact'][...,[2,3,0,1]]+pred['contact'])/2
                model.pred_pose=pose.reshape(-1,144).view_as(model.pred_pose)
                model.pred_shape=shape.view_as(model.pred_shape)
                model.pred_contact=contact.view_as(model.pred_contact)
                pred=model.refine_trajectory(model.forward_smpl(**kwargs),angvel,return_y_up=True)
                verts=(pred['verts_cam']+pred['trans_cam'].unsqueeze(1)).cpu().numpy()
                assert np.array_equal(ids,old[sid]['frame_ids'])
                difference=float(np.abs(verts-old[sid]['verts']).max())
                if difference>1e-3:raise ValueError(f'{cid}/{sid}网格重放偏差{difference}')
                values=contact.cpu().numpy().reshape(-1,4)
                assert values.shape==(len(ids),4) and np.isfinite(values).all()
                # 官方contact为直接回归分数，可能略超[0,1]，原修正以0.5阈值使用。
                # 保留原值，不误加sigmoid；可视化时再裁剪显示范围。
                np.savez_compressed(target/f'contact-{sid}.npz',contact=values,frame_ids=ids,
                                    feet_camera=verts[:,[3216,3387,6617,6787]])
                rows.append({'segment_id':int(sid),'frames':len(ids),'mesh_replay_max_abs_m':difference,
                             'contact_min':float(values.min()),'contact_max':float(values.max())})
                print(json.dumps({'clip':cid,**rows[-1]}),flush=True)
        manifest['clips'].append({'id':cid,'start_frame':clip['start_frame'],'end_frame':clip['end_frame'],
                                  'fps':clip['fps'],'segments':rows,'elapsed_seconds':time.time()-start})
        (output/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')


if __name__=='__main__':main()
