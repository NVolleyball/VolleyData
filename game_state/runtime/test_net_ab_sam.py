"""SAM 分数竞争、质量拒绝、排他提示与出口置换测试。"""
import unittest

import numpy as np
from net_ab_sam import SHAPE, assignment, consistent_return, exclusive_masks, exit_score, prompt


class MaskTests(unittest.TestCase):
    def test_overlap_before_exclusive_assignment(self):
        logits=np.full((2,12,12),-1.)
        logits[:,2:8,2:8]=2
        logits[1,2:8,2:8]=3
        labels,info=exclusive_masks(logits,[36,36])
        self.assertEqual(set(np.unique(labels)),{0,2})
        self.assertIn('mutual_claim',info[1]['flags'])
        self.assertIn('collapse',info[0]['flags'])

    def test_fragments_and_area_growth(self):
        logits=np.full((1,10,10),-1.)
        logits[0,1:3,1:3]=1
        logits[0,6:8,6:8]=1
        _,info=exclusive_masks(logits,[2])
        self.assertEqual(set(info[0]['flags']),{'fragmented','area_expansion'})

    def test_independent_pixels_do_not_force_the_occluded_peer(self):
        from net_ab_sam import individual_edges
        scores = np.array([[.91,.16],[.09,.86]])
        mapping = {'5':5,'6':6}
        flags = {5:set(),6:{'collapse'}}
        args = ([5,6],[5,6],mapping,scores,scores,[[.8,.9],[.9,.8]],flags,{5:set(),6:set()})
        self.assertEqual(individual_edges(*args),{'5':5})
        scores[1,0] = .87
        self.assertEqual(individual_edges(*args),{})

    def test_blank_foreground(self):
        labels,info=exclusive_masks(np.full((2,5,5),-1),[10,12])
        self.assertFalse(labels.any())
        self.assertEqual(info[0]['flags'],['collapse'])

    def test_exit_swap_and_equal_score(self):
        scores=np.array([[.12,.84],[.92,.1]])
        mapping,reason,_,_=assignment([scores,scores],[8,9],[8,13])
        self.assertEqual(mapping,{'8':13,'9':8})
        self.assertEqual(reason,'mask_exit')
        self.assertEqual(assignment([np.full((2,2),.9)],[1,2],[1,2])[1],'ambiguous_exit')

    def test_reverse_pixel_evidence_does_not_override_collapse_or_identity_changes(self):
        forward={'8':13,'9':8}
        inverse={'13':8,'8':9}
        scores=[[.81,.85],[.82,.77]]
        self.assertTrue(consistent_return(scores,forward,inverse,{'fragmented'}))
        self.assertFalse(consistent_return(scores,forward,inverse,{'collapse'}))
        self.assertFalse(consistent_return(scores,forward,{'8':8,'13':9},set()))
        self.assertFalse(consistent_return([[.4,.9],[.9,.9]],forward,inverse,set()))

    def test_partial_or_unsupported_exit(self):
        self.assertEqual(assignment([],[],[1,2])[1],'no_closed_exit')
        self.assertEqual(assignment([np.array([[.4,.01],[.01,.92]])],[1,2],[1,2])[1],'ambiguous_exit')

    def test_prompts_exclude_low_confidence_and_shared_points(self):
        own=np.tile([25,25,.9],(17,1))
        own[0,2]=.1
        other=np.tile([42,40,.8],(17,1))
        other[0,:]=[32,32,1.]
        box,points,labels=prompt({1:own,2:other},{1:{'bbox':[20,20,20,40]},2:{'bbox':[30,20,20,40]}},
                                 1,(10,10,70,80))
        np.testing.assert_array_equal(box,[10,10,30,50])
        self.assertEqual(labels.count(1),1)
        self.assertEqual(labels.count(0),1)
        self.assertTrue(np.all(points[-1:]==[32,30]))

    def test_exit_hypothesis_uses_keypoint_support(self):
        mask=np.zeros(SHAPE,np.uint8)
        mask[101:116,101:116]=1
        good=np.tile([109,109,.9],(8,1))
        bad=np.tile([128,129,.9],(8,1))
        with_points=exit_score(mask,[100,100,30,30],good)
        self.assertGreater(with_points,exit_score(mask,[100,100,30,30],bad))
        self.assertEqual(exit_score(mask,[0,0,20,20],None),0.)


if __name__ == '__main__':
    unittest.main()
