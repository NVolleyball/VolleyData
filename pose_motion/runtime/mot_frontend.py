"""用冻结的 MOT 身份驱动 ViTPose；缺帧拆段，不压缩时间或补造姿态。"""
import json
from collections import defaultdict
from pathlib import Path

import numpy as np


def split_observations(observations, minimum_frames=2):
    """每条输出仅含连续帧；短段单独记为拒绝，保留其原始身份。"""
    groups = defaultdict(list)
    for row in observations:
        groups[row['mot_id']].append(row)
    segments, rejected = [], []
    for mot_id, rows in sorted(groups.items()):
        rows = sorted(rows, key=lambda x: x['frame'])
        if len({r['frame'] for r in rows}) != len(rows):
            raise ValueError(f'MOT {mot_id} 同帧重复')
        chunks = [[]]
        for row in rows:
            if chunks[-1] and row['frame'] != chunks[-1][-1]['frame'] + 1:
                chunks.append([])
            chunks[-1].append(row)
        for chunk in chunks:
            segment = {'mot_id': int(mot_id), 'rows': chunk}
            (segments if len(chunk) >= minimum_frames else rejected).append(segment)
    return segments, rejected


def make_detector(input_path, audit_path, expected_frames):
    from mmpose.apis import init_pose_model, inference_top_down_pose_model
    from lib.models.preproc.detector import ROOT_DIR, VIT_DIR
    from scipy.ndimage import median_filter

    config = json.loads(Path(input_path).read_text())
    if config['frames'] != expected_frames:
        raise ValueError('MOT 与视频帧数不符')
    allowed = set(config['target_ids'])
    by_frame = defaultdict(list)
    seen = set()
    for row in config['observations']:
        frame, mid = row['frame'], row['mot_id']
        if not 0 <= frame < expected_frames or (frame, mid) in seen:
            raise ValueError('MOT 帧号越界或同帧身份重复')
        seen.add((frame, mid))
        box = np.asarray(row['bbox_xyxy'])
        if box.shape != (4,) or not np.isfinite(box).all() or np.any(box[2:] <= box[:2]):
            raise ValueError('MOT 框无效')
        if mid in allowed:
            by_frame[frame].append(row)

    class MOTDetector:
        def __init__(self, device):
            cfg = Path(VIT_DIR) / 'configs/body/2d_kpt_sview_rgb_img/topdown_heatmap/coco/ViTPose_huge_coco_256x192.py'
            ckpt = Path(ROOT_DIR) / 'checkpoints/vitpose-h-multi-coco.pth'
            self.pose_model = init_pose_model(str(cfg), str(ckpt), device=device.lower())
            self.frame = 0
            self.accepted, self.rejected = [], []

        def track(self, img, fps, length):
            rows = by_frame[self.frame]
            # 空列表在某些 mmpose 版本中会触发全图推理，必须显式跳过。
            if rows:
                people = [{'bbox': np.asarray(r['bbox_xyxy'], dtype=np.float32)} for r in rows]
                poses, _ = inference_top_down_pose_model(self.pose_model, img, person_results=people,
                                                         format='xyxy', return_heatmap=False, outputs=None)
                if len(poses) != len(rows):
                    raise ValueError('ViTPose 输出与输入框数量不同')
                for row, pose in zip(rows, poses):
                    kp = np.asarray(pose['keypoints'])
                    good = kp[:, 2] > config['visibility_threshold']
                    if not np.isfinite(kp).all() or good.sum() < config['minimum_joints']:
                        self.rejected.append({**row, 'reason': 'insufficient_keypoints'})
                        continue
                    # 使用目标 MOT 框裁剪 HMR2；避免关节偏到邻人后反过来移动裁剪中心。
                    box = np.asarray(row['bbox_xyxy'])
                    crop = np.r_[(box[:2] + box[2:]) / 2, np.max(box[2:] - box[:2]) * 1.2 / 200]
                    self.accepted.append({**row, 'keypoints': kp, 'crop': crop})
            self.frame += 1

        def process(self, fps):
            if self.frame != expected_frames:
                raise ValueError('视频解码未完整结束')
            segments, rejected = split_observations(self.accepted, config['minimum_segment_frames'])
            output = defaultdict(lambda: defaultdict(list))
            mapping = []
            for sid, segment in enumerate(segments):
                rows = segment['rows']
                frames = np.asarray([r['frame'] for r in rows], dtype=np.int64)
                bbox = np.asarray([r['crop'] for r in rows])
                kernel = min(int(int(fps / 2) / 2) * 2 + 1, len(rows) if len(rows) % 2 else len(rows)-1)
                output[sid]['bbox'] = median_filter(bbox, size=(kernel, 1), mode='nearest')
                output[sid]['keypoints'] = np.asarray([r['keypoints'] for r in rows])
                output[sid]['frame_id'] = frames
                mapping.append({'segment_id': sid, 'mot_id': segment['mot_id'], 'frames': frames.tolist()})
            audit = {'input': str(input_path), 'target_ids': sorted(allowed), 'segments': mapping,
                     'rejected_keypoints': self.rejected,
                     'rejected_short_segments': [{'mot_id': s['mot_id'], 'frames': [r['frame'] for r in s['rows']]} for s in rejected],
                     'quality_approved': False,
                     'meaning': 'MOT身份是输入而非真值；ViTPose仍可能落在遮挡邻人，需视觉验收。'}
            Path(audit_path).write_text(json.dumps(audit, ensure_ascii=False, indent=2))
            if not output:
                raise ValueError('没有可用于WHAM的连续姿态段')
            return output

    return MOTDetector
