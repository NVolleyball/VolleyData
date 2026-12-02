"""整分身份与缺失状态的契约检查，不将人帧覆盖测试当作精度评测。"""
import copy
import unittest

import numpy as np

from rally_tracking import associate_fragments, choose_roster, compile_player, fill_short_gaps, shot_bounds


CFG={'side_slots':6,'court_margin_m':3,'min_roster_fraction':.15,'link_max_seconds':1.2,
     'link_max_speed_m_s':6,'link_max_distance_m':4,'link_histogram_max_distance':.6,
     'link_ambiguity_margin':.2,'fill_max_seconds':.8,'fill_max_speed_m_s':8,
     'pose_bbox_discrepancy_warning_m':1.5}
FILTER={'order':5,'cutoff_hz':1.3,'gap_fill_max_frames':3,'edge_pad_frames':20}


def fragment(mid,first,last,x=4,side='L'):
    obs={f:{'xy':[x,4],'frame':f,'bbox':[10,10,5,20],'mot_id':mid} for f in range(first,last+1)}
    return {'mot_id':mid,'first':first,'last':last,'side':side,'median':np.array([x,4]),
            'observations':obs,'histogram':np.ones(192)/192}


class TestRally(unittest.TestCase):
    def test_roster_does_not_count_short_duplicate_as_thirteenth_player(self):
        tracks=[fragment(i,0,49,x=4 if i<6 else 14,side='L' if i<6 else 'R') for i in range(12)]
        tracks.append(fragment(99,10,10))
        roster,unused=choose_roster(tracks,50,CFG)
        self.assertEqual(len(roster),12);self.assertEqual([x['mot_id'] for x in unused],[99])
        with self.assertRaises(ValueError):choose_roster(tracks[:11],50,CFG)

    def test_fragment_association_rejects_overlap_team_and_ambiguity(self):
        base=fragment(1,0,20);base.update(aliases=[1],links=[])
        extras=[fragment(2,30,40,x=4.5),fragment(3,10,15),fragment(4,30,40,x=14,side='R')]
        roster=[copy.deepcopy(base)];remaining=associate_fragments(roster,extras,25,CFG)
        self.assertEqual(roster[0]['aliases'],[1,2]);self.assertEqual({x['mot_id'] for x in remaining},{3,4})
        rival=copy.deepcopy(base);rival['mot_id']=5
        roster=[copy.deepcopy(base),rival];associate_fragments(roster,extras[:1],25,CFG)
        self.assertTrue(all(not p['links'] for p in roster))

    def test_gaps_do_not_fill_long_or_impossible_motion(self):
        a=np.full((60,2),np.nan);a[0]=[0,0];a[6]=[1,0];a[40]=[2,0];a[43]=[12,0]
        result,mask=fill_short_gaps(a,25,CFG)
        self.assertTrue(np.isfinite(result[1:6]).all());self.assertEqual(mask.sum(),5)
        self.assertTrue(np.isnan(result[7:40]).all());self.assertTrue(np.isnan(result[41:43]).all())

    def test_shot_boundaries_never_cross_known_cut(self):
        images=[np.full((54,96,3),v,np.uint8) for v in [0]*5+[100]*10+[255]*4]
        start,end,_=shot_bounds(images,[7,12],40);self.assertEqual((start,end),(5,14))
        with self.assertRaises(ValueError):shot_bounds(images,[3,12],40)

    def test_unknown_shots_and_rejected_ground_remain_unknown(self):
        t=fragment(1,10,40);t.update(player_id='L1',aliases=[1],links=[])
        cached={'id':1,'valid_frames':[10,40],'corrected':[[4,4]]*31,
                'events':[{'takeoff':20,'landing':25,'status':'rejected'}]}
        cached['corrected'][12]=None
        plan={'config':CFG,'filter':FILTER}
        p=compile_player(t,{'tracks':[cached]},{f:np.eye(3) for f in range(10,41)},(10,40),50,25,plan)
        self.assertEqual(p['states'][0]['status'],'outside_main_shot')
        self.assertEqual(p['states'][0]['xy'],[None,None])
        for f in range(20,26):
            self.assertEqual(p['states'][f]['status'],'ground_rejected')
            self.assertEqual(p['states'][f]['xy'],[None,None])
        self.assertEqual(p['states'][15]['method'],'pose')


if __name__=='__main__':unittest.main()
