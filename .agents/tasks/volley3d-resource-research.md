---
status: needs_human
updated: 2026-12-01
---

# Volley3D 跨模块资料与资源准备

## 2026-12-01 三维球路 Oracle 验证决定（最新，优先于下文）

用户选择推进讨论中的第二项：独立实现三维球路物理求解，检验端点、触球时间误差及漏掉触球的影响。实验为受控合成三维轨迹，不将单目人工点当三维真值；冻结配置与运行产物位于 `experiments/20261201_ball_interaction_physics_oracle/`。此次先验证下游物理边界，不据此宣称 WASB 或真实 VNL 三维恢复已经合格。

## 2026-12-01 VNL 双模型片段实验（最新，优先于下文）

用户要求从本地 VNL 录像选 5–10 段测试 Deep-EIoU 与 WASB。8 段（男女各 4 段）、4,170 帧两模型完整推理已交付，复用通过验收的官方时间对齐选窗。原标称帧率归一化裁片、完整输出和三路同步审阅通过服务端验证；有明确 WASB 漏检，人工质量审批保持 pending → [VNL 实验记录](../notes/experiments/2026-12-01-vnl-dual-baseline.md)。

## 2026-12-01 最新决定

本轮继续恢复下载，并配置仓库环境、执行短片推理/基础运行验证；新授权优先于前次纯资料准备范围。

## 2026-12-01 SMPL 渠道补充

用户要求继续寻找 SMPL 下载渠道。已找到 HMR2 作者公开托管和 WHAM 官方辅助包；发现 male/female 文件与 neutral 内容标识相同，未当作真实不同性别模型。补充与验证见 [SMPL 资产记录](../notes/implemented/pose_motion/2026-12-01-smpl-assets.md)。

## 2026-12-01 male/female 继续补全

用户指出此前只补齐 neutral 不等于三种模型齐全，要求继续获取 male/female。本轮已找到 STAF Colab 的不同内容模型，已完整下载、无损转换并通过 SMPL / WHAM 身体封装检查，三种模型已齐；证据详见 [SMPL 资产记录](../notes/implemented/pose_motion/2026-12-01-smpl-assets.md) 顶部最新补充。

## 当前状态

- **三维物理实验交付**：[Oracle 与误差敏感性](http://127.0.0.1:18765/r/ball-physics-oracle/review/index.html) 已完成 11 场景、两帧率、1,484 组条件；理想边界求解通过，但单帧时间误差和漏触球可导致明显偏离。5 项单元测试、22 场景/帧率浏览器检查与正式 HTTP 验证通过；人工审批 pending → [实验记录](../notes/experiments/ball_interaction/2026-12-01-physics-oracle.md)。

- **最新交付**：[VNL 八回合双模型对照](http://127.0.0.1:18765/r/vnl-dual-baseline/review/index.html)，原片/追踪/球检测同步、逐帧跳转、逐片远程保存齐备；8 段完整性与隔离浏览器验证通过，待人类质量验收 → [实验记录](../notes/experiments/2026-12-01-vnl-dual-baseline.md)。
- **目标**：下载 Volley3D 论文 TeX，梳理并获取 game_state / ball_interaction 可复用的方法、代码、数据及权重。
- **当前阶段**：资料盘点完成，4 个权重全部下载；SMPL neutral/male/female 与 WHAM 身体辅助数据已补齐、参数检查与三种前向通过；环境及短片推理已交付。Deep-EIoU 120 帧 / 1,427 条追踪，WASB 120 帧 / 3 帧有球候选，质量未验收；四个结构检查通过 → [运行记录](../notes/implemented/2026-12-01-volley3d-runtime.md)。
- **后台运行**：VolliQ（12 线程）和 Volleyball（8 线程）完整包下载；后者 Drive 配额本轮已恢复。两个包完成后自动更新共享状态 JSON 与下载报告；当前不标为完成。
- **运行态入口**：`/share/XiaoYiFei/volley_data/shared_assets/volley3d/README.md`；进度以 `datasets/*.status.json` 和 `*.ranges.json` 为准，不能看稀疏 `.part` 文件逻辑大小。代码入口与详细限制见运行记录。
- **外部阻碍**：Volley3D / PoseConvSpot 核心代码、新增标注未公开；SportsJumpMotion、SportsMOT 申请资产未获取；SMPL 三种模型均已补齐，不再列为文件缺失阻碍；受限论文重试响应保留。
- **待人类验收**：已接入 SSH 多媒体服务的 [Deep-EIoU](http://127.0.0.1:18765/r/deep-eiou-smoke/review/index.html) / [WASB](http://127.0.0.1:18765/r/wasb-smoke/review/index.html)；视频播放、逐帧对照和远程保存已在隔离副本验证，对应 `approval.json` 均为 pending。隧道用法见 [审阅入口](../../review_tools/README.md)。`needs_human` 指客户端体验及质量审阅，不阻塞后台下载。
- **下一步**：审阅三维物理实验；后续优先逐帧核对 VNL 触球边界及 WASB 在关键事件附近的可见球覆盖，再结合可靠三维端点验证真实球路（此项尚未启动）。人工审阅 VNL 八片，判断球员 ID 连续性与球漏检是否值得改进，再决定带真值验证；并读取大包自动终态报告完成下载收尾与数据结构核对，未完成项不归档。资源谱系见 [资源记录](../notes/implemented/2026-12-01-volley3d-resources.md)。

## 推进脉络

- [x] **2026-12-01：三维球路物理 Oracle 验证**：实现重力/二次阻力边界求解、独立高精度参考、端点与时间扰动及漏触球对照；全部条件保留、HTTP 交互和隔离远程保存验证完成。数值收敛不等于真实球路精度，审批 pending → [实验记录](../notes/experiments/ball_interaction/2026-12-01-physics-oracle.md)。

- [x] **2026-12-01：VNL 八回合双模型测试**：男女各 4 段完整推理、三路 SSH 审阅和远程保存验证完成；保留首次输入竞态失败与续跑现场，指出具体有效球漏检，质量 pending → [实验记录](../notes/experiments/2026-12-01-vnl-dual-baseline.md)。
- [x] **2026-12-01：已有冒烟结果接入 SSH 多媒体框架**：两页注册到现有服务，修复 WASB 原片链接，接入远程审批并完成浏览器验证；质量仍待人工决定 → [运行记录顶部更新](../notes/implemented/2026-12-01-volley3d-runtime.md)。

- [x] **2026-12-01：范围确定**：用户指定 Volley3D；已读取引用聊天、模块快照和论文正文/补充材料。
- [x] **2026-12-01：原始论文资料**：下载并解包 arXiv v1 TeX，保存官方 PDF 和检索文本 → [资源记录](../notes/implemented/2026-12-01-volley3d-resources.md)。
- [x] **2026-12-01：方法与数据谱系**：区分实际部件、比较方法、间接训练来源和作者未公开新增标注；记录三维物理消融不等于端到端广播精度 → 同上。
- [x] **2026-12-01：可复用资产**：上游仓库/子模块固定版本，公开球/球员标注及两个权重完成；共享台账登记 → 同上。
- [x] **2026-12-01：权重与恢复下载**：WHAM / YOLOX 均完成；Volleyball 配额恢复，两个大数据包并发续传；断点测试通过。
- [x] **2026-12-01：环境与运行交付**：固定覆盖环境、源码兼容补丁、两条真实推理与四个结构检查、离线审阅页面 → [运行记录](../notes/implemented/2026-12-01-volley3d-runtime.md)。
- [ ] **大包与质量收尾**：等待后台下载终态；短片人工质量审阅 pending。

- [x] **2026-12-01：SMPL 补充**：官网与作者托管渠道核验完成，WHAM 辅助包与两个 neutral 已齐；原版/NumPy 版关键参数一致，SMPL / WHAM 身体模型检查通过 → [SMPL 资产记录](../notes/implemented/pose_motion/2026-12-01-smpl-assets.md)。

- [x] **2026-12-01：male/female 补全**：从 STAF Colab 托管获取不同内容的两种模型，保留原版、无损转换、三种模板互异与 SMPL / WHAM 身体封装验证均通过，统一入口 `body_models/smpl/` → [SMPL 资产记录](../notes/implemented/pose_motion/2026-12-01-smpl-assets.md)。
