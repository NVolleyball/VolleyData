"""人手联动中的坐标、帧号与独立先验约束测试。"""
import unittest
import cv2
import numpy as np

from .human_linkage import camera_rotation, ray_fuse, ground_anchor, solve_case
from .vnl_physics import project


class HumanLinkageTest(unittest.TestCase):
    def setUp(self):
        self.r=cv2.Rodrigues(np.array([.3,-.2,.1]))[0]
        self.k=np.array([[1000.,0,480],[0,1000,270],[0,0,1]])
        self.p=self.k@np.c_[self.r,[0,0,20]]

    def test_relative_world_rotation_removes_translation(self):
        points=np.array([[4.,2.,.1],[4.4,2.2,2.1]])
        camera=points@self.r.T+[3,5,20]
        rotation=camera_rotation(self.p,1000,[480,270])
        np.testing.assert_allclose((camera[1]-camera[0])@rotation,points[1]-points[0],atol=1e-12)

    def test_ray_fusion_uses_prior_and_keeps_real_outside_position(self):
        xyz=np.array([19.,10.,2.]);uv=project(self.p,xyz)[0]
        np.testing.assert_allclose(ray_fuse(self.p,uv,xyz,[.5,.5,.3]),xyz,atol=1e-10)
        moved=ray_fuse(self.p,uv,xyz+[.2,.3,.2],[.5,.5,.3])
        np.testing.assert_allclose(project(self.p,moved)[0],uv,atol=1e-8)
        self.assertGreater(moved[0],18.)

    def test_airborne_anchor_does_not_use_airborne_bbox(self):
        data={'clip':{'id':'clip','fps':25},'frames':[{'players':[{'id':5,'raw':p,'corrected':p}]} for p in [[2,3],[99,99],[4,3]]]}
        extra={'clip':'clip','mot_id':5,'takeoff':0,'landing':2}
        xyz,_=ground_anchor(data,[],extra,1,5)
        np.testing.assert_allclose(xyz[:2],[3,3]);self.assertGreater(xyz[2],0)
        for f in [0,2]:self.assertEqual(ground_anchor(data,[],extra,f,5)[0][2],0)

    def test_nonzero_absolute_frames_and_holdout_coverage(self):
        frames=list(range(100,111));cameras={f:self.p for f in frames}
        observed={f:[480,270] for f in frames}
        result=solve_case(np.array([[2,3,1],[4,3,2]]),frames,25,cameras,observed,[102,104],[103,105],{'gravity':9.81,'drag':.035,'substeps':16})
        np.testing.assert_allclose(result['xyz'][0],[2,3,1],atol=1e-5)
        np.testing.assert_allclose(result['xyz'][-1],[4,3,2],atol=1e-5)
        self.assertEqual(result['holdout']['n'],2)


if __name__=='__main__':unittest.main()
