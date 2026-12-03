"""通用合成情形与缓存契约，不把已见视频的数字当作算法规则。"""
import copy
import unittest
import numpy as np

from rally_occlusion_repair import configuration
from rally_occlusion_algorithms import (overlap_flags,detect_gap,hard_anchor,identity_gate,reconstruct,
                                        split_tracklets,connect_global,pair_cost)
from rally_occlusion_features import unit,local_features
from test_auto_grounding import sample

CFG=configuration()


def signal():
    tr,a,b=sample();n=len(tr['q']);tr.update(raw=tr['world'][:,0].copy(),untrusted=np.zeros(n,bool),features=np.tile(np.eye(1,512)[0],(n,1)))
    return tr,a,b


def fragment(mid,first,last,embedding=None,x=4,velocity=(0,0),side='L'):
    embedding=np.eye(1,512)[0] if embedding is None else embedding
    return {'id':mid,'mot_id':mid,'first':first,'last':last,'side':side,'start_xy':np.array([x,4.]),'end_xy':np.array([x,4.]),
            'velocity_in':np.array(velocity),'velocity_out':np.array(velocity),'embedding':embedding,
            'regions':np.tile(unit(np.ones(192)),(3,1)),'jersey_number':None,
            'observations':[{'frame':f} for f in range(first,last+1)]}


class OcclusionTests(unittest.TestCase):
    def test_pair_iou_and_small_box_containment(self):
        rows=[{'frame':0,'mot_id':i,'bbox':bb} for i,bb in enumerate([[0,0,10,20],[1,1,10,20],[30,0,10,20],[32,2,2,2]])]
        overlap_flags(rows,CFG['overlap']);self.assertTrue(all(o['untrusted'] for o in rows))
        self.assertGreater(rows[0]['max_iou'],.45);self.assertEqual(rows[3]['max_ioa'],1)

    def test_short_gaps_three_four_five_bridge_segments(self):
        for gap in [3,4,5]:
            tr,a,b=signal();m=(a+b)//2;tr['q'][m:m+gap]=np.nan;tr['segment'][m+gap:]=1
            events,_=detect_gap(tr,CFG['detector']);self.assertEqual(len(events),1)
            self.assertLessEqual(abs(events[0]['a']-a),1);self.assertLessEqual(abs(events[0]['b']-b),1)
            self.assertEqual(events[0]['max_missing_run'],gap)

    def test_long_gap_cannot_be_fitted(self):
        tr,a,b=signal();tr['q'][a+3:a+10]=np.nan
        self.assertFalse(any(e['a']<=a+3 and e['b']>=a+10 for e in detect_gap(tr,CFG['detector'])[0]))

    def test_hard_contact_and_overlap_anchor_rejection(self):
        tr,a,b=signal();air=np.zeros(len(tr['raw']),bool);air[a+1:b]=True
        p,info=hard_anchor(tr['raw'],tr,a,-1,air,CFG['grounding']);self.assertIsNotNone(p)
        tr['contact'][:a+1]=.1;p,info=hard_anchor(tr['raw'],tr,a,-1,air,CFG['grounding'])
        self.assertIsNone(p);self.assertEqual(info['reason'],'low_contact_rejected')
        tr['untrusted'][a-4:a+1]=True;p,info=hard_anchor(tr['raw'],tr,a,-1,air,CFG['grounding'])
        self.assertEqual(info['reason'],'overlap_rejected')

    def test_identity_mismatch_hard_rejects_arc(self):
        tr,a,b=signal();tr['features'][b:]=np.eye(1,512,1)[0]
        out,events,_=reconstruct(tr,[{'a':a,'b':b}],CFG['grounding'],CFG['filter'])
        self.assertEqual(events[0]['status'],'identity_mismatch_rejected');self.assertTrue(np.isnan(out[a:b+1]).all())

    def test_overlap_null_cannot_be_smoothing_filled(self):
        tr,a,b=signal();tr['untrusted'][10:13]=True
        out,_,_=reconstruct(tr,[],CFG['grounding'],{**CFG['filter'],'gap_fill_max_frames':5})
        self.assertTrue(np.isnan(out[10:13]).all())

    def test_good_synthetic_jump_preserved(self):
        tr,a,b=signal();events,_=detect_gap(tr,CFG['detector'])
        out,events,_=reconstruct(tr,events,CFG['grounding'],CFG['filter'])
        self.assertEqual(events[0]['status'],'corrected');self.assertTrue(np.isfinite(out[a:b+1]).all())

    def test_split_overlap_and_appearance_and_conservation(self):
        n=40;emb=np.tile(np.eye(1,512)[0],(n,1));emb[27:]=np.eye(1,512,1)[0]
        rows=[{'frame':f,'mot_id':1,'feature_index':f,'xy':[4,4],'untrusted':10<=f<=13} for f in range(n)]
        seg,log=split_tracklets(rows,emb,np.ones((n,3,192)),[],CFG['connector'],25)
        self.assertTrue(log['appearance_cuts']);self.assertEqual(len(log['removed_observations']),4)
        self.assertEqual(sum(len(s['observations']) for s in seg)+4,n)
        self.assertFalse(any(s['first']<10 and s['last']>13 for s in seg))

    def test_near_net_fragment_keeps_whole_track_side(self):
        n=30;emb=np.tile(np.eye(1,512)[0],(n,1))
        rows=[{'frame':f,'mot_id':1,'feature_index':f,'xy':[8 if f<20 else 9.3,4],
               'untrusted':18<=f<=20} for f in range(n)]
        segments,_=split_tracklets(rows,emb,np.ones((n,3,192)),[],CFG['connector'],25)
        self.assertEqual(len(segments),2)
        self.assertEqual([s['side'] for s in segments],['L','L'])

    def test_global_one_to_one_cross_id_relink(self):
        e=np.eye(1,512,1)[0];ss=[fragment(0,0,10),fragment(1,0,10,e,x=6),fragment(2,15,25,e,x=6),fragment(3,15,25)]
        chains,log=connect_global(ss,25,CFG['connector'])
        self.assertEqual({(d['from'],d['to']) for d in log['accepted']},{(0,3),(1,2)})
        self.assertEqual(len(chains),2)

    def test_ambiguity_and_simultaneous_identity_are_not_merged(self):
        ss=[fragment(0,0,10),fragment(1,15,25),fragment(2,15,25)]
        chains,log=connect_global(ss,25,CFG['connector']);self.assertFalse(log['accepted'])
        self.assertTrue(any(x['reason']=='ambiguity_rejected' for x in log['rejected']))
        self.assertIsNone(pair_cost(ss[1],ss[2],25,CFG['connector']))

    def test_side_speed_and_seed_conflicts(self):
        a,b=fragment(0,0,10),fragment(1,15,25,x=16,side='R')
        self.assertIsNone(pair_cost(a,b,25,CFG['connector']));b['side']='L'
        self.assertIsNone(pair_cost(a,b,25,CFG['connector']))
        b=fragment(1,15,25);_,log=connect_global([a,b],25,CFG['connector'],seeds={0:'L1',1:'L2'})
        self.assertFalse(log['accepted']);self.assertEqual(log['rejected'][0]['reason'],'seed_identity_conflict')

    def test_multiregion_and_motion_change_cost(self):
        a,b=fragment(0,0,10),fragment(1,20,30,x=5,velocity=(2.5,0));a['velocity_out']=np.array([2.5,0])
        clean=pair_cost(a,b,25,CFG['connector'],True);self.assertAlmostEqual(clean['motion_error_m'],0)
        b['velocity_in']=np.array([-2.5,0]);a['velocity_out']=np.array([-2.5,0])
        bad=pair_cost(a,b,25,CFG['connector'],True);self.assertGreater(bad['cost'],clean['cost'])
        b['regions']=-b['regions'];cost=pair_cost(a,b,25,{**CFG['connector'],'unmatched_cost':5},True)
        self.assertGreater(cost['local_distance'],clean['local_distance'])
        rgb=np.full((120,60,3),[200,30,20],np.uint8);f=local_features(rgb,CFG['features'])
        self.assertEqual(f.shape,(3,192));np.testing.assert_allclose(np.linalg.norm(f,axis=1),1,atol=1e-6)

    def test_ocr_conflicts_hard_rejected_only_enhanced(self):
        a,b=fragment(0,0,10),fragment(1,15,25);a['jersey_number']='12';b['jersey_number']='15'
        self.assertIsNone(pair_cost(a,b,25,CFG['connector'],True));self.assertIsNotNone(pair_cost(a,b,25,CFG['connector'],False))


if __name__=='__main__':unittest.main()
