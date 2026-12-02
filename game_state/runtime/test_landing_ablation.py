"""验证滤波隔离因果关系、缺测边界及人工点留出契约。"""
import unittest
import numpy as np
from landing_ablation import reconstruct, smooth_track, linear_points

CONFIG={'order':5,'cutoff_hz':1.3,'gap_fill_max_frames':3,'edge_pad_frames':20}

class LandingAblationTest(unittest.TestCase):
    def test_airborne_values_cannot_change_masked_output(self):
        x=np.c_[np.linspace(0,2,100),np.zeros(100)]
        corrupted=x.copy();corrupted[31:50,1]=500
        np.testing.assert_allclose(reconstruct(x,30,50,25,CONFIG),reconstruct(corrupted,30,50,25,CONFIG))
        self.assertGreater(np.linalg.norm(reconstruct(corrupted,30,50,25,CONFIG,False)[51]-x[51]),1)

    def test_mask_does_not_invent_missing_endpoints(self):
        x=np.zeros((100,2));x[30]=np.nan
        with self.assertRaises(ValueError):reconstruct(x,30,50,25,CONFIG)

    def test_ground_long_gap_is_preserved(self):
        x=np.zeros((100,2));x[70:80]=np.nan
        y=reconstruct(x,30,50,25,CONFIG)
        self.assertTrue(np.isnan(y[70:80]).all())

    def test_linear_motion_survives_without_kink(self):
        x=np.c_[np.arange(200)*.01,np.arange(200)*.02]
        y=reconstruct(x,80,100,25,CONFIG)
        np.testing.assert_allclose(y[70:110],x[70:110],atol=2e-4)

    def test_manual_interpolation_does_not_use_holdout_values(self):
        np.testing.assert_allclose(linear_points([2,4],[[2,4],[4,8]],[1,2,3,4,5]),[[1,2],[2,4],[3,6],[4,8],[5,10]])
        with self.assertRaises(ValueError):linear_points([2,4],[[2,4],[4,8]],[0])

if __name__=='__main__':unittest.main()
