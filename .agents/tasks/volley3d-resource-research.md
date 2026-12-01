---
status: active
updated: 2026-12-01
---

# Volley3D 跨模块资料与资源准备

## 当前状态

- **目标**：下载 Volley3D 论文 TeX，梳理并获取 game_state / ball_interaction 可复用的方法、代码、数据及权重。
- **当前阶段**：论文原始 TeX/PDF 与方法、数据谱系盘点已完成；16 个仓库已检出，含 TT3D，WHAM 子模块齐全；Perez 球标注、球员追踪扩展、OSNet 与 WASB 排球权重已获取。详见 [资源记录](../notes/implemented/2026-12-01-volley3d-resources.md)。
- **运行中实验**：无。后台下载：VolliQ 完整数据、Deep-EIoU 的 YOLOX 检测权重、WHAM BEDLAM 权重；这是资料准备，不是效果实验。
- **运行态入口**：`/share/XiaoYiFei/volley_data/shared_assets/volley3d/README.md`；数据状态在 `datasets/*.status.json`，权重状态在 `models/*.download.json`。下载中保留 `.part`；每五分钟数据监测进程记录进度。源码固定版本见 `external-data/volley3d/repositories.json`。
- **外部阻碍**：Volleyball 完整包触发 Drive 配额；Volley3D 与 PoseConvSpot 的算法代码、作者新增标注尚未发布；SportsJumpMotion 需邮件申请，SportsMOT 完整数据需按作者要求登录申请；SMPL/BEDLAM 注册资产未获取。
- **待人类决策**：无阻塞当前公开资源下载的事项；如果需要申请数据访问或联系作者，应由用户另行授权，当前没有对外发送消息。
- **下一步**：核对后台下载终态、大小与 ZIP 目录，失败项续传；更新资源记录与台账，全部公开下载完成/受阻项核定后再归档本任务。此任务未授权启动模型实验。

## 推进脉络

- [x] **2026-12-01：范围确定**：用户指定 Volley3D；已读取引用聊天、模块快照和论文正文/补充材料。
- [x] **2026-12-01：原始论文资料**：下载并解包 arXiv v1 TeX，保存官方 PDF 和检索文本 → [资源记录](../notes/implemented/2026-12-01-volley3d-resources.md)。
- [x] **2026-12-01：方法与数据谱系**：区分实际部件、比较方法、间接训练来源和作者未公开新增标注；记录三维物理消融不等于端到端广播精度 → 同上。
- [x] **2026-12-01：可复用资产**：上游仓库/子模块固定版本，公开球/球员标注及两个权重完成；共享台账登记 → 同上。
- [ ] **大文件下载收尾**：VolliQ、两个大权重仍需跟进；Volleyball 完整包被外部配额阻挡，现场原样保留 → 同上。
