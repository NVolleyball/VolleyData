---
status: active
updated: 2026-12-01 23:55
---

# 比赛时间结构与事件定位：候选项目调研

## 当前状态

- **目标**：调研并验证可用于排球比赛有效片段、回合区间切分与关键事件定位的开源方案。
- **当前阶段**：首轮三路候选全部完成阶段性结论——`volleyball_analytics` 已正式放弃，`VNL-STES` 维持搁置，`Volleylitics` 两场 VNL 整场验证已获人类审阅反馈：**整体不稳定，不足以单独作为决策依据**（哨声检测未来或可作对齐/标定工作流的辅助信号）。
- **运行中实验**：无；全部实验已归档至 `/share/XiaoYiFei/volley_data/Archived/eval/`（VNL 对照入口 `http://127.0.0.1:18765/r/volleylitics-vnl/review/index.html`，`approval.json` 已记 `rejected`）。
- **待人类决策**：无（首轮候选均已收尾记录，待用户后续自行发起新一轮调研或讨论）。
- **下一步**：保留 `Volleylitics` 哨声检测能力作为跨模块弱辅助备选；待用户决定下一批时间结构/事件定位候选方向。

## 推进脉络

> 严格按 `YYYY-MM-DD HH:MM` 时间倒序排列。

- [-] **2026-12-01 23:55 | Volleylitics VNL 整场人类审阅收尾**：用户确认其在真实比赛录像（混杂声音、含回放等复杂环节）中整体不稳定，不足以单独作为决策依据，但检测到的哨声以后或可作为对齐/标定工作流的辅助信号；归档内 `approval.json` 标记 `rejected` → [VNL 实验记录](../notes/experiments/temporal_events/2026-12-01-volleylitics-vnl.md)。
- [x] **2026-12-01 21:23 | Volleylitics 两场 VNL 整场推理与官方对照**：两场共 4h11m 原片双卡并行 7.8 分钟完成（269 接受 / 455 不确定区间），并排叠加 323 个官方小分与 21 个视觉发球锚点；暴露片头/赛后误检与百秒长区间合并 → [VNL 实验记录](../notes/experiments/temporal_events/2026-12-01-volleylitics-vnl.md)。
- [x] **2026-12-01 21:00 | 首轮路线收束拍板**：用户确认正式放弃 `volleyball_analytics`（`author-examples` 标记 `rejected`），认可 `Volleylitics` 作者示例（`volleylitics` 标记 `approved`）并推进 VNL 整场验证，`VNL-STES` 维持搁置。
- [x] **2026-12-01 20:20 | Volleylitics 作者示例试跑**：克隆并跑通作者 HF 三份权重、四段音频及 match27 三分钟管线（7 切片 / 11 不确定区间），保留旧 FFmpeg 失败与鞋声误判现场 → [试跑记录](../notes/experiments/temporal_events/2026-12-01-volleylitics-smoke.md)。
- [-] **2026-12-01 17:45 | volleyball_analytics 作者示例对照**：对比作者固定视角 MP4/GIF 与 VNL 转播失败窗，证实为适用域不匹配（OOD），停止投入现成 checkpoint → [作者示例对照](../notes/experiments/temporal_events/2026-12-01-author-examples.md)。
- [x] **2026-12-01 16:02 | volleyball_analytics 两场整场转播状态测试**：流式批处理 12×/15× 实时跑完两场，发现公开权重分类头在一般转播视角下异常误判 → [转播实验](../notes/experiments/temporal_events/2026-12-01-broadcast-status.md)。
- [x] **2026-12-01 13:28 | 明确阶段归属边界**：将比赛录像来源调查与五场下载支线拆出至第 0 阶段 `data_prep` → [已结项录像收集任务](_archived/match-video-collection.md)。
- [x] **2026-12-01 11:57 | 确定候选与运行准备**：完成 `VNL-STES` 与 `volleyball_analytics` 资料、代码及最小运行环境准备；核实 `VNL-STES` 无公开任务权重与 TeX 源码后停止追索 → [调研资料](../notes/proposed/temporal_events/2026-12-01-vnl-stes-volleyball-analytics.md) / [运行准备](../notes/implemented/temporal_events/2026-12-01-runtime-bootstrap.md)。
