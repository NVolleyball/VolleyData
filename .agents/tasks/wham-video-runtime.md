---
status: needs_human
updated: 2026-12-02 19:14
---

# WHAM 完整视频推理与 VNL 人体恢复验证

## 当前状态

- **目标**：验证 WHAM 在真实 VNL 画面的人体恢复，并为场地融合及三维触球点提供可追溯的姿态输入。
- **当前阶段**：VNL 男女排两段连续主镜头共 407 帧 local 推理、完整网格渲染、逐帧 MOT 关联与 SSH 审阅已完成。女排目标动作跨两个 WHAM ID，男排存在重叠时的身份关联变化；工程完成，不宣称人体质量通过。
- **运行中实验**：无；结果归档至 `${VOLLEY_DATA_ROOT}/Archived/eval/20261202_pose_motion_wham_vnl/`。落地消融及球路诊断由其他会话推进，本任务提供相机坐标手腕/脚踝和逐帧关联。
- **待人类决策**：在 [VNL 审阅入口](http://127.0.0.1:18765/r/wham-vnl/review/index.html) 检查网口遮挡、起落、手腕贴合及身份连续性；两片 `approval.json` 均为 `pending`。
- **下一步**：先复核诊断区间的 ID 变化与缺帧，再比较以既有 Deep-EIoU 轨迹驱动姿态前端的方案；人体尚未安放到球场，不能把当前相机坐标手腕直接作为球路端点。

## 推进脉络

> 严格按 `YYYY-MM-DD HH:MM` 时间倒序排列。

- [x] **2026-12-02 19:14 | VNL 人体恢复与关联诊断交付归档**：407 帧完整运行，女/男各 22/29 条原生轨迹，三次起落区间关联覆盖 17/19、15/17、14/16 帧；身份变化、缺帧及场外人物全部保留。完成同步视频、起落跳转、远程审批及隔离浏览器验证，归档后 22 项 HTTP 检查通过，待人类质量验收 → [实验记录](../notes/experiments/pose_motion/2026-12-02-wham-vnl.md)。
- [x] **2026-12-02 18:55 | 启动 VNL 主镜头验证**：用户授权继续真实比赛；沿用女排 `16121_r001` 原片 75–240 帧、男排 `18949_r143` 72–312 帧，不按推理结果选片 → [实验记录](../notes/experiments/pose_motion/2026-12-02-wham-vnl.md)。
- [-] **2026-12-01 23:55 | 人类审阅反馈与实验归档**：用户评估官方示例效果“差强人意”；4 份 `approval.json` 标记 `needs_work`，实验目录归档（内部符号链接已同步重定向）并更新 HTTP 映射 → [实验记录](../notes/experiments/pose_motion/2026-12-01-wham-official.md)。
- [x] **2026-12-01 22:39 | 官方示例 local/global 全流程交付**：以 Eigen 3.4.0 重编译解决 DPVO CUDA 阻塞，修复中途入镜轨迹的相机角速度帧对齐，完成 `IMG_9732` 与 `drone_video` 原生帧率全长恢复、网格渲染与 SSH 审阅交付 → [运行记录](../notes/implemented/pose_motion/2026-12-01-wham-video-runtime.md) / [实验记录](../notes/experiments/pose_motion/2026-12-01-wham-official.md)。
