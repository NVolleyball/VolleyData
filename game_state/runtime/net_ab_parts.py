"""由干净段两端的正负姿态提示提取 KPR 部位向量，限局部守恒排列。"""
import argparse
import itertools
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np


PART_JOINTS = ((0, 1, 2, 3, 4), (5, 7, 9), (6, 8, 10), (5, 6, 11, 12),
               (13, 15), (14, 16), (15,), (16,))


def read(path):
    return json.loads(path.read_text())


def write(path, data):
    tmp = path.with_suffix(".partial")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    tmp.replace(path)


def unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-8)


def crop_prompt(keypoints, bounds, threshold):
    """裁片外坐标置无效；不把边缘裁外的队友关节夹回目标上。"""
    p = np.array(keypoints, dtype=np.float32, copy=True)
    x, y, xmax, ymax = bounds
    valid = (np.isfinite(p).all(axis=1) & (p[:, 0] >= x) & (p[:, 0] < xmax)
             & (p[:, 1] >= y) & (p[:, 1] < ymax) & (p[:, 2] >= threshold))
    p[:, :2] -= [x, y]
    p[~valid] = 0
    return p


def make_sample(frame, obs, same_frame, poses, cfg):
    f, m = obs["frame"], obs["mot_id"]
    if obs["untrusted"] or (f, m) not in poses:
        return None
    h, w = frame.shape[:2]
    base_w, base_h = cfg["source_bbox_shape"]
    x, y, bw, bh = np.array(obs["bbox"]) * [w/base_w, h/base_h, w/base_w, h/base_h]
    bounds = (max(0, int(np.floor(x))), max(0, int(np.floor(y))),
              min(w, int(np.ceil(x+bw))), min(h, int(np.ceil(y+bh))))
    x0, y0, x1, y1 = bounds
    if x1 <= x0 or y1 <= y0:
        return None
    threshold = cfg["min_keypoint_confidence"]
    pos = crop_prompt(poses[f, m], bounds, threshold)
    if np.count_nonzero(pos[:, 2]) < 3:
        return None
    negatives = []
    for neighbor in same_frame:
        key = (f, neighbor["mot_id"])
        if key == (f, m) or key not in poses:
            continue
        neg = crop_prompt(poses[key], bounds, threshold)
        if neg[:, 2].any():
            negatives.append(neg)
    return dict(image=cv2.cvtColor(frame[y0:y1, x0:x1], cv2.COLOR_BGR2RGB),
                keypoints_xyc=pos, negative_kps=np.array(negatives, np.float32).reshape(-1, 17, 3))


def load_network(source, checkpoint):
    import timm
    import torch

    sys.path.insert(0, str(source.resolve()))
    from torchreid import models
    from torchreid.tools.feature_extractor import KPRFeatureExtractor

    ckpt = torch.load(checkpoint, map_location="cpu", weights_only=False)
    cfg = ckpt["config"]
    cfg.use_gpu = True
    cfg.model.pretrained = False
    cfg.model.kpr.test_embeddings = ["parts"]
    if not (cfg.model.kpr.keypoints.enabled and cfg.model.kpr.keypoints.use_negative_keypoints
            and cfg.model.promptable_trans.masks_prompting and not cfg.model.promptable_trans.disable_inference_prompting):
        raise ValueError("检查点未启用正/负关键点提示")
    state = {k.removeprefix("module."): v for k, v in ckpt["state_dict"].items()}
    num_ids = state["global_identity_classifier.classifier.weight"].shape[0]
    # 上游会重复下载 ImageNet 初始化；本任务严格装入整个已训练 KPR checkpoint。
    timm_create = timm.create_model
    def from_checkpoint(*args, **kwargs):
        kwargs["pretrained"] = False
        return timm_create(*args, **kwargs)
    with patch.object(timm, "create_model", side_effect=from_checkpoint):
        model = models.build_model(name=cfg.model.name, num_classes=num_ids, config=cfg,
                                   loss=cfg.loss.name, pretrained=False, use_gpu=True, cam_num=0, view=0)
    model.load_state_dict(state, strict=True)
    model = torch.nn.DataParallel(model.cuda()).eval()
    extractor = KPRFeatureExtractor(cfg, image_size=(cfg.data.height, cfg.data.width),
                                    pixel_mean=cfg.data.norm_mean, pixel_std=cfg.data.norm_std,
                                    verbose=False, model=model)
    return extractor


def endpoint(frames, mid, features, cfg):
    samples = [features[f, mid] for f in frames if (f, mid) in features]
    if len(samples) < cfg["min_samples_per_endpoint"]:
        return None
    vec = np.stack([s[0] for s in samples])
    vis = np.stack([s[1] for s in samples])
    return unit((unit(vec)*vis[:, :, None]).sum(axis=0)), vis.mean(axis=0)


def ground_anchors(frames, mids, lookup):
    # 同组公共时刻上的地面观测才构成距离矩阵；独立外观采样的时刻不能改变可达门限。
    common = [f for f in frames if all((f,m) in lookup and not lookup[f,m].get("untrusted",False)
              and np.isfinite(lookup[f,m]["xy"]).all() for m in mids)]
    if not common:
        return None
    positions = [np.median([lookup[f,m]["xy"] for f in common], axis=0) for m in mids]
    return np.asarray(positions), float(np.median(common)), common


def local_decision(window, lookup, features, fps, cfg, galleries=None):
    pre, post = window["incoming"], window["outgoing"]
    result = dict(accepted=False, mapping={}, reason=window["reason"], incoming=pre, outgoing=post)
    if not window["eligible"]:
        return result
    n = len(pre)
    if n not in range(2, cfg["max_group_size"]+1) or len(post) != n or len(set(pre)) != n or len(set(post)) != n:
        return dict(result, reason="non_closed_group")
    if galleries is None:
        galleries = {"before":{m:window["before"] for m in pre}, "after":{m:window["after"] for m in post}}
    lhs = [endpoint(galleries["before"][m], m, features, cfg) for m in pre]
    rhs = [endpoint(galleries["after"][m], m, features, cfg) for m in post]
    if any(s is None for s in lhs+rhs):
        return dict(result, reason="insufficient_trusted_pose_samples")
    start = ground_anchors(window["before"], pre, lookup)
    end = ground_anchors(window["after"], post, lookup)
    if start is None or end is None or start[1] >= end[1]:
        return dict(result, reason="insufficient_common_ground_anchors")
    result["ground_anchors"] = {"before":start[2], "after":end[2], "dt_seconds":(end[1]-start[1])/fps}
    limit = cfg["ground_tolerance_m"] + cfg["max_speed_mps"]*result["ground_anchors"]["dt_seconds"]
    app = np.full((n, n), np.inf)
    distance = np.zeros((n, n))
    combined = np.full_like(app, np.inf)
    for i, (a, av) in enumerate(lhs):
        for j, (b, bv) in enumerate(rhs):
            weights = np.minimum(av, bv)
            mask = weights >= cfg["min_part_visibility"]
            distance[i, j] = np.linalg.norm(start[0][i]-end[0][j])
            if np.count_nonzero(mask) < cfg["min_visible_parts"]:
                continue
            cosine = np.clip(np.sum(a*b, axis=-1), -1, 1)
            app[i, j] = np.average(1-cosine[mask], weights=weights[mask])
            if distance[i, j] <= limit and app[i, j] <= cfg["max_appearance_distance"]:
                combined[i, j] = app[i, j] + cfg["motion_weight"]*distance[i, j]/limit
    def matrix(a):
        return [[float(v) if np.isfinite(v) else None for v in row] for row in a]
    result.update(pre_visibility=[a[1].tolist() for a in lhs], post_visibility=[b[1].tolist() for b in rhs],
                  appearance=matrix(app), distance_m=matrix(distance), combined=matrix(combined))
    options = list(itertools.permutations(range(n)))
    rows = np.arange(n)
    ranked = sorted((float(combined[rows, p].mean()), p) for p in options)
    best, perm = ranked[0]
    if not np.isfinite(best):
        return dict(result, reason="no_reachable_visible_permutation")
    best_app = app[rows, perm].mean()
    visual_margin = min(app[rows, p].mean() for p in options if p != perm) - best_app
    margin = ranked[1][0]-best
    result.update(margin=float(margin) if np.isfinite(margin) else None,
                  appearance_margin=float(visual_margin) if np.isfinite(visual_margin) else None,
                  best_cost=best, best_permutation=[post[j] for j in perm])
    if margin < cfg["min_assignment_margin"]:
        return dict(result, reason="ambiguous_permutation")
    changed = any(pre[i] != post[j] for i, j in enumerate(perm))
    if changed and (not np.isfinite(visual_margin) or visual_margin < cfg["min_appearance_margin_for_swap"]):
        return dict(result, reason="appearance_does_not_confirm_change")
    return dict(result, accepted=True, mapping={str(pre[i]):post[j] for i, j in enumerate(perm)},
                reason="local_part_and_motion_match")


def segment_frames(window, frames_field, mid, windows, lookup, radius):
    seed = window[frames_field]
    if not seed:
        return []
    forward = frames_field == "after"
    first = min(seed) if forward else max(seed)
    sign = 1 if forward else -1
    occupied = [(w["start"], w["end"]) for w in windows if w["id"] != window["id"]
                and mid in set(w["members"]+w["incoming"]+w["outgoing"])]
    result = []
    for step in range(radius):
        f = first + sign*step
        o = lookup.get((f, mid))
        if not o or o["untrusted"] or any(a <= f <= b for a,b in occupied):
            break
        result.append(f)
    return result


def candidate_frames(window, windows, lookup, cfg):
    sides = {}
    for edge, ids in [("before","incoming"), ("after","outgoing")]:
        sides[edge] = {m: segment_frames(window, edge, m, windows, lookup, cfg["gallery_radius_frames"])
                       if cfg.get("expanded_gallery") else window[edge] for m in window[ids]}
    return sides


def select_gallery(candidates, feat, prompts, lookup, cfg):
    selected = {}
    for edge, segments in candidates.items():
        selected[edge] = {}
        for m, fs in segments.items():
            fs = [f for f in fs if (f,m) in feat]
            if cfg.get("expanded_gallery"):
                def purity(f):
                    obs, sample = lookup[f,m], prompts[f,m]
                    return (obs["max_ioa"] + cfg["negative_penalty"]*min(1, sample["negative_points"]/17)
                            + cfg["visibility_penalty"]*(1-sample["mean_target_confidence"]))
                fs = sorted(fs, key=purity)[:cfg["gallery_max_samples"]]
            selected[edge][m] = sorted(fs)
    return selected


def infer_clip(cid, windows, archive, out, extractor, cfg, supplemental):
    import torch
    observations = read(archive/"inputs"/(cid+".json"))["observations"]
    lookup = {(o["frame"], o["mot_id"]):o for o in observations}
    by_frame = {}
    for o in observations:
        by_frame.setdefault(o["frame"], []).append(o)
    kp = np.load(archive/"inputs"/(cid+"-keypoints.npz"))
    poses = dict(zip(map(tuple, kp["keys"]), kp["keypoints"]))
    if supplemental and (supplemental/(cid+".npz")).is_file():
        extra = np.load(supplemental/(cid+".npz"))
        extra_poses = dict(zip(map(tuple, extra["keys"]), extra["keypoints"]))
        if set(poses) & set(extra_poses):
            raise ValueError("补充姿态与冻结缓存重复")
        poses.update(extra_poses)
    candidates = {w["id"]:candidate_frames(w, windows, lookup, cfg) for w in windows if w["eligible"]}
    wanted = {(f, m) for sides in candidates.values() for segs in sides.values() for m, fs in segs.items() for f in fs}
    crops = out/"crops"/cid
    crops.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(str(archive/"clips"/cid/"input.mp4"))
    fps = cap.get(cv2.CAP_PROP_FPS)
    if not cap.isOpened():
        raise FileNotFoundError(cid)
    features, batch, details = {}, [], []
    def flush():
        if not batch:
            return
        with torch.inference_mode():
            updated, _, _, _ = extractor([dict(s) for _, s in batch])
        for (key, s), res in zip(batch, updated):
            vis = np.array([s["keypoints_xyc"][list(js), 2].mean() for js in PART_JOINTS])
            vis *= res["visibility_scores"].astype(float)
            features[key] = (res["embeddings"], vis)
            canvas = cv2.cvtColor(s["image"], cv2.COLOR_RGB2BGR)
            for points, color in [(s["keypoints_xyc"][None], (65,245,65)), (s["negative_kps"], (40,40,255))]:
                for px, py, score in points.reshape(-1,3):
                    if score:
                        cv2.circle(canvas, (round(float(px)),round(float(py))), 2, color, -1)
            cv2.imwrite(str(crops/f"{key[0]}_{key[1]}.jpg"),canvas)
            details.append(dict(frame=key[0], mot_id=key[1], neighbors=len(s["negative_kps"]),
                                mean_target_confidence=float(s["keypoints_xyc"][:,2].mean()),
                                negative_points=int(np.count_nonzero(s["negative_kps"][:,:,2]))))
        batch.clear()
    frame = 0
    while wanted:
        ok, image = cap.read()
        if not ok:
            break
        for key in sorted(k for k in wanted if k[0] == frame):
            sample = make_sample(image, lookup[key], by_frame[frame], poses, cfg)
            if sample:
                batch.append((key, sample))
            wanted.remove(key)
            if len(batch) == 12:
                flush()
        frame += 1
    cap.release()
    if wanted:
        raise ValueError(f"{cid} 视频读取提前结束")
    flush()
    if features:
        keys = sorted(features)
        np.savez_compressed(out/(cid+"-parts.npz"), keys=keys, embeddings=np.stack([features[k][0] for k in keys]),
                            visibility=np.stack([features[k][1] for k in keys]))
    write(out/(cid+"-prompts.json"), details)
    prompts = {(d["frame"], d["mot_id"]):d for d in details}
    decisions = {}
    for w in windows:
        galleries = select_gallery(candidates.get(w["id"],{}), features, prompts, lookup, cfg)
        decision = local_decision(w, lookup, features, fps, cfg, galleries)
        if cfg.get("closed_four_partial"):
            from net_gen_identity import four_person_partial
            decision = four_person_partial(decision,cfg)
        decision["gallery_frames"] = galleries
        decisions[w["id"]] = decision
    return decisions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--checkpoint", type=Path)
    parser.add_argument("--supplemental-pose", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--config", type=Path)
    args = parser.parse_args()
    root = args.experiment
    out = args.output or root/"parts"
    out.mkdir(parents=True, exist_ok=True)
    cfg = read(args.config or root/"parts"/"config.json")
    weights = args.checkpoint or Path(os.environ["VOLLEY_DATA_ROOT"])/"shared_assets/game_state_net_occlusion"/cfg["checkpoint"]
    extractor = load_network(args.source, weights)
    windows = read(root/"windows.json")["clips"]
    results = {cid:infer_clip(cid, ws, args.archive, out, extractor, cfg, args.supplemental_pose) for cid, ws in windows.items()}
    write(out/"decisions.json", {"clips":results})


if __name__ == "__main__":
    main()
