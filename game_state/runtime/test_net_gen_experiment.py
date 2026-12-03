import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from net_gen_body import export_pose

from net_gen_batch import stages
from net_ab_windows import conflict_windows
from net_gen_review import effective


class GeneralizationTest(unittest.TestCase):
    def test_reused_wham_pose_respects_clip_offset_and_visible_observations(self):
        kps = np.ones((3,17,3), dtype=np.float32)
        indices = ([{'mot_id':11, 'segment_id':0}], {0:dict(frame_id=[2,3,7],keypoints=kps)},
                   {(52,11):0, (57,11):1, (3,11):2})
        with tempfile.TemporaryDirectory() as tmp, patch('net_gen_body.cache_indices',return_value=indices):
            path = Path(tmp)/'keypoints.npz'
            export_pose(dict(pose_start_frame=50), [], path)
            with np.load(path) as output:
                self.assertEqual(output['keys'].tolist(), [[52,11],[57,11]])
                self.assertEqual(output['keypoints'].shape,(2,17,3))

    def test_foreign_mot_gap_is_excluded_from_open_air_reconstruction(self):
        from rally_occlusion_repair import signal_track
        from rally_occlusion_algorithms import reconstruct
        from unittest.mock import patch
        rows = [dict(frame=f,mot_id=6,feature_index=i,xy=[2.,4.],untrusted=False) for i,f in enumerate((0,2))]
        foreign = dict(rows[0],frame=1,roster_rejection='known_foreign_subject')
        body=dict(raw=np.ones((2,2)),q=np.ones((2,2)),contact=np.ones((2,4)),hip_conf=np.ones(2),height=np.ones(2))
        tr=signal_track(rows,np.ones((2,512)),body,dict(frames=3,fps=25),rows+[foreign])
        self.assertEqual(tr['foreign_subject'].tolist(),[False,True,False])
        with patch('rally_occlusion_algorithms.hard_anchor',return_value=(np.ones(2),dict(reason='passed',frames=[0]))), \
             patch('rally_occlusion_algorithms.identity_gate',return_value=(0,'passed')), \
             patch('rally_occlusion_algorithms.smooth_track',side_effect=lambda a,*args:a):
            xy,events,_=reconstruct(tr,[dict(a=0,b=2)],dict(max_ground_speed_m_s=8),{})
        self.assertIn('foreign_subject_interruption',events[0]['rejection_reasons'])
        self.assertTrue(np.isnan(xy[1]).all())

    def test_motion_and_identity_use_same_baseline(self):
        required = stages(False)
        self.assertEqual(set(required['compile']), {'baseline','sam','parts'})
        self.assertEqual(set(required['baseline']), {'body','features'})
        self.assertEqual(required['parts'], required['sam'])

    def test_anchor_replay_uses_frozen_image_evidence(self):
        self.assertEqual(stages(True), {'prepare': (), 'compile': ('prepare',)})

    def test_four_person_conflict_stays_in_denominator(self):
        obs = []
        players = []
        for mid in range(1,5):
            lane = []
            for f in range(9):
                overlap = f == 4
                o = dict(frame=f,mot_id=mid,bbox=[20,30,20,50],side='R',untrusted=overlap,
                         raw_overlap_risk=overlap,same_side_risk=overlap,
                         conflicts=[m for m in range(1,5) if m!=mid] if overlap else [])
                obs.append(o)
                lane.append(o)
            players.append(dict(id=f'R{mid}',states=lane))
        windows = conflict_windows(obs,players,[0,8])
        self.assertEqual(len(windows),1)
        self.assertFalse(windows[0]['eligible'])
        self.assertEqual(windows[0]['reason'],'large_group')
        self.assertEqual(windows[0]['incoming'], [1,2,3,4])

    def test_effective_edge_counts_partial_evidence(self):
        partial = dict(accepted=False, route='A',mapping={},partial_mapping={'7':9})
        full = dict(accepted=True,route='B',mapping={'7':9,'9':7})
        self.assertNotEqual(effective(partial),effective(full))
        self.assertEqual(effective(full),effective(dict(full,route='A')))


if __name__ == '__main__':
    unittest.main()
