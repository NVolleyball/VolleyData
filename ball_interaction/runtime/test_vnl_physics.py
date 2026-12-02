"""用已知合成相机检验三维投影与尺度约束，不用真实拟合分数作正确性标准。"""
import unittest

import cv2
import numpy as np

from ball_interaction.runtime.vnl_physics import at_height, camera_from_h, focal_from_h, project, stats


class GeometryTest(unittest.TestCase):
    def setUp(self):
        self.focal = 1300.
        self.center = [480., 270.]
        camera = np.array([10., -24., 13.])
        forward = np.array([9., 4.5, 0.])-camera
        forward /= np.linalg.norm(forward)
        right = np.cross(forward, [0., 0., 1.]); right /= np.linalg.norm(right)
        down = np.cross(forward, right)
        r = np.array([right, down, forward])
        k = np.array([[self.focal,0,480],[0,self.focal,270],[0,0,1.]])
        self.p = k @ np.c_[r,-r@camera]
        self.h = self.p[:,[0,1,3]]

    def test_recover_calibrated_camera_and_airborne_point(self):
        f = focal_from_h(self.h, self.center)
        self.assertAlmostEqual(f, self.focal, places=6)
        p, diag = camera_from_h(self.h, f, self.center)
        world = np.array([[2,3,1],[9,4,3],[16,8,7]])
        np.testing.assert_allclose(project(p,world),project(self.p,world),atol=1e-4)
        self.assertLess(diag['ground_fit_rmse_px'],1e-4)
        self.assertGreater(diag['center_world'][2],0)

    def test_pixel_alone_does_not_determine_depth(self):
        point = np.array([13.,6.,2.])
        uv = project(self.p,point)[0]
        a = at_height(self.p,uv,2.)
        b = at_height(self.p,uv,3.)
        np.testing.assert_allclose(a,point,atol=1e-10)
        np.testing.assert_allclose(project(self.p,[a,b]),[uv,uv],atol=1e-10)
        self.assertGreater(np.linalg.norm(a-b),1.)

    def test_homography_scale_does_not_change_focal_or_projection(self):
        for scale in [.03,7.,-2.]:
            h=self.h*scale
            f=focal_from_h(h,self.center)
            p,_=camera_from_h(h,f,self.center)
            np.testing.assert_allclose(project(p,[[8.,5.,4.]]),project(self.p,[[8.,5.,4.]]),atol=1e-4)

    def test_pixel_metric_is_euclidean_not_coordinate_average(self):
        self.assertEqual(stats([[3,4]],np.array([[0,0]]))['rmse_px'],5.)


if __name__ == '__main__':
    unittest.main()
