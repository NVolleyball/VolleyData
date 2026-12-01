---
status: active
updated: 2026-12-01
---

# 比赛时间结构与事件定位：候选项目调研

## 2026-12-01 人类验收与路线收束决议（最新，优先于下文）

用户完成审阅并拍板：
- **`volleyball_analytics` 正式放弃**：确认在更一般的变动视角比赛转播录像上存在严重缺陷（OOD），不再投入（对应 `author-examples/review/approval.json` 已标记 `rejected`）。
- **`Volleylitics` 验收通过，继续推进**：作者示例基础试跑无问题（`volleylitics/review/approval.json` 已标记 `approved`），下一步可推进到一般转播录像上的验证与评测。
- **`VNL-STES` 维持搁置**：无公开任务权重与 TeX 源码，暂不推进。

## 2026-12-01 Volleylitics 试跑决定（当前新增工作）

用户指定 [GYdevy/Volleylitics](https://github.com/GYdevy/Volleylitics)，要求克隆并尝试跑通仓库自带例子。本轮完成公开权重、四段音频与作者 match27 三分钟回合管线，产出 7 个切片与 11 个不确定区间；不扩展为整场评测或重新训练。详见[试跑记录](../notes/experiments/temporal_events/2026-12-01-volleylitics-smoke.md)。此前 analytics 的停止投入决定继续有效。

## 2026-12-01 作者示例对照决定（优先于此前下一步）

用户要求利用作者 GitHub 示例继续排查：先检验作者原始视频和固定视角示例，再区分复现/公开权重问题与转播域差异；若固定视角可靠而目标转播失效，可停止投入现成模型。对照已完成，支持适用域不匹配；按用户既定标准停止将当前 analytics checkpoint 作为一般转播候选，不再以大参数为由优先修权重。证据与限制见[作者示例对照](../notes/experiments/temporal_events/2026-12-01-author-examples.md)。

## 2026-12-01 转播状态实验决定（优先于此前下一步）

用户要求优先推进 volleyball_analytics：高效跑通完整比赛，检验固定相机示例之外的转播适用性，并获取随时间变化的 game status。两场整场已运行并交付原始时间线，但发现当前公开权重异常、效果不合格，结果与证据见[转播实验](../notes/experiments/temporal_events/2026-12-01-broadcast-status.md)。STES 本轮不推进。

## 2026-12-01 最新归属决定

用户确认比赛录像收集属于第 0 阶段 `data_prep`。相关来源调查、下载和帧率核验脉络迁入[已结项的录像收集任务](_archived/match-video-collection.md)，本任务仅保留模型研究与运行准备；此前将录像工作混记于本任务的归属由本决定覆盖。

## 当前状态

- **目标**：研究候选项目对比赛事件定位、有效片段与回合切分的可复用能力；当前聚焦 `Volleylitics`。
- **当前阶段**：`Volleylitics` 作者三分钟示例已通过人类验收 → [试跑记录](../notes/experiments/temporal_events/2026-12-01-volleylitics-smoke.md)。`volleyball_analytics` 已正式放弃；`VNL-STES` 因无公开权重维持搁置。
- **运行中实验**：无；已完成现场均归档于 `/share/XiaoYiFei/volley_data/Archived/eval/`，详见各实验记录。
- **待人类决策**：无阻塞项。
- **下一步**：推进 `Volleylitics` 在一般比赛转播录像上的测试与评估（可复用 `data_prep` 已验收的两场 VNL 官方数据对齐结果作为参照/GT 基准）。

## 推进脉络

- [x] **2026-12-01：人类验收与路线收束**：确认放弃 `volleyball_analytics`；验收通过 `Volleylitics` 作者示例并决定继续推进。

- [x] **2026-12-01：Volleylitics 基础试跑**：浅克隆与隔离环境、作者 HF 三份权重、3 项自带测试、四段音频、作者 match27 三分钟回合检测和 7 个切片完成；旧 FFmpeg 切片失败现场保留，隔离新版环境恢复成功。11 个不确定区间与带通鞋声误判保留，待人类核阅 → [完整记录](../notes/experiments/temporal_events/2026-12-01-volleylitics-smoke.md)。

- [x] **2026-12-01：补齐作者示例对照**：原始 MP4、三段 README GIF、当前/历史预处理及六个既有转播失败窗全部完成；支持适用域不匹配，按用户标准停止投入当前现成模型。HTTP 审阅与远程保存已验证，待人类核阅 → [完整记录](../notes/experiments/temporal_events/2026-12-01-author-examples.md)。

- [x] **2026-12-01：完整转播状态实验**：流式批处理、PTS、断点恢复及离线审阅完成；两场整场约 12×/15× 实时。当前权重分类头异常，原路径/FP32 均复现误判，待人类审阅 → [实验记录](../notes/experiments/temporal_events/2026-12-01-broadcast-status.md)。
- [x] **2026-12-01：确定研究候选**：用户指定 VNL-STES 和 volleyball_analytics；已读取引用聊天并核对官方来源 → [调研提案与资料记录](../notes/proposed/temporal_events/2026-12-01-vnl-stes-volleyball-analytics.md)。
- [x] **2026-12-01：代码与 PDF 本地准备**：完成克隆、子模块版本核验与 PDF 文本提取；版本、路径及 TeX 检索限制记入上述资料记录。
- [x] **2026-12-01：最小运行准备**：两个环境、兼容补丁、CPU/GPU 检查及状态分类作者权重推理完成；技术日志与审阅页已归档，尚不代表效果合格 → [实施记录](../notes/implemented/temporal_events/2026-12-01-runtime-bootstrap.md)。
- [x] **2026-12-01：权重复核收束**：官方 ZIP 完整目录只有抽帧及标注，无权重、无视频；其他公开渠道亦未找到任务权重。按用户“没有就算了”结束本轮追索 → [实施记录](../notes/implemented/temporal_events/2026-12-01-runtime-bootstrap.md)。
- [x] **2026-12-01：会话收尾与归属整理**：录像采集记录已移交第 0 阶段，模型研究保留 active；后续复用素材与任务交接见顶部，不将运行通过当作质量通过。
- [ ] **TeX 原始源码获取**：已查官方页面、代码历史与 arXiv，尚未找到公开下载来源，需新的公开线索或作者提供 → [资料记录](../notes/proposed/temporal_events/2026-12-01-vnl-stes-volleyball-analytics.md)。
- [ ] **事件定位候选**：研究 VNL-STES 的事件定义、时空预测与评测实现 → 同上。
- [ ] **区间切分候选**：研究 volleyball_analytics 的状态分类如何转化为稳定回合区间 → 同上。
