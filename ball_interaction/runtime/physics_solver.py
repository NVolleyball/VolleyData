"""给定两端三维接触位置与飞行时长，拟合重力和二次阻力下的初速度。"""
from dataclasses import dataclass
import math

import numpy as np
from scipy.optimize import minimize


@dataclass
class Flight:
    times: np.ndarray
    positions: np.ndarray
    velocity0: np.ndarray
    optimizer_success: bool
    endpoint_residual: float
    evaluations: int
    message: str

    def at(self, times):
        """只在拟合区间内插值，禁止静默延拓或时间缩放。"""
        query = np.asarray(times, dtype=float)
        if np.any(query < -1e-10) or np.any(query > self.times[-1] + 1e-10):
            raise ValueError('查询时间不在飞行区间内')
        return np.stack([np.interp(query, self.times, self.positions[:, axis])
                         for axis in range(3)], axis=-1)


def ballistic_velocity(p0, p1, duration, gravity=9.81):
    if not np.isfinite(duration) or duration <= 0:
        raise ValueError('飞行时长必须为正有限数')
    velocity = (np.asarray(p1, dtype=float) - np.asarray(p0, dtype=float)) / duration
    return velocity + np.array([0., 0., .5 * gravity * duration])


def step_sizes(duration, fps, substeps):
    """末步允许不足一帧；不把 29.97 fps 或接触时间强制取整。"""
    step = 1. / (fps * substeps)
    count = int(math.floor(duration / step + 1e-10))
    values = [step] * count
    remainder = duration - sum(values)
    if remainder > 1e-10:
        values.append(remainder)
    elif values:
        values[-1] += remainder
    return values


def integrate(p0, v0, steps, drag=.035, gravity=9.81, keep_path=True):
    """半隐式 Euler：先更新速度，再用新速度更新位置；阻力单位 1/m。"""
    x, y, z = map(float, p0)
    vx, vy, vz = map(float, v0)
    path = [(x, y, z)] if keep_path else None
    for dt in steps:
        damping = drag * math.sqrt(vx * vx + vy * vy + vz * vz)
        vx, vy, vz = (vx - damping * vx * dt,
                      vy - damping * vy * dt,
                      vz - (gravity + damping * vz) * dt)
        x, y, z = x + vx * dt, y + vy * dt, z + vz * dt
        if keep_path:
            path.append((x, y, z))
    return np.asarray(path if keep_path else [x, y, z])


def fit_flight(p0, p1, duration, fps=25., substeps=1, drag=.035, gravity=9.81,
               xatol=1e-5, fatol=1e-12, maxiter=2000):
    p0, p1 = np.asarray(p0, dtype=float), np.asarray(p1, dtype=float)
    if p0.shape != (3,) or p1.shape != (3,) or not np.isfinite([p0, p1]).all():
        raise ValueError('两端位置必须是有限三维向量')
    if not np.isfinite([fps, drag, gravity]).all() or fps <= 0 or drag < 0 or gravity <= 0:
        raise ValueError('帧率/物理参数无效')
    if not isinstance(substeps, int) or substeps < 1:
        raise ValueError('子步数必须是正整数')
    guess = ballistic_velocity(p0, p1, duration, gravity)
    steps = step_sizes(duration, fps, substeps)

    def objective(velocity):
        delta = integrate(p0, velocity, steps, drag, gravity, keep_path=False) - p1
        value = float(delta @ delta)
        return value if math.isfinite(value) else 1e100

    optimum = minimize(objective, guess, method='Nelder-Mead',
                       options={'xatol': xatol, 'fatol': fatol, 'maxiter': maxiter})
    path = integrate(p0, optimum.x, steps, drag, gravity)
    times = np.r_[0., np.cumsum(steps)]
    times[-1] = duration
    return Flight(times, path, optimum.x, bool(optimum.success),
                  float(np.linalg.norm(path[-1] - p1)), int(optimum.nfev), str(optimum.message))


def analytic_flight(p0, p1, duration, samples=201, gravity=9.81):
    """无阻力对照使用解析解；只用于与含阻力参考轨迹作区分。"""
    velocity = ballistic_velocity(p0, p1, duration, gravity)
    times = np.linspace(0, duration, samples)
    path = np.asarray(p0)[None, :] + times[:, None] * velocity
    path[:, 2] -= .5 * gravity * times ** 2
    return Flight(times, path, velocity, True, float(np.linalg.norm(path[-1] - p1)), 0, '无阻力解析解')
