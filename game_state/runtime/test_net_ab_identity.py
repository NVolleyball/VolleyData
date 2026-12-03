"""用合成冲突核查名单守恒、分段传播与融合，不依赖外部模型。"""
import unittest

from net_ab_identity import assign, choose
from net_ab_windows import conflict_windows


def fixture(pairs, n=16, vanish=None, extra=()):
    vanish = vanish or {}
    obs = []
    members = [1,2,3,*extra]
    roster = [dict(id=f'L{mid}',side='L',states=[]) for mid in members[:3]]
    for f in range(n):
        for m in members:
            if f in vanish.get(m,[]):
                continue
            conflicts = [next(iter(pair-{m})) for pair in pairs.get(f,[]) if m in pair]
            obs.append(dict(frame=f,mot_id=m,side='L',bbox=[1,1,1,1],raw_overlap_risk=bool(conflicts),
                            same_side_risk=bool(conflicts),untrusted=bool(conflicts),conflicts=conflicts))
            if m <= 3:
                roster[m-1]['states'].append(dict(frame=f,mot_id=m,bbox=[1,1,1,1]))
    return obs,roster,conflict_windows(obs,roster,(0,n-1))


def owners(grouped,frame):
    return {o['mot_id']:label for label,rows in grouped.items() for o in rows if o['frame']==frame}


def proposal(mapping):
    return dict(accepted=bool(mapping), mapping=mapping, reason='test')


class LocalIdentityTests(unittest.TestCase):
    def test_detect_boundary_buffer_and_transient_gaps(self):
        _,_,windows = fixture({4:[{1,2}],6:[{1,2}]})
        self.assertEqual(len(windows),1)
        self.assertEqual(windows[0]['before'],[1,2,3])
        self.assertEqual(windows[0]['after'],[7,8,9])

    def test_two_alerts_separated_by_clean_period(self):
        _,_,windows = fixture({4:[{1,2}],9:[{1,2}]})
        self.assertEqual(len(windows),2)

    def test_three_way_closed_group(self):
        _,_,ws = fixture({4:[{1,2},{2,3}]})
        self.assertEqual(ws[0]['lanes'],['L1','L2','L3'])

    def test_alert_even_if_lower_mid_ignored_as_transient(self):
        obs,p,_ = fixture({4:[{1,2}]})
        next(o for o in obs if (o['frame'],o['mot_id'])==(4,1))['untrusted']=False
        self.assertEqual(len(conflict_windows(obs,p,(0,15))),1)

    def test_missing_clean_frames_preserved(self):
        _,_,ws = fixture({0:[{1,2}],15:[{2,3}]})
        self.assertEqual([w['reason'] for w in ws],['no_clean_entry','no_clean_exit'])

    def test_swap_does_not_change_third_lane(self):
        obs,p,ws = fixture({4:[{1,2}]})
        g,_,_ = assign(obs,p,ws,{'w001':proposal({'1':2,'2':1})})
        self.assertEqual(owners(g,5),{2:'L1',1:'L2',3:'L3'})
        self.assertEqual(owners(g,4)[3],'L3')
        self.assertTrue(owners(g,4)[2].startswith('U'))

    def test_diagonal_pair_keeps_continuous_observation_input_to_gate(self):
        obs,p,ws = fixture({4:[{1,2}]})
        g,_,_ = assign(obs,p,ws,{'w001':proposal({'1':1,'2':2})})
        self.assertEqual(owners(g,4),owners(g,5))

    def test_second_swap_composes_with_first(self):
        obs,p,ws = fixture({4:[{1,2}],10:[{2,3}]})
        g,_,_ = assign(obs,p,ws,{'w001':proposal({'1':2,'2':1}), 'w002':proposal({'2':3,'3':2})})
        self.assertEqual(owners(g,11),{1:'L2',2:'L3',3:'L1'})

    def test_rejection_keeps_local_unknowns_and_does_not_poison_other_slots(self):
        obs,p,ws = fixture({4:[{1,2}]})
        g,_,_ = assign(obs,p,ws,{'w001':proposal({})})
        exited=owners(g,15)
        self.assertEqual(exited[3],'L3')
        self.assertTrue(exited[1].startswith('U'))
        self.assertNotEqual(exited[1],exited[2])
        self.assertEqual(sum(map(len,g.values())),len(obs))

    def test_extra_detection_has_no_power_to_steal_a_slot(self):
        obs,p,ws = fixture({4:[{1,4}]},extra=[4])
        self.assertEqual(ws[0]['reason'],'outside_roster')
        g,_,_ = assign(obs,p,ws,{'w001':proposal({})})
        self.assertEqual(owners(g,5)[1],'L1')
        self.assertTrue(owners(g,5)[4].startswith('U'))

    def test_non_bijective_proposal_rejected(self):
        obs,p,ws = fixture({4:[{1,2}]})
        for bad in ({'1':2,'2':2},{'1':3,'2':1}):
            with self.assertRaises(ValueError):
                assign(obs,p,ws,{'w001':proposal(bad)})

    def test_partial_certification_preserves_only_the_healthy_member(self):
        obs,p,ws = fixture({4:[{1,2}]})
        partial = {**proposal({}), 'partial_mapping':{'1':1}}
        g,_,_ = assign(obs,p,ws,{'w001':partial})
        self.assertEqual(owners(g,5)[1],'L1')
        self.assertTrue(owners(g,5)[2].startswith('U'))
        self.assertEqual(choose('AB',partial,proposal({'1':2,'2':1}))['route'],'A')
        self.assertEqual(choose('AB',partial,proposal({'1':1,'2':2}))['locked_by_a'],{'1':1})

    def test_handoff(self):
        yes=proposal({'1':1,'2':2})
        no=proposal({})
        self.assertEqual(choose('AB',yes,no)['route'],'A')
        self.assertEqual(choose('AB',no,yes)['route'],'B')
        self.assertFalse(choose('A',no,yes)['accepted'])
        self.assertFalse(choose('B',yes,no)['accepted'])


if __name__ == '__main__':
    unittest.main()
