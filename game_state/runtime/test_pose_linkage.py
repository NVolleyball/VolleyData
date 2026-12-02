"""联动输入边界测试：缺失与人工参考点不得悄悄进入自动输出。"""
import copy
import unittest

import numpy as np
from pose_linkage import speed_candidates, fixed_replacement, project_camera


class LinkageTests(unittest.TestCase):
    def test_stationary_and_missing_are_not_jumps(self):
        feet=np.zeros((80,2,2)); feet[35:42]=np.nan
        config={'threshold_m_s':1.5,'median_frames':3,'min_seconds':.16,'max_seconds':1.2}
        score,candidates,_=speed_candidates(feet,25,config)
        self.assertEqual(candidates,[])
        self.assertTrue(np.isnan(score[35:43]).all())

    def test_motion_burst_without_manual_boundaries(self):
        feet=np.zeros((80,2,2))
        feet[21:31,:,0]=np.arange(1,11)[:,None]*.1
        feet[31:,:,0]=1
        config={'threshold_m_s':1.5,'median_frames':3,'min_seconds':.16,'max_seconds':1.2}
        _,candidates,_=speed_candidates(feet,25,config)
        self.assertEqual([(c['takeoff_local'],c['landing_local']) for c in candidates],[(20,31)])

    def test_automatic_replacement_ignores_manual_coordinates_and_holdout(self):
        raw=np.column_stack([np.linspace(0,1,80),np.ones(80)])
        points=raw+.2
        ann={'takeoff':20,'landing':40,'points':[{'frame':f,'role':'fit' if f%2==0 else 'holdout','image_1920':[9,9]} for f in [18,19,20,40,41,42]]}
        config={'order':5,'cutoff_hz':1.3,'gap_fill_max_frames':3,'edge_pad_frames':20}
        first,_=fixed_replacement(raw,points,ann,0,25,config)
        other=copy.deepcopy(ann)
        for p in other['points']: p['image_1920']=[9999,9999]
        points[[19,41]]=9999
        second,_=fixed_replacement(raw,points,other,0,25,config)
        np.testing.assert_array_equal(first,second)
        points[20]=np.nan
        result,reason=fixed_replacement(raw,points,ann,0,25,config)
        self.assertIsNone(result)
        self.assertIn('缺失',reason)

    def test_camera_projection_and_negative_depth(self):
        np.testing.assert_array_equal(project_camera(np.array([[0.,0.,2.]])),[[960.,540.]])
        with self.assertRaises(ValueError):project_camera(np.array([[0.,0.,-2.]]))


if __name__=='__main__':unittest.main()
