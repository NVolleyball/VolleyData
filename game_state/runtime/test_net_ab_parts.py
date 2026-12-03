"""局部守恒、部位可见度与正负提示几何回归。"""
import unittest
import numpy as np
from net_ab_parts import crop_prompt, local_decision, make_sample, segment_frames, select_gallery


class LocalPartsTests(unittest.TestCase):
    def setUp(self):
        self.cfg = dict(min_samples_per_endpoint=2, min_visible_parts=2, min_part_visibility=.15,
                        max_appearance_distance=.42, min_assignment_margin=.04, min_appearance_margin_for_swap=.025,
                        max_speed_mps=11., ground_tolerance_m=1., motion_weight=.12, max_group_size=3)
        self.window = dict(eligible=True, reason="ready", incoming=[1, 2], outgoing=[1, 2],
                           before=[0, 1], after=[8, 9])
        self.lookup = {}
        self.features = {}
        for f in [0, 1, 8, 9]:
            for m in [1, 2]:
                component = m-1 if f < 8 else 2-m
                self.lookup[f,m] = {"xy":np.array([2., 1.])}
                self.features[f,m] = (np.tile(np.eye(2)[component], (3,1)), np.ones(3))

    def decide(self):
        return local_decision(self.window, self.lookup, self.features, 25., self.cfg)

    def test_local_permutation_preserves_slots(self):
        self.assertEqual(self.decide()["mapping"], {"1":2,"2":1})

    def test_equal_appearance_and_motion_refused(self):
        for k in self.features:
            self.features[k] = self.features[0,1]
        self.assertEqual(self.decide()["reason"], "ambiguous_permutation")

    def test_unreachable_edges_refused(self):
        for f in [8, 9]:
            self.lookup[f,1]["xy"] += 30
        self.assertFalse(self.decide()["accepted"])

    def test_hidden_parts_do_not_vote(self):
        for f in [8,9]:
            self.features[f,1][1][1:] = 0
        self.assertFalse(self.decide()["accepted"])

    def test_sparse_endpoint_refused(self):
        del self.features[0,1]
        self.assertEqual(self.decide()["reason"], "insufficient_trusted_pose_samples")

    def test_duplicate_slot_rejected(self):
        self.window["outgoing"] = [2,2]
        self.assertEqual(self.decide()["reason"],"non_closed_group")

    def test_distant_appearance_gallery_cannot_move_ground_anchors(self):
        before = self.decide()
        gallery = {"before":{}, "after":{}}
        for m in [1,2]:
            for tag, base, remote in [("before",0,-12*m), ("after",8,15*m)]:
                gallery[tag][m] = [remote, remote+1]
                for n in [0,1]:
                    self.features[remote+n,m] = self.features[base,m]
                    self.lookup[remote+n,m] = {"xy":np.array([10*m+n,30.])}
        after = local_decision(self.window,self.lookup,self.features,25.,self.cfg,gallery)
        self.assertEqual(before["combined"], after["combined"])
        self.assertEqual(before["distance_m"], after["distance_m"])
        self.assertEqual(before["ground_anchors"], after["ground_anchors"])

    def test_gallery_stops_at_other_conflict_or_missing_detection(self):
        w = dict(id="w1", after=[8,9,10])
        other = dict(id="w2", start=11, end=12, members=[1,3], incoming=[1,3], outgoing=[1,3])
        lookup = {(f,1):{"untrusted":False} for f in range(8,19)}
        self.assertEqual(segment_frames(w, "after", 1, [other], lookup, 15), [8,9,10])
        del lookup[9,1]
        self.assertEqual(segment_frames(w, "after", 1, [], lookup, 15), [8])

    def test_gallery_ranks_quality_per_member(self):
        cfg = dict(expanded_gallery=True, gallery_max_samples=1, negative_penalty=.15, visibility_penalty=.15)
        lookup = {(f,m):{"max_ioa":v} for f,m,v in [(8,1,.6),(9,1,.1),(8,2,.1),(9,2,.6)]}
        prompts = {k:dict(negative_points=0, mean_target_confidence=.8) for k in lookup}
        segs = {"after":{1:[8,9],2:[8,9]}}
        self.assertEqual(select_gallery(segs,lookup,prompts,lookup,cfg)["after"], {1:[9],2:[8]})

    def test_keypoints_and_neighbors_in_native_pixels(self):
        p = np.ones((17,3))
        p[:,:2] = [14,12]
        p[0,:2] = [-1,24]
        q = crop_prompt(p,(10,10,20,20),.3)
        np.testing.assert_equal(q[0],0)
        np.testing.assert_equal(q[1],[4,2,1])
        cfg = {"source_bbox_shape":[100,50],"min_keypoint_confidence":.3}
        row = dict(frame=2,mot_id=5,bbox=[5,5,5,5],untrusted=False)
        poses = {(2,5):p, (2,6):p}
        out = make_sample(np.zeros((100,200,3), np.uint8), row, [row, {"mot_id":6}], poses, cfg)
        self.assertEqual(out["negative_kps"].shape,(1,17,3))
        self.assertEqual(out["image"].shape[:2],(10,10))
        np.testing.assert_equal(out["keypoints_xyc"],q)
        row["untrusted"] = True
        self.assertIsNone(make_sample(np.zeros((100,200,3), np.uint8), row, [], poses, cfg))


if __name__ == "__main__":
    unittest.main()
