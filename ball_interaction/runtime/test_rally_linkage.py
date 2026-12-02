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


if __name__=='__main__':unittest.main()
