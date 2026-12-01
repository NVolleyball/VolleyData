"""验证坐标变换、缺测边界与跳跃物理约束，不用真实样本误差作断言。"""
import unittest

import cv2
import numpy as np

from court_jump import apply_jumps, camera_motion, filtered_tracks, homography, project


class CourtJumpTest(unittest.TestCase):
    def test_perspective_roundtrip(self):
        world = [[6, 9], [12, 9], [6, 0], [12, 0]]
        h = homography(world, [[300, 210], [600, 220], [230, 430], [680, 450]])
        pts = np.array([[0, 0], [8, 3], [18, 9], [-1, 6]], dtype=float)
        np.testing.assert_allclose(project(np.linalg.inv(h), project(h, pts)), pts, atol=1e-10)

    def test_gap_policy_and_mot_frame_conversion(self):
        hs = {f: np.eye(3) for f in range(20)}
        rows = {f: np.array([[f+1, 7, 0, 0, 4, 6, 1]]) if f not in [3, 4, 10, 11, 12, 13] else np.empty((0, 7)) for f in hs}
        tr = filtered_tracks(rows, hs, 25, {'order': 5, 'cutoff_hz': 1.3, 'gap_fill_max_frames': 3, 'edge_pad_frames': 20})[7]
        self.assertTrue(np.isnan(tr['raw'][3:5]).all())
        np.testing.assert_allclose(tr['smooth'][3:5], [[1, 3], [1, 3]], atol=1e-10)
        self.assertTrue(np.isnan(tr['smooth'][10:14]).all())
        np.testing.assert_allclose(tr['raw'][0], [1, 3])

    def test_jump_endpoints_height_and_outside_preservation(self):
        raw = np.c_[np.arange(31)/10, np.sin(np.arange(31)/4)]
        tracks = {5: {'raw': raw.copy(), 'smooth': raw.copy(), 'corrected': raw.copy(), 'z': np.zeros(31)}}
        event = {'id': 'synthetic', 'track_id': 5, 'takeoff': 5, 'landing': 25, 'manual_feet': [raw[5].tolist(), raw[25].tolist()], 'boundary_uncertainty_frames': 2}
        report = apply_jumps(tracks, [event], {f: np.eye(3) for f in range(31)}, 25, 9.81)[0]
        self.assertLess(report['endpoint_continuity_m'], 1e-12)
        self.assertAlmostEqual(tracks[5]['z'][15], 9.81*.8**2/8)
        np.testing.assert_allclose(tracks[5]['corrected'][[5, 25]], raw[[5, 25]])
        np.testing.assert_array_equal(tracks[5]['corrected'][:5], raw[:5])
        np.testing.assert_array_equal(tracks[5]['corrected'][26:], raw[26:])

    def test_motion_translation_and_featureless_failure(self):
        cv2.setRNGSeed(0)
        rng = np.random.default_rng(42)
        base = rng.integers(0, 256, (540, 960), dtype=np.uint8)
        shifted = cv2.warpAffine(base, np.float32([[1, 0, 3], [0, 1, -2]]), (960, 540))
        h = homography([[0, 0], [18, 0], [0, 9], [18, 9]], [[60, 490], [900, 490], [150, 150], [810, 150]])
        empty = np.empty((0, 7))
        config = {'net_mask_world_x': [8.5, 9.5], 'scoreboard_mask_960': [250, 430, 700, 540],
                  'player_mask_padding_px': 10, 'min_inliers': 12, 'max_features': 600,
                  'quality': .005, 'min_distance': 7, 'lk_window': [25, 25], 'lk_max_level': 3,
                  'forward_backward_max_px': 1.5, 'ransac_px': 2.5, 'max_corner_motion_px': 80}
        m, _ = camera_motion(base, shifted, h, empty, empty, config)
        self.assertIsNotNone(m)
        np.testing.assert_allclose(project(m, [[300, 300], [600, 300]]) - [[300, 300], [600, 300]], [[3, -2], [3, -2]], atol=.1)
        m, _ = camera_motion(np.zeros_like(base), np.zeros_like(base), h, empty, empty, config)
        self.assertIsNone(m)


if __name__ == '__main__':
    unittest.main()
