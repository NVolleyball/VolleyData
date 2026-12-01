---
status: active
updated: 2026-12-01
---

# 比赛时间结构与事件定位：候选项目调研

## 当前状态

- **目标**：研究 VNL-STES 与 volleyball_analytics 对事件定位、有效片段与回合切分的可复用能力。
- **当前阶段**：环境与最小运行入口已准备；VNL-STES 随机网络 CPU/GPU 前向及反向检查通过，volleyball_analytics 作者状态分类权重 CPU/GPU 推理通过。STES 任务权重及论文 TeX 仍未获取；模型质量未验收。
- **运行中实验**：无。
- **待人类决策**：无。
- **下一步**：为状态分类准备干净比赛样本和人工参照，研究窗口到回合区间的转换；继续核实 STES checkpoint 或训练所需数据及评测口径。运行命令与边界见下方实施记录。

## 推进脉络

- [x] **2026-12-01：确定研究候选**：用户指定 VNL-STES 和 volleyball_analytics；已读取引用聊天并核对官方来源 → [调研提案与资料记录](../notes/proposed/temporal_events/2026-12-01-vnl-stes-volleyball-analytics.md)。
- [x] **2026-12-01：代码与 PDF 本地准备**：完成克隆、子模块版本核验与 PDF 文本提取；版本、路径及 TeX 检索限制记入上述资料记录。
- [x] **2026-12-01：最小运行准备**：两个环境、兼容补丁、CPU/GPU 检查及状态分类作者权重推理完成；技术日志与审阅页已归档，尚不代表效果合格 → [实施记录](../notes/implemented/temporal_events/2026-12-01-runtime-bootstrap.md)。
- [ ] **TeX 原始源码获取**：已查官方页面、代码历史与 arXiv，尚未找到公开下载来源 → 同上。
- [ ] **事件定位候选**：研究 VNL-STES 的事件定义、时空预测与评测实现 → 同上。
- [ ] **区间切分候选**：研究 volleyball_analytics 的状态分类如何转化为稳定回合区间 → 同上。
