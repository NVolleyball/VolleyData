---
status: active
updated: 2026-12-01 23:55
---

# WHAM 完整视频推理与官方示例审阅

## 当前状态

- **目标**：配通 WHAM + SMPL 视频前端、DPVO 相机运动估计与 3D 网格恢复链路，评估其在 `pose_motion` 方向的可复用性。
- **当前阶段**：两段官方 README 示例（`IMG_9732` 660 帧、`drone_video` 664 帧）的 local / global 共 4 份完整结果已交付并归档；人类审阅反馈**目前看着效果差强人意**（`approval.json` 标为 `needs_work`）。
- **运行中实验**：无；已归档至 `/share/XiaoYiFei/volley_data/Archived/eval/20261201_pose_motion_wham_official/`（统一审阅入口 `http://127.0.0.1:18765/r/wham-official/review/index.html`）。
- **待人类决策**：无即时阻塞项（待用户后续决定是否继续在 VNL 真实排球短片上测试 WHAM，或调研其他 3D 人体姿态/运动恢复方案）。
- **下一步**：保留已跑通的 WHAM + DPVO 运行环境与产物作为基线参照，待用户后续决策方向。

## 推进脉络

> 严格按 `YYYY-MM-DD HH:MM` 时间倒序排列。

- [-] **2026-12-01 23:55 | 人类审阅反馈与实验归档**：用户评估官方示例效果“差强人意”；4 份 `approval.json` 标记 `needs_work`，实验目录归档（内部符号链接已同步重定向）并更新 HTTP 映射 → [实验记录](../notes/experiments/pose_motion/2026-12-01-wham-official.md)。
- [x] **2026-12-01 22:39 | 官方示例 local/global 全流程交付**：以 Eigen 3.4.0 重编译解决 DPVO CUDA 阻塞，修复中途入镜轨迹的相机角速度帧对齐，完成 `IMG_9732` 与 `drone_video` 原生帧率全长恢复、网格渲染与 SSH 审阅交付 → [运行记录](../notes/implemented/pose_motion/2026-12-01-wham-video-runtime.md) / [实验记录](../notes/experiments/pose_motion/2026-12-01-wham-official.md)。
