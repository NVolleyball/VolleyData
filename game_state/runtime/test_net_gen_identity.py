import unittest

from net_ab_identity import assign
from net_gen_identity import expand_closed_windows, first_clean_seeds, four_person_partial, fuse_window


def birth_scene(history):
    states = {}
    observations = []
    for mid in (1, 2):
        states[mid] = []
        for f in range(10):
            if f < 4 and (mid == 2 or f < 4-history):
                continue
            o = dict(frame=f, mot_id=mid, side='L', bbox=[mid*3,0,1,1],
                     raw_overlap_risk=f==4, untrusted=f==4, same_side_risk=f==4)
            states[mid].append(o)
            observations.append(o)
    roster = [dict(id=f'L{mid}',side='L',states=rows) for mid, rows in states.items()]
    window = dict(id='w001',start=4,end=4,before=[],after=[5,6,7],reason='no_clean_entry',
                  lanes=['L1','L2'],side='L',incoming=[],outgoing=[1,2],eligible=False)
    return observations,roster,[window]


class LateSeedTest(unittest.TestCase):
    def test_no_link_across_first_unresolved_overlap(self):
        obs,roster,ws = birth_scene(2)
        births = first_clean_seeds(obs,roster,ws,3)
        decisions = {'w001':dict(accepted=False,mapping={},reason='no_clean_entry')}
        groups,_,log = assign(obs,roster,ws,decisions,births)
        self.assertEqual(min(o['frame'] for o in groups['L1']),7)
        self.assertEqual(min(o['frame'] for o in groups['L2']),7)
        self.assertEqual(sum(len(rows) for rows in groups.values()),len(obs))
        self.assertFalse(log['w001']['accepted'])
        self.assertEqual(len([o for k,rows in groups.items() if k.startswith('U') for o in rows]),8)

    def test_duplicated_boxes_cannot_initialize_new_roster(self):
        obs,roster,ws = birth_scene(2)
        for o in obs:
            o['bbox'] = [0,0,8,15]
        self.assertFalse(first_clean_seeds(obs,roster,ws,3))

    def test_established_or_absent_exit_remains_unresolved(self):
        obs,roster,ws = birth_scene(3)
        self.assertFalse(first_clean_seeds(obs,roster,ws,3))
        obs,roster,ws = birth_scene(1)
        ws[0]['after'].pop()
        self.assertFalse(first_clean_seeds(obs,roster,ws,3))

    def test_uncorroborated_single_exit_is_never_an_ab_pixel_bridge(self):
        a = dict(accepted=True,mapping={'1':1,'2':2},reason='mask_exit')
        b = dict(accepted=False,mapping={},reason='insufficient_trusted_pose_samples')
        w = dict(before=[0,1,2],after=[9])
        revision = dict(temporal_confirmation=True)
        self.assertFalse(fuse_window(a,b,w,revision)['accepted'])
        self.assertTrue(fuse_window(a,dict(b,accepted=True,mapping=a['mapping']),w,revision)['accepted'])
        self.assertTrue(fuse_window(a,b,dict(w,after=[9,10]),revision)['accepted'])

    def test_contradictory_full_routes_require_visible_part_support(self):
        a = dict(accepted=True,mapping={'1':2,'2':1,'3':3})
        b = dict(accepted=True,mapping={'1':1,'2':2,'3':3})
        revision = dict(part_consensus=True)
        self.assertEqual(fuse_window(a,b,{},revision,dict(unanimous_kpr=True))['mapping'],b['mapping'])
        mixed = fuse_window(a,b,{},revision,dict(unanimous_kpr=False))
        self.assertFalse(mixed['accepted'])
        self.assertEqual(mixed['partial_mapping'],{'3':3})
        self.assertEqual(fuse_window(a,dict(b,mapping=a['mapping']),{},revision)['route'],'A')

    def test_partial_four_way_requires_both_margins_and_never_completes_by_elimination(self):
        cost = [[.1,.4,.4,.4],[.4,.15,.17,.5],[.4,.17,.16,.5],[.5,.4,.4,.65]]
        result = dict(accepted=False,mapping={},reason='no_reachable_visible_permutation',
                      incoming=[1,2,3,4],outgoing=[1,2,3,5],appearance=cost,combined=cost)
        config = dict(min_assignment_margin=.04,max_appearance_distance=.42)
        partial = four_person_partial(result,config)
        self.assertEqual(partial['partial_mapping'],{'1':1})
        self.assertFalse(partial['accepted'])
        result['appearance'][0][1] = None
        self.assertNotIn('partial_mapping',four_person_partial(result,config))

    def test_four_way_only_accepts_complete_distinct_endpoints(self):
        w = dict(reason='large_group',lanes=['L1','L2','L3','L4'],before=[5,6],after=[15,16],
                 incoming=[1,2,3,4],outgoing=[1,5,3,4],eligible=False)
        complete,merged,missing = expand_closed_windows([w.copy(),dict(w,outgoing=[1,5,5,4]),dict(w,after=[])])
        self.assertTrue(complete['eligible'])
        self.assertFalse(merged['eligible'])
        self.assertFalse(missing['eligible'])


if __name__ == '__main__':
    unittest.main()
