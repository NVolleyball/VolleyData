---
status: needs_human
updated: 2026-12-01
---

# WHAM 完整视频推理与官方示例审阅

## 当前状态

- **目标**：配通 WHAM + SMPL 视频前端、时序恢复与效果展示；优先官方示例，无可用官方例子时抽取本地 VNL 5–10 段。
- **当前阶段**：两个 README 指定官方视频的 local / global 全流程均已完成，含真实 DPVO 相机运动与完整网格渲染；4 份结果完整性和审阅页浏览器检查通过 → [正式实验记录](../notes/experiments/pose_motion/2026-12-01-wham-official.md)。
- **运行目录**：`experiments/20261201_pose_motion_wham_official/`。
- **待人类验收**：[统一审阅入口](http://127.0.0.1:18765/r/wham-official/review/index.html)，检查贴合、脚部接触、抖动与短轨迹；4 份 `approval.json` 均保持 `pending`。服务端与隔离浏览器验证完成，用户本机访问尚待确认。
- **下一步**：接收并保存人工质量结论后归档实验；是否扩展到 VNL 排球片段根据本次审阅另行确定。
- **边界**：工程运行成功不等于人体精度通过；相机坐标和含 SLAM 的世界坐标结果分开记录。
- **关联任务**：[资源准备](volley3d-resource-research.md)。本任务独立更新，避免覆盖正在开展的 VNL 双模型任务。

## 推进脉络

- 2026-12-01：用户要求实际跑通并展示效果，官方仓库明确提供示例视频；开始环境、前端权重与官方示例准备。
- 2026-12-01：准备独立环境与运行副本；从官方包冻结两个 README 示例；主权重/渲染实际检查通过，保留下载和 DPVO 排查现场 → [运行记录](../notes/implemented/pose_motion/2026-12-01-wham-video-runtime.md)。
- 2026-12-01：Eigen 3.4.0 重编译解决 DPVO CUDA 阻塞；修复上游中途入镜轨迹的相机角速度帧对齐，完成两段原生帧率全视频与四份输出；真实 HTTP 媒体、逐帧对照、隔离审批保存/刷新全部通过。工程交付完成，质量待人工审阅 → [实验记录](../notes/experiments/pose_motion/2026-12-01-wham-official.md)。
