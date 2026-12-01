"""排查转播误判是否由批处理、半精度或 SDPA 引起；不改变模型标签。"""
import argparse
import json
import os
from pathlib import Path
import sys

import cv2
import numpy as np
import torch
from transformers import VideoMAEForVideoClassification, VideoMAEImageProcessor

from stream_analytics import iter_windows, write_json


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--experiment',type=Path,required=True)
    a=p.parse_args()
    root=a.experiment
    plan=json.loads((root/'plan.json').read_text())
    samples=json.loads((root/'samples.json').read_text())
    selected={'women-00','women-04','women-07','men-00','men-05','men-08'}
    torch.set_num_threads(4)
    cv2.setNumThreads(1)
    processor=VideoMAEImageProcessor.from_pretrained(plan['model_dir'],local_files_only=True)
    inputs={}
    for s in samples:
        if s['id'] in selected:
            _,frames=next(iter_windows(plan['videos'][s['match']],s['start_frame'],s['start_frame']+30,30))
            inputs[s['id']]=processor(frames,return_tensors='pt')['pixel_values']
    results=[]
    for dtype,attention in [(torch.float16,'sdpa'),(torch.float32,'sdpa'),(torch.float32,'eager')]:
        model,loading=VideoMAEForVideoClassification.from_pretrained(plan['model_dir'],
            torch_dtype=dtype,attn_implementation=attention,local_files_only=True,output_loading_info=True)
        model=model.to('cuda').eval()
        outputs=[]
        with torch.inference_mode():
            for sid,pixels in inputs.items():
                logits=model(pixel_values=pixels.to(device='cuda',dtype=dtype)).logits.float()
                probs=logits.softmax(-1)[0]
                outputs.append(dict(id=sid,logits=logits[0].cpu().tolist(),probabilities=probs.cpu().tolist(),
                                    state=model.config.id2label[int(probs.argmax())]))
        results.append(dict(dtype=str(dtype),attention=attention,loading=loading,
                            classifier_weight_absmax=float(model.classifier.weight.abs().max()),
                            classifier_bias=model.classifier.bias.detach().float().cpu().tolist(),outputs=outputs))
        del model
        torch.cuda.empty_cache()
    # 再直接调用已适配的作者模块；输入恢复为 BGR，避免自写入口掩盖偏差。
    cache=Path(__file__).resolve().parents[2]/'external-data/temporal_events/cache'
    os.environ.setdefault('YOLO_CONFIG_DIR',str(cache/'ultralytics'))
    os.environ.setdefault('MPLCONFIGDIR',str(cache/'matplotlib'))
    sys.path.insert(0,str(Path(__file__).parent/'_upstream'))
    from ml_manager.models.GameStatusClassifierModule import GameStatusClassifierModule
    upstream=GameStatusClassifierModule(plan['model_dir'],device='cuda')
    outputs=[]
    for s in samples:
        if s['id'] not in selected:
            continue
        cap=cv2.VideoCapture(plan['videos'][s['match']],cv2.CAP_FFMPEG,[cv2.CAP_PROP_N_THREADS,2])
        cap.set(cv2.CAP_PROP_POS_FRAMES,s['start_frame'])
        frames=[]
        for _ in range(30):
            ok,frame=cap.read()
            if not ok:raise ValueError('解码失败')
            frames.append(frame)
        cap.release()
        state,confidence=upstream._infer(upstream._preprocess(frames))
        outputs.append(dict(id=s['id'],state=state.name,confidence=confidence))
    write_json(root/'diagnostics.json',dict(purpose='技术排错，非新方法评分，不重映射标签',variants=results,upstream_module=outputs))
    print(json.dumps(results,ensure_ascii=False))


if __name__=='__main__':main()
