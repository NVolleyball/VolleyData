---
status: active
updated: 2026-12-03 17:40
---

# Volley3D 跨模块资料与资源准备

## 当前状态

- **目标**：围绕 Volley3D 论文路线，完成 `game_state`、`ball_interaction`、`pose_motion` 可复用资产准备，并在主线 A **2D 球场化**口径下验证球员与球的平面还原链路。
- **当前阶段**：人球联动 **v4**（`vnl_rally_human_linkage_v4`）已获人类验收达标（`approved_with_known_limits`）并冷归档至 `${VOLLEY_DATA_ROOT}/Archived/eval/20261203_ball_interaction_rally_linkage_v4/`（[v4 审阅页](http://127.0.0.1:18765/r/vnl-rally-linkage-v4/review/index.html)），阶段 1 收口完成 → [v4 实验记录及顶部验收归因](../notes/experiments/ball_interaction/2026-12-03-rally-linkage-v4.md) / [三阶段路线](../notes/implemented/ball_interaction/2026-12-03-rally-linkage-v4-plan.md)。人类确认两项已知边界（`18949_r143` `f172–f174` 侧视角前后错配瞬移段、`18949_r035` 末球 29 cm 贴边单目上限交由比分等外部信号）及其轻量改进思路已完整落盘，并决定**暂缓 `ball_interaction` 进一步推进，优先等待 `game_state` 球员定位问题解决后再衔接阶段 2**。
- **运行中实验**：无（本地 `experiments/20261203_ball_interaction_rally_linkage_v4/` 已冷归档清理，历史 v2/v3/v4 归档与 HTTP 入口均保持可用）；另 `Volleyball` 外部大包续传终态上次停在 78.184%，待按需复查。
- **待人类决策**：无（v4 验收、问题留档与暂缓节奏均已拍板）。
- **下一步**：暂缓 `ball_interaction` 改码，等待 [VNL 场地与跳跃诊断](vnl-court-jump-validation.md) 侧的球员定位与遮挡身份方案收口后，再统一推进阶段 2（接入全员起跳/定位底座、对超速瞬移段打破可信人体豁免防错配、并扩测 8–12 回合）；上游人体基线见 [WHAM 视频恢复](wham-video-runtime.md)。

## 推进脉络

> 严格按 `YYYY-MM-DD HH:MM` 时间倒序排列。

- [x] **2026-12-03 17:40 | 人球联动 v4 获人类验收达标并完成冷归档，暂缓球路侧等待球员定位底座**：用户审阅确认 v4 达到阶段目标（`approved_with_known_limits`），记录两项剩余现象的归因与后续轻量思路（`18949_r143` `f172–174` 侧视角错配瞬移可通过打破超速段可信豁免解决；`18949_r035` 末球 29 cm 压线误差属单目上限，界内外改由比分变化等外部信号推断）；已将 v4 冷归档至 `${VOLLEY_DATA_ROOT}/Archived/eval/`、修复 27 条内部软链并复验 49 项归档后 HTTP 校验，清理本地实验目录，暂缓 `ball_interaction` 推进待 `game_state` 球员定位收口后再启阶段 2 → [v4 实验记录顶部补充](../notes/experiments/ball_interaction/2026-12-03-rally-linkage-v4.md)。

- [x] **2026-12-03 16:52 | 人球联动 v4 两轮迭代、独立视觉复验与工程验证闭环，交付人类核查**：在完整保留 v3 带噪事件输入的前提下完成 `vnl_rally_human_linkage_v4` 实现与四回合重跑；首轮独立视觉子代理揪出发球误插网点折角、`r001` 误跳帧与低姿强回拉脱球 4 项回归，经二轮定向修复（温和连续穿网软罚 + 发球网点资格收紧 + 低姿以 2D 射线为主约束 + 紧腕微调限幅）后全部闭环并获独立视觉子代理放行。58/58 单测、898/898 门控、63/63 HTTP 及隔离 Chrome 验证全部通过，已注册 `vnl-rally-linkage-v4` 待人类终审（`approval.json` 保持 `pending`）→ [v4 实验记录](../notes/experiments/ball_interaction/2026-12-03-rally-linkage-v4.md)。

- [x] **2026-12-03 15:52 | 拟定人球联动三阶段路线并启动 v4（方法 2 + 方法 4 + 自动低姿）**：基于 v3 人类审阅定位的四类瓶颈及球类 CV 方法调研，拟定三阶段路线与 v4 实施规格（地面交点定落点、球网平面硬约束、轻量全局候选优选去假擦拦/抓真擦拦/时刻微调、自动低姿接地与手部偏移降权）；故意保留 v3 带噪事件输入检验通用算法，交由 Codex（`gpt-6.2-astra` / `high`）隔离推进并配合独立视觉子代理初筛 → [v4 实施方案](../notes/implemented/ball_interaction/2026-12-03-rally-linkage-v4-plan.md)。

- [-] **2026-12-03 13:11 | 联动 2 v3 人类视觉审阅收尾，确认女排 2D 平面基本可用并定位男排四类剩余瓶颈**：用户审阅确认女排新增 `16121_r049` 2D 平面观感基本无太大问题（`approved`），男排新增 `18949_r035` 与整体记 `needs_changes`；核对 `results.json` 确认男排两次扣球失真主因是标注多插了无人体假擦拦弱节点（`f160` 外飘 1.08 m、`f292` 内缩）与 `f304` 落地反投敏感、`f91` 跪地未切最低支撑且 WHAM 局部偏移左偏 0.84 m、原片中途轨迹垂直脱节显著但 2D 相对容错、`f160` 附近非触球 CAN 拦网人起跳漂移属 `game_state` 侧。意见已写入归档 `approval.json`，下一步待用户后续单独讨论 → [v3 连续回合记录顶部补充](../notes/experiments/ball_interaction/2026-12-03-rally-linkage-v3.md)。

- [x] **2026-12-03 12:31 | 联动 2 v3 紧约束、统一接地与残差拆解交付归档，待人类终审**：由 Codex（`gpt-6-astra` / `high`，`2268432`）完成 `vnl_rally_human_linkage_v3`（`tight_human` ≤0.25 m / `fixed_human` 0 m 对照、WHAM 最低足点与跪地支撑接地、6 条起落修订、异常手腕拒止、极短网口段降级、585/585 硬红线门控与双白圈展示修复）；34 项单元测试、隔离浏览器测试、归档后 51 项 HTTP 校验与独立视觉子代理 6 图复核通过。人球分离与边线外飘实质缓解，但四例像素 RMSE 均高于 v2，清晰暴露女排 `f147` 背景误点之外的时刻偏差、疑似擦拦（`209–251`）与男排 `f252` 偏低，正式审批 `pending` → [v3 连续回合记录](../notes/experiments/ball_interaction/2026-12-03-rally-linkage-v3.md)。

- [-] **2026-12-03 00:35 | 四回合男排新增回合审阅未通过，定位人球分离与粗糙接地根因**：用户指出 `18949_r035` 中 f72、f153/159、f214、f252、f290 偏离实际触球/边线位置且明显人球分离；核对确认优化器 ±1 m 偏移自由度主动拉离人体、新回合退回 bbox 底且 f282 起跳帧已腾空、f159 双白圈系页面 ±2 帧事件未标帧号。`approval.json` 记 `needs_changes`，保留原结果待新协议重修 → [连续回合记录顶部纠偏](../notes/experiments/ball_interaction/2026-12-02-rally-linkage.md)。

- [x] **2026-12-02 23:57 | 四回合连续联动交付，待视觉验收**：接续中断工作，完成复核、归档与人体共享资产登记。四例全部保留，16 项数值测试与隔离浏览器播放/保存检查通过；披露女排大残差、男排约 76.85 m/s 异常网口段，正式审批仍 `pending` → [连续回合记录](../notes/experiments/ball_interaction/2026-12-02-rally-linkage.md)。

- [x] **2026-12-02 22:18 | 获初步视觉认可，启动连续回合扩展**：用户反馈“看起来效果不错”，要求更多样本与整个来回球；前轮两段审批记为 `approved`，范围为初步整体视觉。新批次固定原两例及女排第49、男排第35回合，复用检测缓存并补充新片人体推理 → [前轮记录](../notes/experiments/ball_interaction/2026-12-02-human-linkage.md)。

- [x] **2026-12-02 22:04 | 人手约束联动两段示例交付，待审阅**：复用既有缓存接通球场位置、相机坐标人体与球路；补充女排二传人工起落，保留直接人体/射线融合/中段约束与旧版对照。13 项数值测试、隔离浏览器交互及归档后 120 项 HTTP 检查通过；正式审批 `pending`，不将运行通过视为质量通过 → [实验记录](../notes/experiments/ball_interaction/2026-12-02-human-linkage.md)。

- [x] **2026-12-02 21:22 | 球路失败批次归档、口径收束与联动方案落盘**：将 `20261202_ball_interaction_vnl_physics`（`needs_changes`）原样归档并同步内部软链与 HTTP 注册表，清空本地 `experiments/`；同步 `Volleyball` 续传至 78.184%；用户确认主线 A 2D 球场化口径，下轮接入球员球场 `(x, y)` 与 `wham-mot` 手部高度约束重测 → [球路诊断记录](../notes/experiments/ball_interaction/2026-12-02-vnl-physics-diagnostic.md) / [联动方案](../notes/proposed/2026-12-02-mainline-a-2d-linkage.md)。

- [-] **2026-12-02 19:26 | VNL 球路人类质量未通过**：用户反馈“看起来非常不准确”，正式审批记为 `needs_changes`；核对原版依赖，确认本批缺少可靠三维手部触球端点，不能用其效果评判原版 Volley3D。保留失败结果并继续讨论，未启动新实验 → [本批实验记录](../notes/experiments/ball_interaction/2026-12-02-vnl-physics-diagnostic.md)。

- [x] **2026-12-02 19:08 | VNL 两段真实球路人工辅助诊断交付**：复用两段标定视频，逐帧核对一传/起球与二传边界，完成 24 个物理假设和 HTTP 审阅；女/男留出投影 RMSE 2.69/8.39 px，但高度触界、男排起点偏出场地，尚不支持准确三维重建。9 项测试、126 项正式 HTTP 检查和隔离浏览器交互检查通过，正式审批 pending → [VNL 球路诊断记录](../notes/experiments/ball_interaction/2026-12-02-vnl-physics-diagnostic.md)。

- [x] **2026-12-02 18:35 | 大包终态核查与 Volleyball 续传**：确认 VolliQ 已完成总字节数、有效区间和 ZIP 中央目录检查；Volleyball 于 10:34 因 SSL EOF 中断在 61.457%，排除重复下载进程后复用原 `.part` / `.ranges.json` 恢复 8 线程下载，实测有效字节继续增长。状态与日志位于共享资产 `volley3d/datasets/`，本次日志 `volleyball-resume-20261202-183443.log`；续传机制见[运行记录](../notes/implemented/2026-12-01-volley3d-runtime.md)。

- [x] **2026-12-01 23:55 | 批量人类审阅收尾与实验归档**：用户认可 120 帧冒烟、VNL 八回合双模型及 3D 球路 Oracle（同意后者在 VNL 片段继续推进），确认基于名单的实名球员身份关联由用户后续自行调研启动；冒烟、VNL 双模型、球路 Oracle 与 SMPL 资产检查 5 个目录全部归档并同步 `reports.json`（均已写入对应 `approval.json`）。
- [x] **2026-12-01 22:52 | 三维球路物理 Oracle 与敏感性实验**：复现 Volley3D §5.3 重力+二次阻力求解器并测 11 合成场景 × 2 帧率（1,484 组条件）；证实理想输入亚毫米收敛，但单端 1 帧偏移 P90 误差达 36–39 cm、漏一次中间触球误差达 1.67–2.79 m → [物理 Oracle 实验记录](../notes/experiments/ball_interaction/2026-12-01-physics-oracle.md)。
- [x] **2026-12-01 21:46 | VNL 八回合双模型诊断**：复用官方对齐选出男女各 4 回合（4,170 帧）跑通 Deep-EIoU 与 WASB；用户确认效果不错（WASB 定位准确值得配合物理方法继续，Deep-EIoU 可用并引出实名名单关联需求），据此启动场地跳跃与三维球路两路独立验证 → [VNL 双模型记录](../notes/experiments/2026-12-01-vnl-dual-baseline.md)。
- [x] **2026-12-01 21:28 | 冒烟结果接入 SSH 多媒体审阅**：将 Deep-EIoU 与 WASB 120 帧冒烟结果接入共用 `18765` 服务并验证播放与远程保存 → [运行记录](../notes/implemented/2026-12-01-volley3d-runtime.md)。
- [x] **2026-12-01 21:01 | SMPL male/female 模型补齐**：经 STAF Colab 渠道获取内容互异的 male/female 原版，无损转换并通过三种性别 SMPL/WHAM 前向验证，统一目录 `${VOLLEY_DATA_ROOT}/shared_assets/volley3d/body_models/smpl/` → [SMPL 资产记录](../notes/implemented/pose_motion/2026-12-01-smpl-assets.md)。
- [x] **2026-12-01 14:04 | SMPL neutral 与 WHAM 辅助包补齐**：获取 HMR2 neutral 模型与 WHAM 官方辅助包并验证 7 类参数一致；识别并拦截同内容 gender 别名文件 → [SMPL 资产记录](../notes/implemented/pose_motion/2026-12-01-smpl-assets.md)。
- [x] **2026-12-01 12:42 | 核心环境搭建、首批推理与大包续传**：完成 4 个核心权重下载、固定覆盖环境、Deep-EIoU（120 帧 / 1,427 轨迹）与 WASB（120 帧 / 3 帧候选）冒烟运行，启动 VolliQ（12 线程）与 Volleyball（8 线程）并发续传 → [运行记录](../notes/implemented/2026-12-01-volley3d-runtime.md)。
- [x] **2026-12-01 11:40 | 论文 TeX 获取与资产谱系盘点**：解包 Volley3D arXiv v1 TeX，厘清公开组件与作者未公开项（核心代码、PoseConvSpot、球场/折返标注未公开；SportsJumpMotion/SportsMOT 需申请），下载公开 Perez 球标注与球员追踪扩展标注 → [资源记录](../notes/implemented/2026-12-01-volley3d-resources.md)。
