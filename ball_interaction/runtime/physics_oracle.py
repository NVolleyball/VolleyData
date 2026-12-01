"""按冻结协议执行球路边界敏感性实验，生成唯一结果与 SSH 审阅页面。"""
import argparse
import json
import math
import os
from pathlib import Path
import platform
import resource
import shutil
import threading
import time

import numpy as np
import scipy
from scipy.integrate import solve_ivp

if __package__:
    from .physics_solver import analytic_flight, fit_flight
else:
    from physics_solver import analytic_flight, fit_flight

ROOT = Path(__file__).resolve().parents[2]


def read(path):
    return json.loads(path.read_text())


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(path.suffix + '.writing')
    partial.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False))
    partial.replace(path)


def reference(p0, v0, duration, plan):
    """参考使用独立的自适应高阶积分，从指定初速度前向生成。"""
    def rhs(_, state):
        velocity = state[3:]
        acceleration = np.array([0., 0., -plan['gravity']])
        acceleration -= plan['drag'] * np.linalg.norm(velocity) * velocity
        return np.r_[velocity, acceleration]
    spec = plan['reference']
    solution = solve_ivp(rhs, [0, duration], np.r_[p0, v0], method=spec['method'],
                         rtol=spec['rtol'], atol=spec['atol'],
                         max_step=spec['max_step_seconds'], dense_output=True)
    if not solution.success:
        raise RuntimeError(solution.message)
    return solution


def fit(p0, p1, duration, fps, method, plan):
    if method == 'vacuum_analytic':
        return analytic_flight(p0, p1, duration, samples=2001, gravity=plan['gravity'])
    return fit_flight(p0, p1, duration, fps=fps, substeps=int(method.split('_')[-1]),
                      drag=plan['drag'], gravity=plan['gravity'],
                      **{k: plan['solver'][k] for k in ['xatol', 'fatol', 'maxiter']})


def metrics(prediction, truth, true_duration, start_offset, end_offset, plan, true_v0=None):
    lo, hi = max(0., start_offset), min(true_duration, true_duration + end_offset)
    if hi <= lo:
        raise ValueError('时间标签没有共同区间')
    ts = np.linspace(lo, hi, plan['evaluation_samples'])
    error = np.linalg.norm(prediction.at(ts - start_offset) - truth(ts), axis=1)
    result = {'rmse_m': float(np.sqrt(np.mean(error**2))), 'max_error_m': float(error.max()),
              'endpoint_residual_m': prediction.endpoint_residual,
              'input_start_error_m': float(np.linalg.norm(prediction.positions[0] - truth(np.array([0.]))[0])),
              'input_end_error_m': float(np.linalg.norm(prediction.positions[-1] - truth(np.array([true_duration]))[0])),
              'coverage_fraction': float((hi - lo) / true_duration),
              'comparison_interval': [lo, hi], 'evaluations': prediction.evaluations,
              'optimizer_success': prediction.optimizer_success,
              'accepted': bool(prediction.optimizer_success and
                               prediction.endpoint_residual <= plan['solver']['accepted_endpoint_residual_m']),
              'optimizer_message': prediction.message}
    if true_v0 is not None:
        result['initial_velocity_error_mps'] = float(np.linalg.norm(prediction.velocity0 - true_v0))
    return result


def unit_vector(rng):
    direction = rng.normal(size=3)
    return direction / np.linalg.norm(direction)


def scenarios(plan, case_index):
    # 两个帧率用同一组方向和帧偏移，便于配对比较；秒级误差随帧率变化。
    rng = np.random.default_rng(np.random.SeedSequence([plan['seed'], case_index]))
    zero = np.zeros(3)
    for method in plan['baseline_methods']:
        yield dict(family='baseline', method=method, level=0, trial=0,
                   dp0=zero, dp1=zero, frame0=0, frame1=0, mode='none')
    for level in plan['position_noise_m']:
        for trial in range(plan['position_trials']):
            yield dict(family='position', method=plan['sensitivity_method'], level=level,
                       trial=trial, dp0=level*unit_vector(rng), dp1=level*unit_vector(rng),
                       frame0=0, frame1=0, mode='independent_endpoints')
    for axis in range(3):
        for sign in [-1, 1]:
            delta = zero.copy()
            delta[axis] = sign * plan['common_position_bias_m']
            yield dict(family='common_position_bias', method=plan['sensitivity_method'],
                       level=plan['common_position_bias_m'], trial=axis*2+(sign+1)//2,
                       dp0=delta, dp1=delta, frame0=0, frame1=0, mode='xyz'[axis])
    for mode in plan['time_modes']:
        for frames in plan['time_offsets_frames']:
            a, b = {'end_only': (0, frames), 'start_only': (frames, 0),
                    'common_shift': (frames, frames)}[mode]
            yield dict(family='time', method=plan['sensitivity_method'], level=abs(frames),
                       signed_frames=frames, trial=0, dp0=zero, dp1=zero,
                       frame0=a, frame1=b, mode=mode)
    for level in plan['combined_position_noise_m']:
        for trial in range(plan['combined_trials']):
            bound = plan['combined_time_bound_frames']
            a, b = rng.integers(-bound, bound+1, 2)
            yield dict(family='combined', method=plan['sensitivity_method'], level=level,
                       trial=trial, dp0=level*unit_vector(rng), dp1=level*unit_vector(rng),
                       frame0=int(a), frame1=int(b), mode='independent_endpoints_and_times')


def single_case(case, index, fps, plan):
    duration = case['duration']
    truth = reference(case['p0'], case['v0'], duration, plan)
    p0, p1 = np.array(case['p0']), truth.y[:3, -1]
    display_times = np.linspace(0, duration, 101)
    truth_xyz = truth.sol(display_times)[:3].T
    if truth_xyz[:, 2].min() < 0:
        raise ValueError(f'合成样本穿过地板：{case["id"]}；需另立配置，不能静默修剪')
    rows = []
    for i, spec in enumerate(scenarios(plan, index)):
        start, end = spec['frame0']/fps, spec['frame1']/fps
        duration_pred = duration + end - start
        prediction = fit(p0+spec['dp0'], p1+spec['dp1'], duration_pred, fps, spec['method'], plan)
        row = {k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in spec.items()}
        row.update(id=f'{case["id"]}_{fps:.5f}_{i:03d}', case=case['id'], fps=fps,
                   start_offset_s=start, end_offset_s=end,
                   metrics=metrics(prediction, lambda t: truth.sol(t)[:3].T,
                                   duration, start, end, plan, np.array(case['v0'])))
        sample = np.linspace(0, duration_pred, 101)
        row['display'] = {'time': (sample+start).tolist(), 'xyz': prediction.at(sample).tolist(),
                          'v0': prediction.velocity0.tolist()}
        rows.append(row)
    return {'protocol': plan['protocol'], 'case': case, 'fps': fps, 'p1': p1.tolist(),
            'truth': {'time': display_times.tolist(), 'xyz': truth_xyz.tolist()}, 'runs': rows}


def contact_case(case, fps, plan):
    a, b = case['duration_a'], case['duration_b']
    first = reference(case['p0'], case['v0'], a, plan)
    contact = first.y[:3, -1]
    second = reference(contact, case['v_after'], b, plan)
    end = second.y[:3, -1]

    def truth(times):
        values = np.empty((len(times), 3))
        before = times <= a
        values[before] = first.sol(times[before])[:3].T
        values[~before] = second.sol(times[~before]-a)[:3].T
        return values

    times = np.linspace(0, a+b, plan['evaluation_samples'])
    reference_xyz = truth(times)
    if reference_xyz[:, 2].min() < 0:
        raise ValueError('合成触球样本穿过地板')
    f0 = fit(case['p0'], contact, a, fps, plan['sensitivity_method'], plan)
    f1 = fit(contact, end, b, fps, plan['sensitivity_method'], plan)
    correct = np.empty_like(reference_xyz)
    before = times <= a
    correct[before] = f0.at(times[before])
    correct[~before] = f1.at(times[~before]-a)
    merged = fit(case['p0'], end, a+b, fps, plan['sensitivity_method'], plan)
    merged_xyz = merged.at(times)
    rows = []
    for name, xyz, success, residual in [
            ('correct_split', correct, f0.optimizer_success and f1.optimizer_success,
             max(f0.endpoint_residual, f1.endpoint_residual)),
            ('missed_contact', merged_xyz, merged.optimizer_success, merged.endpoint_residual)]:
        error = np.linalg.norm(xyz-reference_xyz, axis=1)
        rows.append({'id': f'{case["id"]}_{fps:.5f}_{name}', 'family': 'contact',
                     'case': case['id'], 'fps': fps, 'method': name, 'level': 0, 'trial': 0, 'mode': name,
                     'metrics': {'rmse_m': float(np.sqrt(np.mean(error**2))),
                                 'max_error_m': float(error.max()), 'endpoint_residual_m': residual,
                                 'contact_position_error_m': float(np.linalg.norm(merged.at([a])[0]-contact))
                                 if name == 'missed_contact' else f0.endpoint_residual,
                                 'coverage_fraction': 1., 'optimizer_success': bool(success),
                                 'accepted': bool(success and residual <= plan['solver']['accepted_endpoint_residual_m'])},
                     'display': {'time': times.tolist(), 'xyz': xyz.tolist()}})
    return {'protocol': plan['protocol'], 'case': dict(case, duration=a+b), 'fps': fps,
            'p1': end.tolist(), 'contact': {'time': a, 'xyz': contact.tolist()},
            'truth': {'time': times.tolist(), 'xyz': reference_xyz.tolist()}, 'runs': rows}


def monitor(root, stop):
    while True:
        item = {'unix_seconds': time.time(), 'loadavg': os.getloadavg(),
                'process_cpu_seconds': time.process_time(),
                'max_rss_kb': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                'completed_cases': len(list((root/'cases').glob('*.json')))}
        with (root/'resources.jsonl').open('a') as f:
            f.write(json.dumps(item)+'\n')
        if stop.wait(300):
            return


def run(root, plan):
    write(root/'environment.json', {'python': platform.python_version(),
          'numpy': np.__version__, 'scipy': scipy.__version__, 'processor': platform.processor(),
          'gpu_used': False})
    started = time.monotonic()
    stop = threading.Event()
    worker = threading.Thread(target=monitor, args=(root, stop), daemon=True)
    worker.start()
    try:
        for index, case in enumerate(plan['cases']+plan['contact_cases']):
            for fps_index, fps in enumerate(plan['fps_values']):
                path = root/'cases'/f'{case["id"]}_fps{fps_index}.json'
                if path.exists():
                    assert read(path)['protocol'] == plan['protocol']
                    continue
                data = single_case(case, index, fps, plan) if index < len(plan['cases']) else contact_case(case, fps, plan)
                write(path, data)
                print('已完成', case['id'], fps, len(data['runs']), '次求解', flush=True)
        write(root/'run-status.json', {'status': 'complete', 'elapsed_seconds': time.monotonic()-started,
                                      'cases': len(list((root/'cases').glob('*.json')))})
    finally:
        stop.set()
        worker.join()


def aggregate(rows):
    groups = {}
    for row in rows:
        key = (row['family'], row['method'], row['level'], row['mode'])
        groups.setdefault(key, []).append(row)
    stats = []
    for key, items in groups.items():
        errors = np.array([r['metrics']['rmse_m'] for r in items])
        stats.append(dict(zip(['family', 'method', 'level', 'mode'], key),
                          count=len(items), accepted=sum(r['metrics']['accepted'] for r in items),
                          median_rmse_m=float(np.median(errors)), p90_rmse_m=float(np.quantile(errors, .9)),
                          worst_rmse_m=float(errors.max()),
                          worst_point_error_m=max(r['metrics']['max_error_m'] for r in items),
                          max_endpoint_residual_m=max(r['metrics']['endpoint_residual_m'] for r in items),
                          min_coverage_fraction=min(r['metrics']['coverage_fraction'] for r in items)))
    return stats


def report(root, plan):
    rows, catalog = [], []
    for case in plan['cases']+plan['contact_cases']:
        for index, fps in enumerate(plan['fps_values']):
            path = root/'cases'/f'{case["id"]}_fps{index}.json'
            data = read(path)
            catalog.append({'id': case['id'], 'label': case['label'], 'fps': fps,
                            'file': str(path.relative_to(root)), 'contact_case': 'contact' in data})
            rows.extend([{k: v for k, v in r.items() if k != 'display'} for r in data['runs']])
    expected_single = sum(1 for _ in scenarios(plan, 0))
    expected = len(plan['fps_values']) * (len(plan['cases'])*expected_single + len(plan['contact_cases'])*2)
    assert len(rows) == expected and len({r['id'] for r in rows}) == expected
    assert all(np.isfinite([r['metrics']['rmse_m'], r['metrics']['max_error_m'],
                           r['metrics']['endpoint_residual_m']]).all() for r in rows)
    results = {'protocol': plan['protocol'], 'scope': plan['scope'], 'quality_approved': False,
               'catalog': catalog, 'runs': rows, 'summary': aggregate(rows),
               'total_runs': len(rows), 'failed_runs': [r['id'] for r in rows if not r['metrics']['accepted']],
               'note': '汇总包含全部数值有限结果；失败计数单列；p90来自固定合成样本，非真实比赛概率保证。'}
    write(root/'results.json', results)
    write(root/'validation.json', {'expected_runs': expected, 'actual_runs': len(rows),
          'unique_ids': True, 'finite_metrics': True, 'all_cases_present': True,
          'accepted_runs': sum(r['metrics']['accepted'] for r in rows),
          'failed_runs': results['failed_runs']})
    approval = root/'review/approval.json'
    if not approval.exists():
        write(approval, {'status': 'pending', 'human_approved': False, 'notes': '', 'cases': {}})
    shutil.copyfile(ROOT/'review_tools/client.js', root/'review/review-client.js')
    shutil.copyfile(Path(__file__).with_name('physics_review.html'), root/'review/index.html')
    make_plots(root, results)
    print(json.dumps({'runs': len(rows), 'failed': len(results['failed_runs']), 'summary': results['summary']}, ensure_ascii=False))


def make_plots(root, results):
    # 字体与缓存路径由执行环境指定，避免向系统临时目录写缓存。
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.font_manager import FontProperties
    font = FontProperties(fname='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc')
    fig, axes = plt.subplots(2, 2, figsize=(12, 8), constrained_layout=True)
    groups = results['summary']
    a = axes[0, 0]
    baseline = [next(g for g in groups if g['method'] == m) for m in ['vacuum_analytic', 'euler_1', 'euler_4', 'euler_16']]
    a.bar(range(4), [g['median_rmse_m']*100 for g in baseline], color='#427f88')
    a.set_xticks(range(4), ['无阻力解析', '每帧1步', '每帧4步', '每帧16步'], fontproperties=font)
    a.set_title('理想边界：积分与物理模型差异', fontproperties=font)
    a.set_ylabel('3D RMSE 中位数（cm）', fontproperties=font)
    a = axes[0, 1]
    spatial = sorted([g for g in groups if g['family']=='position'], key=lambda x:x['level'])
    a.plot([g['level']*100 for g in spatial], [g['median_rmse_m']*100 for g in spatial], 'o-', label='中位数')
    a.plot([g['level']*100 for g in spatial], [g['p90_rmse_m']*100 for g in spatial], 's--', label='p90')
    a.set_title('两端独立定长位置误差', fontproperties=font)
    a.set_xlabel('每个端点的误差幅度（cm）', fontproperties=font)
    a.set_ylabel('3D RMSE（cm）', fontproperties=font)
    a.legend(prop=font)
    a = axes[1, 0]
    for mode, label in [('end_only','仅结束时刻'), ('start_only','仅开始时刻'), ('common_shift','两端同向时移')]:
        temporal = sorted([g for g in groups if g['family']=='time' and g['mode']==mode], key=lambda x:x['level'])
        a.plot([g['level'] for g in temporal], [g['p90_rmse_m']*100 for g in temporal], 'o-', label=label)
    a.set_title('触球时间误差：同一绝对时间轴', fontproperties=font)
    a.set_xlabel('单个时间标签偏差绝对值（帧）', fontproperties=font)
    a.set_ylabel('3D RMSE p90（cm）', fontproperties=font)
    a.legend(prop=font)
    a = axes[1, 1]
    contact = [r for r in results['runs'] if r['family']=='contact' and r['fps']==25]
    case_ids = list(dict.fromkeys(r['case'] for r in contact))
    for shift, method, label in [(-.18, 'correct_split','保留触球'), (.18, 'missed_contact','漏掉触球')]:
        a.bar(np.arange(3)+shift, [next(r['metrics']['rmse_m'] for r in contact if r['case']==c and r['method']==method) for c in case_ids], width=.36, label=label)
    a.set_xticks(range(3), ['传球后进攻','网口折返','下压后救球'], fontproperties=font)
    a.set_ylabel('3D RMSE（m）', fontproperties=font)
    a.set_title('接触分段错误：25 fps', fontproperties=font)
    a.legend(prop=font)
    for a in axes.ravel():
        a.grid(axis='y', alpha=.2)
    fig.suptitle('受控合成三维轨迹敏感性；不是 VNL 实测精度', fontproperties=font)
    fig.savefig(root/'review/sensitivity.png', dpi=180)
    fig.savefig(root/'review/sensitivity.pdf')
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment', type=Path, required=True)
    parser.add_argument('stage', choices=['run', 'report'])
    args = parser.parse_args()
    root = args.experiment.resolve()
    root.relative_to(ROOT/'experiments')
    plan = read(root/'plan.json')
    (run if args.stage=='run' else report)(root, plan)


if __name__ == '__main__':
    main()
