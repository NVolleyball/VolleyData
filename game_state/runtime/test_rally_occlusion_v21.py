"""v2.1通用行为测试：时间口竞争、同侧遮挡、广播接地与躯干几何。"""
import copy
import unittest
import numpy as np
from rally_occlusion_repair import configuration,choose_seeds
from rally_occlusion_algorithms import overlap_flags,connect_global,pair_cost,reconstruct,hard_anchor,landing_return_check
from rally_occlusion_features import torso_crop_diagnostic
from test_rally_occlusion_repair import signal,fragment

CFG=configuration('vnl_rally_tracking_v2_1')


class V21Tests(unittest.TestCase):
    def test_serial_three_segments_do_not_compete_with_themselves(self):
        ss=[fragment(0,0,9),fragment(1,13,22),fragment(2,26,35)]
        chains,log=connect_global(ss,25,CFG['connector'],seeds={0:'L1'})
        self.assertEqual(chains,[[0,1,2]]);self.assertEqual({(d['from'],d['to']) for d in log['accepted']},{(0,1),(1,2)})
        self.assertTrue(all(d['alternative_margin'] is None for d in log['accepted']))

    def test_tiny_initial_fragment_does_not_strand_seed_slot(self):
        ss=[fragment(0,0,1),fragment(1,5,9),fragment(2,13,22)]
        for s in ss:s['mot_id']=42
        seeds=choose_seeds(ss,[{'id':'L1','aliases':[42],'side':'L'}],CFG['connector'])
        self.assertEqual(seeds,{1:'L1'})
        chains,_=connect_global(ss,25,CFG['connector'],seeds=seeds)
        self.assertIn([1,2],chains);self.assertIn([0],chains)

    def test_unmatched_cost_is_not_an_identity_competitor(self):
        a,b=fragment(0,0,9),fragment(1,13,22);cost=pair_cost(a,b,25,CFG['connector'])['cost']
        _,log=connect_global([a,b],25,{**CFG['connector'],'unmatched_cost':cost+.001})
        self.assertEqual(len(log['accepted']),1);self.assertEqual(log['accepted'][0]['real_competitor_count'],0)

    def test_real_forward_and_backward_competitors_stay_unresolved(self):
        for ss in [[fragment(0,0,9),fragment(1,13,22),fragment(2,13,22)],
                   [fragment(0,0,9),fragment(1,0,9),fragment(2,13,22)]]:
            chains,log=connect_global(ss,25,CFG['connector'])
            self.assertEqual(len(chains),3);self.assertEqual(len(log['accepted']),0)
            self.assertTrue(any(x['reason']=='ambiguity_rejected' for x in log['rejected']))

    def test_iterations_preserve_two_distinct_seed_slots(self):
        ss=[fragment(0,0,9),fragment(1,13,22),fragment(2,26,35)]
        chains,log=connect_global(ss,25,CFG['connector'],seeds={0:'L1',2:'L2'})
        self.assertFalse(any(0 in c and 2 in c for c in chains));self.assertTrue(log['iterations'])

    def test_same_side_vs_cross_net_overlap(self):
        def rows(side):
            return [{'frame':f,'mot_id':i,'bbox':[i*2,0,10,20],'xy':[4 if i==0 or side else 14,4]} for f in [0,1] for i in [0,1]]
        same=overlap_flags(rows(True),CFG['overlap']);cross=overlap_flags(rows(False),CFG['overlap'])
        self.assertTrue(all(o['untrusted'] for o in same));self.assertFalse(any(o['untrusted'] for o in cross))
        self.assertTrue(all(o['cross_net_iou']>.45 for o in cross))

    def test_containment_requires_iou_and_single_frame_graze_is_not_cut(self):
        rows=[{'frame':0,'mot_id':i,'bbox':bb,'xy':[4,4]} for i,bb in enumerate([[0,0,10,20],[2,2,2,2]])]
        overlap_flags(rows,CFG['overlap']);self.assertFalse(any(o['untrusted'] for o in rows))
        rows=[{'frame':0,'mot_id':i,'bbox':[i*3.5,0,10,20],'xy':[4,4]} for i in [0,1]]
        overlap_flags(rows,CFG['overlap']);self.assertTrue(all(o['transient_ignored'] for o in rows))

    def test_low_contact_true_jump_absolute_and_relative_support(self):
        for ground,air in [(.16,.05),(.23,.22)]:
            tr,a,b=signal();tr['contact'][:]=ground;tr['contact'][a+1:b]=air
            _,events,_=reconstruct(tr,[{'a':a,'b':b}],CFG['grounding'],CFG['filter'])
            self.assertEqual(events[0]['status'],'corrected',events[0])

    def test_contact_floor_still_rejects_uniform_near_zero(self):
        tr,a,b=signal();tr['contact'][:]=.05
        _,events,_=reconstruct(tr,[{'a':a,'b':b}],CFG['grounding'],CFG['filter'])
        self.assertIn('low_contact_rejected',events[0]['rejection_reasons'])

    def test_shift_ground_window_past_short_overlap(self):
        tr,a,b=signal();air=np.zeros(len(tr['raw']),bool);air[a+1:b]=True
        tr['untrusted'][a-2:a+1]=True
        p,info=hard_anchor(tr['raw'],tr,a,-1,air,CFG['grounding'],{'a':a,'b':b})
        self.assertIsNotNone(p);self.assertGreater(info['shift_frames'],0)
        self.assertFalse(any(tr['untrusted'][f] for f in info['frames']))

    def test_landing_height_step_rejected_with_identical_reid(self):
        tr,a,b=signal();t=np.clip((np.arange(len(tr['q']))-a)/(b-a),0,1)
        tr['q']=t[:,None]*np.array([[.65,.7]])
        _,events,_=reconstruct(tr,[{'a':a,'b':b}],CFG['grounding'],CFG['filter'])
        self.assertEqual(events[0]['status'],'landing_asymmetry_rejected');self.assertEqual(events[0]['reid_distance'],0)

    def test_long_same_side_overlap_requires_stronger_identity_evidence(self):
        tr,a,b=signal();tr['untrusted'][a+4:a+8]=True
        tr['features'][b:]=np.r_[.78,np.sqrt(1-.78**2),np.zeros(510)]
        _,events,_=reconstruct(tr,[{'a':a,'b':b}],CFG['grounding'],CFG['filter'])
        self.assertIn('occlusion_swap_risk_rejected',events[0]['rejection_reasons'])
        self.assertEqual(events[0]['landing_return']['overlap_risk']['max_same_side_overlap_run'],4)

    def test_torso_center_crop_excludes_bbox_edge_neighbor(self):
        kp=np.zeros((17,3));kp[[5,6,11,12]]=[[70,40,.9],[110,40,.9],[76,100,.9],[104,100,.9]]
        d=torso_crop_diagnostic(kp,[40,0,100,180],(200,200,3),CFG['features']['torso'])
        self.assertTrue(d['geometry_accepted']);x0,y0,x1,y1=d['crop_box']
        self.assertGreater(x0,70);self.assertLess(x1,110);self.assertAlmostEqual((x0+x1)/2,90,delta=1)

    def test_side_bent_missing_and_low_confidence_are_reported(self):
        kp=np.zeros((17,3));kp[[5,6,11,12]]=[[87,40,.9],[93,40,.9],[88,100,.9],[92,100,.9]]
        d=torso_crop_diagnostic(kp,[40,0,100,180],(200,200,3),CFG['features']['torso'])
        self.assertIn('side_view_rejected',d['filter_reasons'])
        kp[[5,6,11,12]]=[[60,40,.9],[110,40,.9],[90,50,.9],[120,50,.9]]
        self.assertIn('bent_or_truncated_torso_rejected',torso_crop_diagnostic(kp,[40,0,100,180],(200,200,3),CFG['features']['torso'])['filter_reasons'])
        self.assertFalse(torso_crop_diagnostic(None,[40,0,100,180],(200,200,3),CFG['features']['torso'])['geometry_accepted'])
        kp[:,2]=0
        self.assertIn('keypoint_confidence_low',torso_crop_diagnostic(kp,[40,0,100,180],(200,200,3),CFG['features']['torso'])['filter_reasons'])


if __name__=='__main__':unittest.main()
