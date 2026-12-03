"""对几何、训练隔离、结构比较与正式四回合审计做可重复验证。"""
import os
from pathlib import Path
import unittest

import numpy as np

from . import rally_linkage_v4 as v4


class GeometryTests(unittest.TestCase):
    def setUp(self):
        self.camera=np.array([[400,0,0,0],[0,350,-280,0],[0,0,1,12]],float)
        self.physical=dict(drag=.035,gravity=9.81,substeps=16)
        self.net=dict(x_m=9.,y_range_m=[-.5,9.5],penetration_tolerance_m=.05,heights_m={'女排':2.24,'男排':2.43})

    def test_hip_and_span_independently_gate_body_support(self):
        cfg=dict(hip_max_m=.60,span_max_m=1.35)
        self.assertTrue(v4.is_low_pose(.55,1.15,cfg))
        self.assertFalse(v4.is_low_pose(.55,1.60,cfg))
        self.assertFalse(v4.is_low_pose(.75,1.15,cfg))

    def test_low_reach_and_height_under_bad_wrist(self):
        cfg=dict(heights_m=[.15,1.],reach_m=.45,wrist_weight=.15,ray_sigma_px=4.,wrist_height_sigma_m=.25)
        uv=v4.base.project(self.camera,[4,5,.65])[0]
        p=v4.low_anchor(self.camera,uv,[4.1,5],[8,7,2],cfg)
        self.assertLessEqual(np.linalg.norm(p[:2]-[4.1,5]),.45+1e-8)
        self.assertTrue(.15<=p[2]<=1.)

    def test_forward_reach_uses_ball_ray_and_wrist_height(self):
        support=np.array([4.,3.])
        wrist=np.array([4.75,3.10,.60])
        uv=v4.base.project(self.camera,wrist)[0]
        cfg=dict(heights_m=[.15,.85],reach_m=1.1,ray_sigma_px=4.,wrist_height_sigma_m=.12)
        p=v4.low_anchor(self.camera,uv,support,wrist,cfg)
        np.testing.assert_allclose(p,wrist,atol=1e-4)
        self.assertGreater(np.linalg.norm(p[:2]-support),.7)
        self.assertLess(np.linalg.norm(v4.base.project(self.camera,p)[0]-uv),.01)

    def test_penetration_is_continuous_at_warning_threshold(self):
        plan=dict(net=self.net,select=dict(penetration_scale_px2=320.,penetration_scale_m=1.))
        def cost(depth,within=True):
            return v4.penetration_cost(dict(net_height_m=2.43,z_net=2.43-.05-depth,within_width=within),plan)
        self.assertEqual(cost(-.1),0)
        self.assertLess(cost(1e-5),1e-6)
        self.assertAlmostEqual(cost(.2),4*cost(.1))
        self.assertEqual(cost(.3,False),0)

    def test_crowded_labels_use_distinct_rectangles(self):
        from .rally_linkage_v4_report import label_positions
        points=[(210,140),(210,142),(211,140),(208,142)]
        boxes=label_positions(points,['172','174','280','281'],[])
        for i,(l,t,r,b) in enumerate(boxes):
            self.assertTrue(all(not(l<=x<=r and t<=y<=b) for x,y in points))
            for ll,tt,rr,bb in boxes[:i]:
                self.assertTrue(r<=ll or rr<=l or b<=tt or bb<=t)

    def test_net_interpolation_both_directions_and_width(self):
        for start,end in [(7.,10.),(11.,8.)]:
            positions=np.array([[start,2,3],[end,2,1.5]])
            n=v4.crossing([0,.6],positions,30,25,self.net,2.43)
            self.assertAlmostEqual(n['frame_net'],40)
            self.assertAlmostEqual(n['z_net'],2.)
            self.assertTrue(n['net_penetration'])
            positions[:,1]=10
            self.assertFalse(v4.crossing([0,.6],positions,30,25,self.net,2.43)['net_penetration'])

    def test_net_endpoints_no_crossing_and_gender(self):
        p=np.array([[6,0,3],[9,0,2.4]])
        self.assertAlmostEqual(v4.crossing([0,.5],p,10,30,self.net,2.24)['frame_net'],25)
        self.assertFalse(v4.crossing([0,.5],p-1,10,30,self.net,2.24)['crosses_plane'])
        for title,h in [('新比赛 男排',2.43),('新比赛 女排',2.24)]:
            self.assertEqual(v4.net_height(dict(title=title),self.net),h)
        with self.assertRaises(ValueError):
            v4.net_height(dict(title='未知赛事'),self.net)

    def test_training_interpolation_never_consults_odd_pixels_or_extrapolates(self):
        even={2:[10,5],4:[20,15],12:[40,30]}
        uv,fs=v4.train_pixel(3,even,6)
        np.testing.assert_array_equal(uv,[15,10])
        self.assertEqual(fs,[2,4])
        for f in [1,8,13]:
            self.assertIsNone(v4.train_pixel(f,even,6)[0])

    def test_continuous_floor_fit_ignores_naive_endpoint(self):
        fps=25.
        p0=[4.,3.,2.8]
        end=[11.,4.,.105]
        flight=v4.base.shooting_flight(p0,end,16.3/fps,fps,self.physical)
        cams={f:self.camera for f in range(35)}
        train={f:v4.base.project(self.camera,flight.at(f/fps))[0] for f in range(2,14,2)}
        cfg=dict(window_frames=3.,z_m=.105,minimum_fit_samples=3,pixel_sigma=4.,time_sigma_frames=10000.,
                 rebound_window=16,rebound_min_samples=3,rebound_min_vertical_turn_px_frame=2.,rebound_sigma_px=4.)
        b=dict(frame=16,original_frame=16,uv=v4.base.project(self.camera,[12.,6.,.105])[0])
        fl,xyz,audit=v4.fit_floor(dict(frame=0,xyz=p0),b,cams,train,fps,dict(physical=self.physical,floor=cfg))
        self.assertAlmostEqual(audit['t_land_frame'],16.3,places=3)
        np.testing.assert_allclose(xyz,end,atol=1e-4)
        self.assertGreater(audit['floor_shift_m'],2.)
        self.assertGreater(fl.positions[-2,2],.105)
        self.assertEqual(v4.rebound_check(b,audit,cams,train,dict(floor=cfg))['status'],'insufficient_observations')

    def test_rebound_requires_resolved_reversal(self):
        cams={f:self.camera for f in range(30)}
        cfg=dict(window_frames=3.,z_m=.105,rebound_window=12,rebound_min_samples=3,rebound_min_vertical_turn_px_frame=2.)
        fs=[2,4,6,16,18,20]
        train={f:[100+f,200-3*abs(f-10)] for f in fs}
        out=v4.bounce_branches(fs[:3],10,cams,train,cfg)
        self.assertEqual(out[-1],'projected_branches_crosscheck')
        train={f:[100+f,200+3*f] for f in fs}
        self.assertEqual(v4.bounce_branches(fs[:3],10,cams,train,cfg)[-1],'no_resolved_image_reversal')

    def test_selector_rejects_holdout_pixels_at_input(self):
        with self.assertRaisesRegex(ValueError,'偶数训练'):
            v4.Selector({}, {}, {}, {5:[100,100]}, [], {})

    def test_confident_hand_across_players(self):
        kp=np.zeros((17,3))
        kp[9]=[20,40,.9]
        people={(20,7):{'keypoints':kp}}
        evidence=v4.nearest_hand(dict(frame=20,uv=[11,20]),people,{20:[11,20]},
            dict(select=dict(hand_window_frames=2,interpolation_gap_frames=6,nearby_hand_px=22),pose=dict(confidence_threshold=.3)))
        self.assertTrue(evidence['has_nearby_player_hand'])
        self.assertEqual(evidence['nearest_hand']['mot_id'],7)
        self.assertAlmostEqual(evidence['nearest_hand']['distance_px'],1.)

    def test_background_outlier_not_a_contact_or_adjacent_point(self):
        cams={f:self.camera for f in range(10,21)}
        obs={f:np.array([100+f,100.]) for f in cams}
        obs[15]+=np.array([210.,0.])
        cfg=dict(pixel_margin_px=8.,max_physical_height_m=12.,max_speed_m_s=38.)
        bad=v4.isolated(obs,[8,23],cams,30.,cfg)
        self.assertEqual(set(bad),{15})
        clean={f:np.array([100+f,100.]) for f in cams}
        self.assertFalse(v4.isolated(clean,[8,23],cams,30.,cfg))


@unittest.skipUnless(os.environ.get('VOLLEY_RALLY_V4_EXPERIMENT'),'需要正式四回合产物')
class DeliveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root=Path(os.environ['VOLLEY_RALLY_V4_EXPERIMENT'])
        cls.results=v4.read(cls.root/'results.json')['variants']
        cls.logs=v4.read(cls.root/'decision_log.json')['clips']
        cls.plan=v4.read(cls.root/'plan.json')

    def test_fixed_source_holdout_recomputed_and_train_clean(self):
        for i,base in enumerate(self.results[v4.BASE]):
            cid=base['clip']['id']
            old=v4.read(self.root/'v3/clips'/cid/'result-tight_human.json')
            held=sorted(f for s in old['segments'] for f in s['holdout_frames'])
            self.assertEqual(old['holdout'],base['common_holdout']['all'])
            obs={o['frame']:o['uv'] for o in old['observations']}
            masks=v4.read(self.root/'clips'/cid/'isolated.json')
            for mode in self.results:
                r=self.results[mode][i]
                pred={f:p for s in r['segments'] for f,p in zip(s['frames'],s['uv'])}
                self.assertEqual(r['common_holdout']['frames'],held)
                self.assertEqual(v4.metrics(held,pred,obs),r['common_holdout']['all'])
                clean=sorted(set(held)-set(map(int,masks['all_observations'])))
                self.assertEqual(v4.metrics(clean,pred,obs),r['common_holdout']['clean'])
                if mode!=v4.BASE:
                    train={f for s in r['segments'] for f in s['train_frames']}
                    self.assertFalse(train.intersection(held))
                    self.assertFalse(train.intersection(map(int,masks['train_only'])))

    def test_global_weak_subsets_and_winner(self):
        for log in self.logs.values():
            weak=[r for r in log[v4.STRUCT] if r['action']=='keep_drop']
            for row in weak:
                self.assertEqual(len(row['alternatives']),2**len(weak))
                best=min((t for t in row['alternatives'] if t['score'] is not None),key=lambda t:t['score'])
                self.assertEqual(row['decision']=='drop',row['event'] in best['dropped'])
                self.assertGreater(row['retained_penalty_px2'],0.)

    def test_net_choice_has_train_gain_and_normal_flights(self):
        accepted,rejected=0,0
        for log in self.logs.values():
            for r in log[v4.STRUCT]:
                if r['action']!='net_split':
                    continue
                if r['decision']=='insert':
                    chosen=next(t for t in r['trials'] if t['frame']==r['node']['frame'])
                    self.assertTrue(chosen['admissible'])
                    self.assertLess(chosen['score'],r['unsplit_score'])
                    self.assertGreaterEqual(chosen['sse_gain_fraction'],self.plan['net']['min_split_sse_gain_fraction'])
                    self.assertTrue(all(0<s<=38 for s in chosen['speeds_m_s']))
                    accepted+=1
                else:
                    rejected+=1
        self.assertGreater(min(accepted,rejected),0)

    def test_timing_bounds_source_frames_and_refetched_ground(self):
        modified=0
        for idx,r in enumerate(self.results[v4.FULL]):
            cid=r['clip']['id']
            records=v4.read(self.root/'clips'/cid/'players.json')
            base=self.results[v4.STRUCT][idx]
            self.assertEqual([e['id'] for e in r['events']],[e['id'] for e in base['events']])
            self.assertTrue(np.all(np.diff([e['frame'] for e in r['events']])>0))
            for e in r['events']:
                if not e['mot_id'] or e['frame']==e['original_frame']:
                    continue
                modified+=1
                self.assertLessEqual(abs(e['frame']-e['original_frame']),2)
                if e['pose']:
                    player=next(p for p in records[e['frame']-r['valid_frames'][0]]['players'] if p['id']==e['mot_id'])
                    self.assertEqual(e['pose']['ground_xyz'],[*player['xy'],player['z']])
                trials=[t for x in self.logs[cid][v4.FULL] if x['action']=='timing' and x['event']==e['id'] for t in x['trials'] if t['frame']==e['frame'] and 'ray_frames' in t]
                self.assertTrue(trials)
                self.assertTrue(all(f%2==0 for t in trials for f in t['ray_frames']))
        self.assertGreater(modified,0)

    def test_low_pose_geometry_without_label_trigger(self):
        r=next(c for c in self.results[v4.FULL] if c['clip']['id']=='18949_r035')
        for f in [91,215]:
            e=next(e for e in r['events'] if e['original_frame']==f)
            self.assertEqual(e['pose']['source'],'wham_lowest_body_support')
            self.assertIn('low_pose_deweighted_wrist',e['flags'])
            reach=np.linalg.norm(np.array(e['xyz'][:2])-e['low_pose']['support_xyz'][:2])
            self.assertLessEqual(reach,self.plan['low_pose']['reach_m']+1e-8)

    def test_serves_do_not_gain_unobserved_blocks_or_tape_turns(self):
        assessed=0
        for c in self.results[v4.STRUCT]:
            log=self.logs[c['clip']['id']][v4.STRUCT]
            for row in log:
                if row['action']!='net_split':
                    continue
                start=next(e for e in c['events'] if e['id']==row['between'][0])
                if start['kind']!='serve':
                    continue
                self.assertEqual(row['decision'],'uncut')
                for t in row['trials']:
                    if 'tape_only' in t:
                        self.assertTrue(t['tape_only'])
                        self.assertGreaterEqual(t['y_bounds'][0],0.)
                        self.assertLessEqual(t['y_bounds'][1],9.)
                        self.assertLessEqual(t['z_bounds'][1],row['net']['net_height_m']+.25)
                        assessed+=1
        self.assertGreaterEqual(assessed,2)

    def test_tight_contact_resists_net_penalty_and_preserves_floor(self):
        c=next(r for r in self.results[v4.FULL] if r['clip']['id']=='16121_r001')
        e=next(e for e in c['events'] if e['original_frame']==172)
        self.assertTrue(e['original_tight_wrist'])
        self.assertEqual(e['frame'],172)
        self.assertLess(e['endpoint_reprojection_px'],4.)
        self.assertLess(c['holdout']['max_px'],30.)
        rows=[r for r in self.logs[c['clip']['id']][v4.FULL] if r['action']=='timing' and r['event']==e['id']]
        self.assertTrue(all('score' not in t for r in rows for t in r['trials'] if abs(t['dt'])==2))

    def test_mens_spikes_remain_unsplit_and_low_saves_meet_ray(self):
        for mode in [v4.FULL,v4.STRUCT]:
            c=next(r for r in self.results[mode] if r['clip']['id']=='18949_r035')
            ids={e['id'] for e in c['events']}
            self.assertFalse(ids.intersection(['e5','e11']))
            np.testing.assert_allclose(c['events'][-1]['xyz'],[15.685,9.287,.105],atol=.015)
            for e in c['events']:
                if e['original_frame'] in [91,215]:
                    self.assertLessEqual(e['endpoint_reprojection_px'],4.)
                    self.assertLessEqual(e['xyz'][2],.85)
                    self.assertGreater(np.linalg.norm(np.array(e['xyz'][:2])-e['low_pose']['support_xyz'][:2]),.6)

    def test_womens_net_has_training_ray_and_bounded_contact(self):
        for mode in [v4.FULL,v4.STRUCT]:
            c=next(r for r in self.results[mode] if r['clip']['id']=='16121_r049')
            row=next(r for r in self.logs[c['clip']['id']][mode] if r.get('frames')==[209,251])
            self.assertEqual(row['decision'],'insert')
            trial=next(t for t in row['trials'] if t['frame']==row['node']['frame'])
            self.assertTrue(trial['tape_only'])
            self.assertIn(220,trial['local_measured_frames'])
            self.assertTrue(all(f%2==0 for f in trial['local_measured_frames']))
            self.assertLessEqual(trial['xyz'][2],row['net']['net_height_m']+.25)
            self.assertLess(abs(trial['xyz'][1]-trial['y_linear']),.8)
            self.assertLess(trial['local_ray_rmse_px'],20.)
            base=next(q for q in self.results[v4.BASE] if q['clip']['id']==c['clip']['id'])
            held=next(s['holdout_frames'] for s in base['segments'] if s['frames'][0]==209)
            pred={f:u for s in c['segments'] for f,u in zip(s['frames'],s['uv'])}
            obs={o['frame']:o['uv'] for o in c['observations']}
            self.assertLess(v4.metrics(held,pred,obs)['rmse_px'],20.)

    def test_inputs_preserved_and_physical_gate_independent(self):
        self.assertEqual((self.root/'annotations.json').read_bytes(),(self.root/'v3/annotations.json').read_bytes())
        self.assertTrue(v4.read(self.root/'gate_checks.json')['passed'])
        for c in self.results[v4.FULL]:
            for i,s in enumerate(c['segments']):
                np.testing.assert_array_equal(s['xyz'][0],c['events'][i]['xyz'])
                np.testing.assert_array_equal(s['xyz'][-1],c['events'][i+1]['xyz'])
                self.assertGreaterEqual(np.min(np.array(s['xyz'])[:,2]),0)
                if s['degradation']:
                    self.assertIsNone(s['speed0_m_s'])
                    self.assertIn(s['degradation'],s['flags'])
                else:
                    self.assertLessEqual(s['peak_speed_m_s'],38)

    def test_all_photos_and_pending_review(self):
        manifest=v4.read(self.root/'review/visual_audit/manifest.json')
        validation=v4.read(self.root/'review/visual_audit/validation.json')
        self.assertTrue(validation['passed'])
        self.assertEqual(validation['tile_count'],sum(len(x['modes'])*len(x['rows']) for x in manifest['images']))
        self.assertEqual(len({r['path'] for r in manifest['images']}),5)
        for img in manifest['images']:
            self.assertEqual((self.root/img['path']).stat().st_size,img['bytes'])
        self.assertFalse(v4.read(self.root/'review/approval.json')['quality_approved'])


if __name__=='__main__':
    unittest.main()
