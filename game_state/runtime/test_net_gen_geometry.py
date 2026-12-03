import unittest

import cv2
import numpy as np

from net_gen_geometry import CORNERS, raw_observations, select_segment, simultaneous_roster, transition_length
from net_gen_geometry_lines import color_evidence, court_masks, refine_paint
from net_gen_geometry_teams import detect_switch, official_excursions
from rally_occlusion_algorithms import overlap_flags
from rally_occlusion_repair import configuration


class GeometryTests(unittest.TestCase):
    def test_fading_full_screen_graphic_trimmed_until_clean(self):
        self.assertEqual(transition_length([.26,.14,.08,.019,.016,.02]+[.016]*8),3)

    def test_camera_pan_not_trimmed_by_color_gate(self):
        self.assertEqual(transition_length([.14,.14,.14,.15,.13,.11,.08,.06]+[.055]*6),0)

    def test_select_longest_segment_with_real_camera_support(self):
        self.assertEqual(select_segment([(0,2),(3,12),(13,28)], [4,5,8,15]), (3,12))

    def test_no_matching_camera_fails(self):
        with self.assertRaises(ValueError):
            select_segment([(0,4)], [])

    def test_raw_rows_do_not_double_when_alias_is_added(self):
        a,b = {'frame':0,'mot_id':1},{'frame':4,'mot_id':7}
        source=[{'observations':{0:a}},{'observations':{4:b}}]
        raw=raw_observations(source)
        source[0]['observations'].update(source[1]['observations'])
        self.assertEqual([(o['mot_id'],o['feature_index']) for o in raw],[(1,0),(7,1)])

    def test_empty_slot_not_filled_by_sideline_official(self):
        def track(mid,x,y):
            return {'mot_id':mid,'side':'L','observations':{i:{'xy':[x,y]} for i in range(20)}}
        tracks=[track(i,3+i*.2,6) for i in range(5)]+[track(9,8,12.8)]
        selected,extra=simultaneous_roster(tracks,(0,19))
        self.assertEqual(len(selected),5)
        self.assertEqual([x['mot_id'] for x in extra],[9])

    def test_advertisement_only_homography_fails_color_agreement(self):
        image=np.zeros((540,960,3),np.uint8)
        hsv=np.zeros_like(image);hsv[:]=(106,182,155);hsv[150:362,120:660]=(15,158,195)
        image=cv2.cvtColor(hsv,cv2.COLOR_HSV2BGR)
        h=cv2.getPerspectiveTransform(CORNERS.astype('float32'),np.float32([[120,362],[660,362],[660,150],[120,150]]))
        bad=h.copy(); bad[1,2]-=150
        self.assertGreater(color_evidence(h,court_masks(image)),color_evidence(bad,court_masks(image))+.2)

    def test_no_supported_painted_lines_keeps_camera(self):
        h=np.eye(3);h[0,0]=31;h[1,1]=-12;h[0,2]=120;h[1,2]=340
        self.assertTrue(np.allclose(refine_paint(h,court_masks(np.zeros((540,960,3),np.uint8))),h))


class SwitchTests(unittest.TestCase):
    def setUp(self):
        self.black=np.eye(12)[0]
        self.red=np.eye(12)[2]
        self.left={i:(6.,self.black) for i in range(140)}
        self.right={i:(12.,self.red) for i in range(140)}

    def test_reciprocal_half_and_palette_swap_recovers(self):
        for i in range(60,140):
            self.left[i]=(12.,self.red)
            self.right[i]=(6.,self.black)
        switched=detect_switch(self.left,self.right,25)
        self.assertEqual(len(switched),1)
        self.assertLessEqual(switched[0]['start'],64)
        self.assertEqual(switched[0]['end'],139)

    def test_reaching_across_net_preserves_team(self):
        for i in range(45,95):
            self.left[i]=(9.7,self.black)
            self.right[i]=(8.6,self.red)
        self.assertEqual(detect_switch(self.left,self.right,25),[])

    def test_one_missing_player_does_not_confirm_swap(self):
        for i in range(65,140):
            self.left[i]=(11.,self.red)
            self.right.pop(i)
        self.assertEqual(detect_switch(self.left,self.right,25),[])

    def test_abrupt_wrong_shirt_net_post_short_excursion(self):
        track={f:([9.5,2.8],self.red) for f in range(25)}
        track.update({f:([9.2,-2.],self.black) for f in (12,13)})
        self.assertEqual(official_excursions(track,25)[0]['frames'],[12,13])

    def test_normal_libero_save_and_block_preserved(self):
        track={f:([9.5,4.-f*.18],self.black) for f in range(46)}
        self.assertEqual(official_excursions(track,25),[])
        track={f:([9.3,1.] if f<20 else [9.4,-2.1],self.red) for f in range(46)}
        self.assertEqual(official_excursions(track,25),[])

    def test_sustained_stationary_wrong_shirt_at_final_post(self):
        track={f:([9.5,2.5],self.red) if f<25 else ([9.3,-1.8],self.black) for f in range(52)}
        self.assertEqual(official_excursions(track,25)[0]['frames'],list(range(25,52)))

    def test_overlap_uses_per_frame_team_after_switch(self):
        obs=[{'frame':i,'mot_id':j,'xy':[x,4],'bbox':[10,10,20,60],'roster_side':side}
             for i in range(2) for j,x,side in [(3,6.,'R'),(4,13.,'L')]]
        overlap_flags(obs,configuration('vnl_rally_tracking_v2_1')['overlap'])
        self.assertEqual([o['side'] for o in obs],['R','L','R','L'])
        self.assertTrue(all(not o['same_side_risk'] for o in obs))


if __name__ == '__main__':
    unittest.main()
