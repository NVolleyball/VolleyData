# ball_interaction 模块（现态快照）

> 本文件只描述当前生效状态，严格控制在 80 行以内。详细设计、演进与实验证据均放在 `.agents/notes/` 中，这里只放链接。

## 职责与边界

- **负责**：排球的检测与追踪、二维与三维球轨迹恢复，以及触球时刻与触球球员的交互关联（对应方向 3，主要归属功能主线 A）。
- **不负责**：宏观比赛回合与回放时间结构切分（由 `temporal_events` 负责，两者在触球事件上可互相提供证据）；全局球员身份追踪（由 `game_state` 负责）。

## 当前唯一有效入口

使用共享权重或准备环境前，在仓库根加载 `source ./paths.local.sh`；变量约定见根 [AGENTS.md](../AGENTS.md#机器路径约定)。

二维检测入口为 `runtime/run.py`：使用 WASB 官方排球权重进行短片球检测。运行环境复用 `../game_state/runtime/setup_env.sh` 建立的 `external-data/volley3d/envs/core/bin/python`；参数为 `--video <视频> --output experiments/<运行目录>/wasb`。

三维物理边界实验入口为 `runtime/physics_oracle.py --experiment experiments/<运行目录> run|report`，读取已冻结的 `plan.json`；复用上述 Python 环境。给定两个三维接触点与时间的求解函数为 `runtime/physics_solver.py::fit_flight`；不负责从视频估计这些输入。具体复现、缓存路径与协议见 [物理实验记录](../.agents/notes/experiments/ball_interaction/2026-12-01-physics-oracle.md)。

VNL 人工辅助诊断入口为 `runtime/vnl_physics.py --experiment experiments/<运行目录> run|report`，消费冻结的 `plan.json`、`annotations.json`、既有逐帧场地单应性及 WASB 候选。先运行 `run` 再 `report`；已有完整结果时跳过计算。它通过相机假设与重投影估计端点高度，不是自动触球检测或完整 Volley3D 复现。配置与边界见 [VNL 球路诊断](../.agents/notes/experiments/ball_interaction/2026-12-02-vnl-physics-diagnostic.md)。

人手联动诊断入口为 `runtime/human_linkage.py --experiment experiments/<运行目录> prepare|run|report`，用 `external-data/volley3d/envs/wham/bin/python` 执行。复用已归档球点、场地 D 组与 WHAM-MOT 缓存，比较直接人体端点、射线融合和人体先验约束拟合；原球路作为固定对照。人工触球人/时刻与起落仍是输入，缺失/低置信端点拒绝，重叠保留警告。配置、HTTP 审阅与失败边界见[联动实验记录](../.agents/notes/experiments/ball_interaction/2026-12-02-human-linkage.md)。

连续回合联动当前修复入口为 `runtime/rally_linkage_v3.py --experiment <运行目录> prepare|run|check|report`，使用同一 WHAM Python 环境。`prepare` 只读复用 v2 与共享 WHAM/MOT/WASB，冻结 `vnl_rally_human_linkage_v3`；依次 `run`、`check`、`report` 生成 tight/fixed 双变体、硬红线、三方对照及六张拼图。可信人体水平偏移≤0.25 m（fixed 为0）；段内球点只更新弱节点；所有1–2帧段显式非物理降级。求解和审阅统一使用最低足部/特殊姿态支撑点接地。历史入口 `rally_linkage.py` 及 v2 归档保持只读对照，不重跑模型。

v3 本轮产物已归档至 `${VOLLEY_DATA_ROOT}/Archived/eval/20261203_ball_interaction_rally_linkage_v3/`，审阅 slug 为 `vnl-rally-linkage-v3`；详见[v3 连续回合记录](../.agents/notes/experiments/ball_interaction/2026-12-03-rally-linkage-v3.md)。`runtime/check_rally_linkage_http.py --experiment <目录> --url <报告根HTTP>` 验证页面、JSON、首中尾 Range 和只读审批；浏览器测试仍为 `test_rally_linkage_review.cjs`，在隔离副本验证三变体、事件圈和远程保存。

## 关键目录与文件

- `runtime/run.py`：输出逐帧 CSV、所有候选点、结果 JSON 与叠加视频。
- `runtime/check_tracknet.py`：TrackNetV3 / InpaintNet 随机权重前向、反向检查，参数 `--output experiments/<运行目录>/tracknet`。
- `runtime/physics_review.html`：三维球路、误差敏感性及远程审批模板；测试为 `test_physics_solver.py` 和隔离浏览器脚本 `test_physics_review.cjs`。
- `runtime/vnl_physics_review.html`：VNL 逐帧投影、三维假设、完整变体与远程审阅；测试为 `test_vnl_physics.py`、`test_vnl_physics_review.cjs`。
- [运行记录与复现命令](../.agents/notes/implemented/2026-12-01-volley3d-runtime.md)。
- VNL 双模型批次复用本模块入口；编排与三路审阅模板位于 `../game_state/runtime/vnl_batch.py`、`vnl_review.html`，参数及选片冻结在实验 `plan.json`，不改动 WASB 默认阈值。

## 当前已知限制与约束

- 二维追踪、三维轨迹恢复与人球交互理解作为模块内部不同子问题保留，具体技术路线待调研后确定。
- WASB 已完成 VNL 8 段 / 4,170 帧诊断，已获人类整体认可并归档，仍存在明确有效球漏检；候选覆盖不是召回率。配置、完整输出和 HTTP 审阅见 [VNL 实验记录](../.agents/notes/experiments/2026-12-01-vnl-dual-baseline.md)。
- 未取得 Volley3D 重训的 TrackNetV3 排球权重；随机权重检查不表示球检测能力。未实现视频到三维球路的完整恢复或触球归属。
- 物理边界求解已完成 1,484 组受控合成条件验证，已获人类认可并归档；触球时间和漏分段会显著影响轨迹。仅证明同物理模型下的实现与敏感性，不证明真实球路精度或 WASB 足够可用。
- 两段 VNL 自由飞行区间的首轮 24 个物理假设已交付归档，人类反馈“看起来非常不准确”，审批 `needs_changes`。两个基准拟合均触及高度下限，男排端点偏出场地；本批缺少原版所需的三维手部端点，不能代表原版效果。该失败基线原样保留，现由人手联动入口继续验证[2D 联动方案](../.agents/notes/proposed/2026-12-02-mainline-a-2d-linkage.md)。
- 人手联动两段初步结果已获用户整体视觉认可，范围不含米制精度或自动化。四个连续回合共37节点、33段；v2 人类审批为 `needs_changes`，历史证据见[连续回合记录](../.agents/notes/experiments/ball_interaction/2026-12-02-rally-linkage.md)。v3 已交付紧约束、统一接地、腕点门控与短段降级并归档（见[v3 连续回合记录](../.agents/notes/experiments/ball_interaction/2026-12-03-rally-linkage-v3.md)）；人类审阅认可女排新增 `16121_r049` 的 2D 平面观感，男排新增 `18949_r035` 与整体记 `needs_changes`（暴露假擦拦弱节点掰弯扣球、f91 跪地接球偏移、原片中途垂直偏差与非触球起跳漂移）。未证明自动触球、全回合恢复质量或米制精度。
- 资料入口：[Volley3D 资源记录](../.agents/notes/implemented/2026-12-01-volley3d-resources.md)。

## 关联权威文档

- 整体框架与方向职责：[2026-12-01-project-framework.md](../.agents/notes/implemented/2026-12-01-project-framework.md)
