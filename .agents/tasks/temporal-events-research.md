---
status: active
updated: 2026-12-01
---

# 比赛时间结构与事件定位：候选项目调研

## 2026-12-01 最新归属决定

用户确认比赛录像收集属于第 0 阶段 `data_prep`。相关来源调查、下载和帧率核验脉络迁入[已结项的录像收集任务](_archived/match-video-collection.md)，本任务仅保留模型研究与运行准备；此前将录像工作混记于本任务的归属由本决定覆盖。

## 当前状态

- **目标**：研究 VNL-STES 与 volleyball_analytics 对事件定位、有效片段与回合切分的可复用能力。
- **当前阶段**：本次会话的资料、环境与最小运行准备已收尾；VNL-STES 随机网络 CPU/GPU 前向及反向检查通过，volleyball_analytics 作者状态分类权重 CPU/GPU 推理通过。STES 任务权重及论文 TeX 仍未获取；模型质量未验收。
- **运行中实验**：无；本次运行日志已归档。
- **待人类决策**：无。
- **下一步**：复用[第 0 阶段共享比赛素材](../notes/implemented/data_prep/2026-12-01-match-video-collection.md)，选择样本并建立人工参照，再研究状态分类窗口到回合区间的转换。STES 公开权重本轮追索已按用户要求收束，不自动继续搜寻或启动训练；需要新的权重或训练方案才能开展事件定位效果实验。

## 推进脉络

- [x] **2026-12-01：确定研究候选**：用户指定 VNL-STES 和 volleyball_analytics；已读取引用聊天并核对官方来源 → [调研提案与资料记录](../notes/proposed/temporal_events/2026-12-01-vnl-stes-volleyball-analytics.md)。
- [x] **2026-12-01：代码与 PDF 本地准备**：完成克隆、子模块版本核验与 PDF 文本提取；版本、路径及 TeX 检索限制记入上述资料记录。
- [x] **2026-12-01：最小运行准备**：两个环境、兼容补丁、CPU/GPU 检查及状态分类作者权重推理完成；技术日志与审阅页已归档，尚不代表效果合格 → [实施记录](../notes/implemented/temporal_events/2026-12-01-runtime-bootstrap.md)。
- [x] **2026-12-01：权重复核收束**：官方 ZIP 完整目录只有抽帧及标注，无权重、无视频；其他公开渠道亦未找到任务权重。按用户“没有就算了”结束本轮追索 → [实施记录](../notes/implemented/temporal_events/2026-12-01-runtime-bootstrap.md)。
- [x] **2026-12-01：会话收尾与归属整理**：录像采集记录已移交第 0 阶段，模型研究保留 active；后续复用素材与任务交接见顶部，不将运行通过当作质量通过。
- [ ] **TeX 原始源码获取**：已查官方页面、代码历史与 arXiv，尚未找到公开下载来源，需新的公开线索或作者提供 → [资料记录](../notes/proposed/temporal_events/2026-12-01-vnl-stes-volleyball-analytics.md)。
- [ ] **事件定位候选**：研究 VNL-STES 的事件定义、时空预测与评测实现 → 同上。
- [ ] **区间切分候选**：研究 volleyball_analytics 的状态分类如何转化为稳定回合区间 → 同上。
