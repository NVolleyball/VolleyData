"""连续回合物理求解与正式输出契约检查。"""
import json
import os
from pathlib import Path
import unittest
import numpy as np
from .rally_linkage import shooting_flight
from .physics_solver import fit_flight


class ShootingTests(unittest.TestCase):
    def test_matches_existing_solver(self):
        physical={'gravity':9.81,'drag':.035,'substeps':16}
        for fps,p0,p1,duration in [(29.97002997,[1,5,2.8],[15,3,1.],1.001),(25,[9,8,2.8],[4,2,.8],.4),(25,[9,8,3],[9.2,8.1,2.9],.04)]:
            with self.subTest(fps=fps,duration=duration):
                fast=shooting_flight(p0,p1,duration,fps,physical)
                reference=fit_flight(p0,p1,duration,fps=fps,**physical)
                np.testing.assert_allclose(fast.at(np.linspace(0,duration,21)),reference.at(np.linspace(0,duration,21)),atol=1e-4)
                np.testing.assert_allclose(fast.at([0,duration]),[p0,p1],atol=1e-4)

    def test_does_not_extrapolate(self):
        f=shooting_flight([0,0,1],[1,1,1],1,25,{'gravity':9.81,'drag':.035,'substeps':16})
        for t in [-.01,1.01]:
            with self.assertRaises(ValueError):f.at([t])

    def test_invalid_duration(self):
        with self.assertRaises(ValueError):shooting_flight([0,0,1],[1,1,1],0,25,{'gravity':9.81,'drag':.035,'substeps':16})


@unittest.skipUnless(os.environ.get('VOLLEY_RALLY_EXPERIMENT'),'需要正式结果路径')
class RallyDeliveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root=Path(os.environ['VOLLEY_RALLY_EXPERIMENT']);cls.results=json.loads((cls.root/'results.json').read_text())

    def test_all_frozen_clips_retained(self):
        plan=json.loads((self.root/'inference-plan.json').read_text())
        self.assertEqual({c['id'] for c in plan['clips']},{c['clip']['id'] for c in self.results['clips']})

    def test_shared_nodes_and_coverage(self):
        for c in self.results['clips']:
            fs=set()
            for i,s in enumerate(c['segments']):
                self.assertEqual(s['frames'],list(range(c['events'][i]['frame'],c['events'][i+1]['frame']+1)))
                np.testing.assert_allclose(s['xyz'][0],c['events'][i]['xyz'],atol=1e-10)
                np.testing.assert_allclose(s['xyz'][-1],c['events'][i+1]['xyz'],atol=1e-10)
                self.assertLess(s['endpoint_residual_m'],1e-4);fs.update(s['frames'])
            self.assertEqual(fs,set(range(c['events'][0]['frame'],c['events'][-1]['frame']+1)))

    def test_floor_and_fallback_disclosed(self):
        for c in self.results['clips']:
            for e in c['events']:
                if e['kind']=='floor':self.assertAlmostEqual(e['xyz'][2],.105,places=6)
                if e['mot_id'] is not None and e['pose'] is None:self.assertTrue(e['fallback_reason'])
                self.assertTrue(np.isfinite(e['xyz']).all())

    def test_train_holdout_disjoint_and_no_endpoint_leakage(self):
        for c in self.results['clips']:
            for s in c['segments']:
                self.assertFalse(set(s['train_frames'])&set(s['holdout_frames']))
                for name,parity in [('train',0),('holdout',1)]:
                    for f in s[name+'_frames']:
                        self.assertEqual(f%2,parity);self.assertGreater(f,s['frames'][0]+2);self.assertLess(f,s['frames'][-1]-2)





class V3BoundaryTests(unittest.TestCase):
    def setUp(self):
        from . import rally_linkage_v3 as v3
        self.v3=v3
        self.physical={'gravity':9.81,'drag':.035,'substeps':16}
        self.camera=np.array([[100,0,20,0],[0,100,20,0],[0,0,1,10]],float)
        self.fit={'maximum_endpoint_shift_m':[.25/np.sqrt(2),.25/np.sqrt(2),.30],'prior_sigma_m':[.12,.12,.20],'trusted_endpoint_sigma_px':40.}

    def test_tight_horizontal_norm_and_vertical_bounds_under_extreme_pixels(self):
        e={'prior_xyz':[4,3,2.8],'uv':[10000,-10000]}
        p=self.v3.bounded_human_fit(e,self.camera,self.fit,'tight_human');d=p-e['prior_xyz']
        self.assertLessEqual(np.linalg.norm(d[:2]),.25+1e-10)
        self.assertLessEqual(abs(d[2]),.30+1e-10)

    def test_fixed_bvp_ignores_conflicting_pixels_exactly(self):
        e={'prior_xyz':[4,3,2.8],'uv':[10000,-10000]}
        p=self.v3.bounded_human_fit(e,self.camera,self.fit,'fixed_human')
        np.testing.assert_array_equal(p,e['prior_xyz'])
        xyz,_,_,reason,_=self.v3.flight_segment(p,[10,3,1],list(range(31)),30,self.physical,{})
        self.assertIsNone(reason);np.testing.assert_array_equal(xyz[0],p);np.testing.assert_array_equal(xyz[-1],[10,3,1])

    def test_lowest_feet_and_kneeling_support_are_mesh_based(self):
        verts=np.zeros((6890,3));verts[:,2]=10.;verts[self.v3.FOOT_IDS]=[[0,.5,10],[0,.6,10],[1,.2,10],[1,.3,10]]
        rot=np.array([[1,0,0],[0,0,-1],[0,1,0]],float)
        support,uv,source,ids=self.v3.support_point(verts,rot,100)
        self.assertEqual(source,'wham_soft_pitch_feet');self.assertEqual(ids,[3387,6787]);self.assertGreater(support[1],.3)
        xy=self.v3.homography_points(np.eye(3),[uv]);np.testing.assert_allclose(xy[0],uv)
        verts[100]=[2,1.5,10]
        support,uv,source,ids=self.v3.support_point(verts,rot,100,True)
        self.assertEqual(source,'wham_lowest_body_support');self.assertIn(100,ids);np.testing.assert_allclose(support,verts[100]);np.testing.assert_allclose(uv,self.v3.project_camera(support)/2)

    def test_reject_bad_wrist_try_other_then_both_reject(self):
        kp=np.zeros((17,3));kp[[9,10],2]=.9;kp[9,:2]=[200,200];kp[10,:2]=[20,20]
        joints=np.zeros((17,3));joints[9,2]=1.65;joints[10,2]=2.8
        config={'confidence_threshold':.3,'wrist_max_distance_px':30,'wrist_max_distance_body':.35,'minimum_height_m':{'attack':2}}
        e={'uv':[10,10],'kind':'attack'}
        chosen,audit=self.v3.wrist_gate(kp,joints,np.zeros(3),np.zeros(3),e,100,config)
        self.assertEqual(chosen[0]['wrist'],10);self.assertIn('wrist_implausible_action_height',audit[0]['reasons']);self.assertIn('wrist_ball_distance',audit[0]['reasons'])
        kp[10,2]=.1;chosen,audit=self.v3.wrist_gate(kp,joints,np.zeros(3),np.zeros(3),e,100,config)
        self.assertIsNone(chosen);self.assertTrue(all(not x['accepted'] for x in audit))

    def test_short_net_has_no_physical_speed_even_with_observation(self):
        for fs in [[172,173,174],[280,281]]:
            xyz,speed,err,reason,raw=self.v3.flight_segment([0,0,3],[6,0,3],fs,25,self.physical,{173:[20,20]})
            self.assertEqual(reason,'short_net_degraded');self.assertIsNone(speed);self.assertIsNone(raw);np.testing.assert_allclose(xyz,np.linspace([0,0,3],[6,0,3],len(fs)))

    def test_excess_speed_degraded_without_silently_clipping(self):
        xyz,speed,err,reason,raw=self.v3.flight_segment([0,0,3],[10,0,3],list(range(5)),25,self.physical,{})
        self.assertEqual(reason,'speed_limit_degraded');self.assertIsNone(speed);self.assertGreater(raw,38);np.testing.assert_array_equal(xyz[-1],[10,0,3])


@unittest.skipUnless(os.environ.get('VOLLEY_RALLY_EXPERIMENT'),'需要正式结果路径')
class V3DeliveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root=Path(os.environ['VOLLEY_RALLY_EXPERIMENT']);cls.results=json.loads((cls.root/'results.json').read_text())

    def test_both_variants_and_all_gates(self):
        from .rally_linkage_v3 import gate_checks
        self.assertEqual(set(self.results['variants']),{'tight_human','fixed_human'})
        self.assertTrue(gate_checks(self.results)['passed'])
        for c in self.results['variants']['fixed_human']:
            for e in c['events']:
                if e['pose']:np.testing.assert_array_equal(e['xyz'],e['prior_xyz'])

    def test_gate_detects_injected_violations(self):
        import copy
        from .rally_linkage_v3 import gate_checks
        d=copy.deepcopy(self.results);c=d['variants']['tight_human'][0]
        e=next(e for e in c['events'] if e['pose']);e['xyz'][0]=e['prior_xyz'][0]+.3
        c['segments'][0]['xyz'][1][2]=-.1;c['segments'][0]['speed0_m_s']=39
        c['segments'][1]['xyz'][0][0]+=.01
        failures=[x['category'] for x in gate_checks(d)['checks'] if not x['passed']]
        for name in ['human_separation','above_ground','physical_speed','node_continuity','shared_continuity']:self.assertIn(name,failures)

    def test_player_ground_and_solver_ground_are_identical(self):
        for c in self.results['clips']:
            players=json.loads((self.root/'clips'/c['clip']['id']/'players-v3.json').read_text())
            for e in c['events']:
                if e['pose']:
                    p=next(x for x in players[e['frame']-c['valid_frames'][0]]['players'] if x['id']==e['mot_id'])
                    np.testing.assert_array_equal(e['pose']['ground_xyz'],[*p['xy'],p['z']]);self.assertTrue(p['source'].startswith('wham'))

    def test_diagnosis_is_single_isolated_background_point(self):
        d=json.loads((self.root/'clips/16121_r049/residual-diagnosis.json').read_text())
        self.assertEqual(d['flagged_frames'],[147]);self.assertEqual(d['all_holdout']['n'],78);self.assertEqual(d['diagnostic_holdout']['n'],77)
        for frame in [146,148]:
            p=next(x for x in d['observations'] if x['frame']==frame);self.assertFalse(p['physical_outlier'])
        self.assertTrue(next(x for x in d['observations'] if x['frame']==147)['triplet_check']['infeasible'])

    def test_v2_same_holdout_and_candidates_preserved(self):
        old=json.loads((self.root/'v2/results.json').read_text())
        for c in self.results['clips']:
            before=next(x for x in old['clips'] if x['clip']['id']==c['clip']['id'])
            self.assertEqual([s['holdout_frames'] for s in before['segments']],[s['holdout_frames'] for s in c['segments']])
            p=self.root/'clips'/c['clip']['id']/'candidates.json';self.assertTrue(p.is_symlink())
            self.assertEqual(p.resolve(),(self.root/'v2/clips'/c['clip']['id']/'candidates.json').resolve())

    def test_named_bad_wrist_and_net_segments_disclosed(self):
        for variant,clips in self.results['variants'].items():
            men=next(c for c in clips if c['clip']['id']=='18949_r035');e=next(e for e in men['events'] if e['frame']==159)
            self.assertIsNone(e['pose']);self.assertIn('wrist_rejected',e['flags']);self.assertIn('wrist_rejected',e['fallback_reason'])
            men=next(c for c in clips if c['clip']['id']=='18949_r143')
            for a,b in [(172,174),(280,281)]:
                s=next(s for s in men['segments'] if s['frames'][0]==a);self.assertEqual(s['frames'][-1],b);self.assertEqual(s['degradation'],'short_net_degraded');self.assertIsNone(s['speed0_m_s'])

    def test_annotation_changes_explicit_and_kneeling_not_bbox(self):
        diff=json.loads((self.root/'annotation_diff.json').read_text());self.assertEqual(diff['protocol'],'vnl_rally_events_v3');self.assertEqual(len(diff['changes']),6)
        audit=json.loads((self.root/'clips/18949_r035/grounding-audit.json').read_text())
        row=next(x for x in audit['records'] if x['frame']==214 and x['id']==5);self.assertEqual(row['source'],'wham_lowest_body_support')
        jump=next(x for x in audit['jumps'] if x['frame']==290);self.assertEqual(jump['jump'],[279,302]);self.assertTrue(all(max(a['frames'])<=279 or min(a['frames'])>=302 for a in jump['anchors']))


class V3DiagnosisTests(unittest.TestCase):
    def test_physical_triplet_necessary_conditions(self):
        from .rally_linkage_v3_report import physical_triplet
        camera=np.array([[100,0,0,0],[0,100,0,0],[0,0,1,20]],float)
        smooth=physical_triplet([camera]*3,[[20,20],[21,20],[22,20]],[100,101,102],30)
        self.assertFalse(smooth['infeasible'])
        bad=physical_triplet([camera]*3,[[20,20],[100,20],[22,20]],[100,101,102],30)
        self.assertTrue(bad['infeasible']);self.assertEqual(bad['solver_status'],2)


if __name__=='__main__':unittest.main()
