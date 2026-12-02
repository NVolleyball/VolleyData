---
status: active
updated: 2026-12-02 21:22
---

# VNL 人工球场标定、地面轨迹与跳跃修正

## 当前状态

- **目标**：服务主线 A 的 2D 球场平面球员定位，复用 VNL 球员追踪与 MOT 驱动人体输出，验证动态球场标定、腾空隔离跳跃修正及自动脚点/起落的可用性。
- **当前阶段**：第二轮 D 组整体视觉效果已获用户基本认可（依赖助手场地锚点、起落复核及 17 帧人工脚点）；上游 `20261202_pose_motion_wham_mot` 已完成并获下游联动认可，已具备开展自动脚点替代验证的条件。
- **运行中实验**：无；第二轮记录与产物归档 `${VOLLEY_DATA_ROOT}/Archived/eval/20261202_game_state_landing_ablation/`，协议 `vnl_landing_ablation_v2`；首轮 `needs_changes` 现场原样保留。
- **待人类决策**：无；[落地四组对照](http://127.0.0.1:18765/r/vnl-landing-ablation/review/index.html)远程 `approval.json` 已记录 D 组整体视觉认可边界。
- **下一步**：执行**联动验证 1**——复用 `${VOLLEY_DATA_ROOT}/Archived/eval/20261202_pose_motion_wham_mot/` 的自动脚部/网格最低点与 WHAM 脚地接触线索，先固定起落帧替代 D 组人工脚点，再试自动起落检测，检验能否保持 D 组 2D 轨迹效果 → [主线 A 2D 联动方案](../notes/proposed/2026-12-02-mainline-a-2d-linkage.md)。

## 推进脉络

> 严格按 `YYYY-MM-DD HH:MM` 时间倒序排列。

- [x] **2026-12-02 21:22 | 收束主线 A 2D 目标并明确自动脚点联动方案**：用户确认以 2D 球场化为最终交付，上游 `wham-mot` 获下游联动认可；下一步优先复用 `wham-mot` 自动脚点/接触线索替代 D 组人工输入，再推进自动起落 → [联动方案](../notes/proposed/2026-12-02-mainline-a-2d-linkage.md)。

- [x] **2026-12-02 19:29 | D组整体视觉获认可**：用户反馈“我看起来认为基本上没问题了（D组）”，认可范围限定为 D 组整体外观，未确认自动化能力、三维精度或逐帧标注；远程审批已保存 → [实验记录](../notes/experiments/game_state/2026-12-02-vnl-landing-ablation.md)。
- [x] **2026-12-02 18:51 | 落地受控对照交付，待人类验收**：用户授权推进后，固定视频/标定/滤波，比较旧版、腾空隔离、边界复核、人工脚点四组；同窗最大速度突变量由 6.889/3.560/4.189 降至边界复核组的 0.356/0.245/0.677 m/s，但不等同精度提升。保留人工标注修正现场与不确定范围，完成数值及真实浏览器检查 → [实验记录](../notes/experiments/game_state/2026-12-02-vnl-landing-ablation.md)。
- [-] **2026-12-01 23:55 | 人类审阅反馈不理想并归档**：用户指出副攻手落地时刻轨迹存在尖锐、大幅度变化，目前效果不理想需进一步讨论；`approval.json` 标记 `needs_changes`，运行目录归档（内部输入软链已同步指向归档版 `vnl_dual_baseline`）并更新 HTTP 映射 → [实验记录](../notes/experiments/game_state/2026-12-01-vnl-court-jump.md)。
- [x] **2026-12-01 22:58 | 首轮动态标定与跳跃修正诊断（v3）**：复用 VNL 八回合男女排各 1 段，以地面 KLT 光流 + 人工锚点混合将留出点平均像素差压至 5–6 px（960×540）；三次跳跃修正相对普通平滑最大改变量 0.90–1.04 m，同时暴露起落 ±2 帧对峰高和平面位置的高敏感性 → [实验记录](../notes/experiments/game_state/2026-12-01-vnl-court-jump.md)。
