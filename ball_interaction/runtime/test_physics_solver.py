"""用解析力学、独立积分器和时间边界检查物理求解器。"""
import unittest
import numpy as np
from scipy.integrate import solve_ivp

from ball_interaction.runtime.physics_solver import Flight, analytic_flight, fit_flight, step_sizes
from ball_interaction.runtime.physics_oracle import metrics


class PhysicsTests(unittest.TestCase):
    def test_absolute_time_error_is_not_phase_aligned_away(self):
        # 同一空间线段晚发生0.1秒；归一化相位比较会错误得到零误差。
        times = np.linspace(0, 1, 101)
        xyz = np.c_[times, times*0, times*0]
        flight = Flight(times, xyz, np.array([1., 0., 0.]), True, 0., 0, '测试')
        truth = lambda t: np.c_[t, t*0, t*0]
        plan = {'evaluation_samples': 201, 'solver': {'accepted_endpoint_residual_m': 1e-4}}
        result = metrics(flight, truth, 1., .1, .1, plan)
        self.assertAlmostEqual(result['rmse_m'], .1, places=12)
        self.assertAlmostEqual(result['coverage_fraction'], .9, places=12)
        self.assertEqual(result['comparison_interval'], [.1, 1.])

    def test_vacuum_analytic_reference(self):
        p0, v0, duration = np.array([1., 2., 3.]), np.array([4., -2., 6.]), .73
        p1 = p0 + v0 * duration + np.array([0., 0., -.5 * 9.81 * duration ** 2])
        result = analytic_flight(p0, p1, duration)
        np.testing.assert_allclose(result.velocity0, v0, atol=1e-12)
        fine = fit_flight(p0, p1, duration, fps=30000/1001, substeps=16, drag=0)
        self.assertTrue(fine.optimizer_success)
        self.assertLess(fine.endpoint_residual, 1e-5)
        expected = p0 + result.times[:, None] * v0
        expected[:, 2] -= .5 * 9.81 * result.times ** 2
        self.assertLess(np.max(np.linalg.norm(fine.at(result.times) - expected, axis=1)), 1e-4)

    def test_independent_drag_reference_and_convergence(self):
        p0, v0, duration = [1., 2., 2.8], [18., 1., 3.], .9
        def rhs(_, state):
            v = state[3:]
            return np.r_[v, np.array([0., 0., -9.81]) - .035 * np.linalg.norm(v) * v]
        truth = solve_ivp(rhs, [0, duration], p0 + v0, method='DOP853',
                          rtol=1e-11, atol=1e-13, dense_output=True)
        times = np.linspace(0, duration, 201)
        errors = []
        for substeps in [1, 4, 16]:
            fit = fit_flight(p0, truth.y[:3, -1], duration, substeps=substeps)
            self.assertTrue(fit.optimizer_success)
            self.assertLess(fit.endpoint_residual, 1e-5)
            errors.append(np.sqrt(np.mean(np.sum((fit.at(times) - truth.sol(times)[:3].T)**2, axis=1))))
        self.assertLess(errors[1], errors[0])
        self.assertLess(errors[2], errors[1])
        self.assertLess(errors[2], .01)

    def test_translation_and_horizontal_rotation_equivariance(self):
        p0, p1, duration = np.array([1., 2., 2.]), np.array([8., 4., 1.]), .7
        a = fit_flight(p0, p1, duration)
        shift = np.array([10., -4., .1])
        b = fit_flight(p0 + shift, p1 + shift, duration)
        np.testing.assert_allclose(b.positions - a.positions, np.tile(shift, (len(a.times), 1)), atol=1e-4)
        rotation = np.array([[0., -1., 0.], [1., 0., 0.], [0., 0., 1.]])
        c = fit_flight(rotation @ p0, rotation @ p1, duration)
        np.testing.assert_allclose(c.positions, a.positions @ rotation.T, atol=1e-4)

    def test_fractional_duration_and_invalid_input(self):
        steps = step_sizes(.361, 30000/1001, 1)
        self.assertAlmostEqual(sum(steps), .361, places=12)
        self.assertTrue(all(0 < dt <= 1001/30000 + 1e-12 for dt in steps))
        with self.assertRaises(ValueError):
            fit_flight([0, 0, 1], [1, 1, 1], 0)
        with self.assertRaises(ValueError):
            fit_flight([0, 0, np.nan], [1, 1, 1], .5)
        fit = fit_flight([0, 0, 1], [1, 1, 1], .5)
        with self.assertRaises(ValueError):
            fit.at([-.01, .51])


if __name__ == '__main__':
    unittest.main()
