---
status: active
updated: 2026-12-02 21:22
---

# WHAM 完整视频推理与 VNL 人体恢复验证

## 当前状态

- **目标**：为主线 A（2D 球场化比赛状态重建）提供稳定跟人、可追溯的脚部/接地与手部相对高度线索；近景精细三维姿态精度解耦至主线 B 后续推进。
- **当前阶段**：MOT 身份/框驱动 WHAM 的两片 407 帧对照（`20261202_pose_motion_wham_mot`）已获人类阶段性认可（两段 `approval.json` 记为 `approved`，范围限定为主线 A 下游联动）；暂缓死磕极少数网口重叠帧的姿态串人。原原生前端 VNL 基线（`20261202_pose_motion_wham_vnl`）已按 20:15 反馈记为 `needs_changes`。
- **运行中实验**：无；全部实验已归档至 `${VOLLEY_DATA_ROOT}/Archived/eval/20261202_pose_motion_wham_mot/`（及原基线 `20261202_pose_motion_wham_vnl/`）。
- **待人类决策**：无；[MOT前端对照](http://127.0.0.1:18765/r/wham-mot/review/index.html)两段远程审批均已落盘 `approved`。
- **下一步**：直接复用已归档 `wham-mot` 输出推进跨模块 2D 联动（向 `game_state` 供给自动脚点/接触线索、向 `ball_interaction` 供给手部相对高度线索）；自动球员名单筛选、重叠低置信帧标记与主线 B 近景姿态精度留待联动验证后按需推进 → [主线 A 2D 联动方案](../notes/proposed/2026-12-02-mainline-a-2d-linkage.md)。

## 推进脉络

> 严格按 `YYYY-MM-DD HH:MM` 时间倒序排列。

- [x] **2026-12-02 21:22 | MOT前端获下游联动认可，转入跨模块 2D 联调**：用户确认 `wham-mot` 当前效果对下游联动已够用，并明确主线 A 以 2D 球场化为最终目标、暂缓深挖少数重叠姿态串人；两段 `approval.json` 更新为 `approved`（原 `wham-vnl` 记 `needs_changes`），沉淀跨线联动方案 → [对照记录](../notes/experiments/pose_motion/2026-12-02-wham-mot-frontend.md) / [联动方案](../notes/proposed/2026-12-02-mainline-a-2d-linkage.md)。

- [x] **2026-12-02 20:41 | MOT前端对照完成，重叠姿态仍待修复**：两片输出1986/1987、2806/2809个既有MOT观测；三个起落区间输出完整，但女排D2/D5、男排D8/D11仍有重复姿态疑点。交付旧/新/原片同步页面、疑点跳转与远程审批，浏览器及24项HTTP检查通过，待人工视觉验收 → [对照记录](../notes/experiments/pose_motion/2026-12-02-wham-mot-frontend.md)。
- [x] **2026-12-02 20:28 | 接续身份与遮挡优先路线**：用户要求在引用会话基础上推进；保持WHAM主体，改用MOT前端、候选球员集合与缺帧拆段。冻结两片输入、组合配置和源码，启动运行 → [对照记录](../notes/experiments/pose_motion/2026-12-02-wham-mot-frontend.md)。
- [x] **2026-12-02 19:14 | VNL 人体恢复与关联诊断交付归档**：407 帧完整运行，女/男各 22/29 条原生轨迹，三次起落区间关联覆盖 17/19、15/17、14/16 帧；身份变化、缺帧及场外人物全部保留。完成同步视频、起落跳转、远程审批及隔离浏览器验证，归档后 22 项 HTTP 检查通过，待人类质量验收 → [实验记录](../notes/experiments/pose_motion/2026-12-02-wham-vnl.md)。
- [x] **2026-12-02 18:55 | 启动 VNL 主镜头验证**：用户授权继续真实比赛；沿用女排 `16121_r001` 原片 75–240 帧、男排 `18949_r143` 72–312 帧，不按推理结果选片 → [实验记录](../notes/experiments/pose_motion/2026-12-02-wham-vnl.md)。
- [-] **2026-12-01 23:55 | 人类审阅反馈与实验归档**：用户评估官方示例效果“差强人意”；4 份 `approval.json` 标记 `needs_work`，实验目录归档（内部符号链接已同步重定向）并更新 HTTP 映射 → [实验记录](../notes/experiments/pose_motion/2026-12-01-wham-official.md)。
- [x] **2026-12-01 22:39 | 官方示例 local/global 全流程交付**：以 Eigen 3.4.0 重编译解决 DPVO CUDA 阻塞，修复中途入镜轨迹的相机角速度帧对齐，完成 `IMG_9732` 与 `drone_video` 原生帧率全长恢复、网格渲染与 SSH 审阅交付 → [运行记录](../notes/implemented/pose_motion/2026-12-01-wham-video-runtime.md) / [实验记录](../notes/experiments/pose_motion/2026-12-01-wham-official.md)。
