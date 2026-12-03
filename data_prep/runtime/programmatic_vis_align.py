"""从 VIS 原始 XML 与完整录像生成比分观测和独立双时钟检索窗。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import xml.etree.ElementTree as ET

import cv2

from inspect_vis import inspect
from vis_reader import Reader
from vis_sampling import extract, load, probe, save
from vis_sequence import anomalies, match_path, skeleton, summarize, windows


def observe(reader, output, directory, frames):
    return [dict(reader.read(cv2.imread(str(directory/f['frame']))),pts=f['pts'],
                 frame=str((directory/f['frame']).relative_to(output))) for f in frames]


def run(video, raw, output, layout, camera=False):
    cv2.setNumThreads(1)
    output.mkdir(parents=True,exist_ok=True)
    profile=load(layout)
    summary=inspect(raw,output/'official')
    match=ET.parse(raw/'match.xml').find('.//VolleyballMatch')
    teams=[match.attrib['Team'+side+'Code'] for side in 'AB']
    reader=Reader(profile,teams)
    rallies=load(output/'official/rallies.json')
    states=skeleton(rallies)
    duration=probe(video)[2]
    coarse=output/'coarse'
    frames=extract(video,coarse,profile)
    learned=reader.learn_digits([coarse/f['frame'] for f in frames])
    obs=observe(reader,output,coarse,frames)
    match_path(states,obs)
    spans=windows(states,obs,duration,profile['wide_seconds'])
    save(output/'sampling.json',dict(learned=learned,windows=spans,coarse_frames=len(obs),
                                    coarse_rallies=len(summarize(states,obs)[1])))
    def dense(span):
        directory=output/'dense'/f'{span[0]}_{span[1]}'
        frames=extract(video,directory,profile,span)
        return observe(reader,output,directory,frames)
    with ThreadPoolExecutor(max_workers=2) as pool:
        for chunk in pool.map(dense,spans):
            obs.extend(chunk)
    by_pts={o['pts']:o for o in obs}
    obs=sorted(by_pts.values(),key=lambda o:o['pts'])
    match_path(states,obs)
    save(output/'observations.json',obs)
    save(output/'states.json',states)
    from vis_products import build_products
    build_products(output,rallies,summary,states,obs,duration,profile['wide_seconds'])
    if camera:
        from vis_camera import refine_products
        refine_products(video,output,duration)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ['video','raw','output']:
        p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--layout',type=Path,default=Path(__file__).with_name('layouts')/'vnl_2023_2024_bottom.json')
    p.add_argument('--camera',action='store_true',help='启用全场自学习主镜头和窄窗起点精修')
    args=p.parse_args()
    run(args.video,args.raw,args.output,args.layout,args.camera)
