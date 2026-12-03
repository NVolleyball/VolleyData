import unittest
import numpy as np
from net_gen_airborne import occluded_arcs


class AirborneEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.frames = np.arange(60)
        lift = .28*np.exp(-((self.frames-29)/7)**2)
        self.pose = np.stack([lift, lift*1.1],axis=1)
        self.risk = abs(self.frames-29) < 10

    def test_occluded_synchronized_lift_stays_a_candidate(self):
        arcs = occluded_arcs(self.frames,self.pose,self.risk,25)
        self.assertEqual(len(arcs),1)
        self.assertEqual(arcs[0]['peak'],29)
        self.assertNotIn('xy',arcs[0])

    def test_single_joint_shift_or_clean_motion_is_not_occluded_jump(self):
        self.assertFalse(occluded_arcs(self.frames,self.pose,np.zeros(60,bool),25))
        self.pose[:,1] = 0
        self.assertFalse(occluded_arcs(self.frames,self.pose,self.risk,25))

    def test_no_interpolated_long_gap_peak(self):
        self.pose[22:36] = np.nan
        self.assertFalse(occluded_arcs(self.frames,self.pose,self.risk,25))


if __name__ == '__main__':
    unittest.main()
