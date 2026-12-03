# game_state 模块（现态快照）

> 本文件只描述当前生效状态，严格控制在 80 行以内。详细设计、演进与实验证据均放在 `.agents/notes/` 中，这里只放链接。

## 职责与边界

- **负责**：排球比赛状态重建（GSR），包括球场与相机几何标定、球员球场位置与轨迹追踪、球队区分及球员身份关联（对应方向 2，主要归属功能主线 A）。
- **不负责**：细粒度人体关节姿态、身体模型与连续动作过程恢复（由 `pose_motion` 负责）；球轨迹与人球交互分析（由 `ball_interaction` 负责）。

## 当前唯一有效入口

运行与环境准备命令先在仓库根加载 `source ./paths.local.sh`；变量约定见根 [AGENTS.md](../AGENTS.md#机器路径约定)。

当前入口为 `runtime/run.py`：Deep-EIoU / YOLOX / OSNet 短片球员追踪。先用 `runtime/setup_env.sh` 配置覆盖环境，`runtime/prepare_sources.py` 建立固定源码的兼容副本；解释器为 `external-data/volley3d/envs/core/bin/python`。

运行参数：`--video <视频> --output experiments/<运行目录>/deep-eiou`；完整命令与证据见 [运行记录](../.agents/notes/implemented/2026-12-01-volley3d-runtime.md)。

## 关键目录与文件

- `runtime/run.py`：真实 SportsMOT 检测 / ReID 权重、MOT 轨迹、结果 JSON 与叠加视频。
- `runtime/prepare_sources.py`、`compatibility.patch`：保留原始第三方仓库，兼容副本不入库。
- `runtime/overlay-lock.txt`：覆盖环境版本锁定；依赖本机指定基础 Python / PyTorch。
- `runtime/check_backbones.py`：PVTv2 / TinyViT 随机权重前向检查。
- `runtime/vnl_batch.py --experiment <实验目录> prepare|run|report`：依据 `plan.json` 选窗裁片、调用 Deep-EIoU 与 WASB 的现有入口并汇总；按顺序完成各阶段，完整处理输入帧，`vnl_review.html` 提供三路同步审阅与远程保存。
- `runtime/court_jump.py --experiment <实验目录>`：消费既有 VNL 视频、MOT 轨迹及人工 `annotations.json`，输出随镜头变化的场地投影、Butterworth 平滑和跳跃物理诊断；输入设置见实验 `plan.json`，不会自动检测起落。`court_jump_review.html` 提供视频、俯视轨迹与跳跃曲线同步审阅。
- `runtime/landing_ablation.py --experiment <实验目录> prepare|run`：复用冻结的 `clips/` 投影、`source/` 旧协议及根目录复核标注，生成起落裁剪证据和四组落地对照；先隔离腾空观测再平滑，区分边界与接地脚点影响。独立诊断入口，不覆盖旧版结果；用法与输入契约见[落地对照记录](../.agents/notes/experiments/game_state/2026-12-02-vnl-landing-ablation.md)。
- `runtime/pose_linkage.py --experiment <实验目录> prepare|run`：使用 WHAM 环境；`prepare` 另传 `--landing <D组归档> --wham <MOT人体归档>`。只读复用缓存，输出固定边界的自动踝点/网格足点对照与脚速起落探针；[联动记录](../.agents/notes/experiments/game_state/2026-12-02-pose-game-linkage.md)定义协议及限制。
- 自动流程：WHAM环境运行 `runtime/auto_grounding.py --experiment <新目录> --source <WHAM-MOT批次> --calibration <标定批次> [--clip <视频ID> --track-id <球员ID>] [--contacts <既有接触缓存>] all`；自动导出接触、识别起落、取点并生成报告。首次重放可传`--gpu`；`--reference`只供事后D/F对照，非推理输入；协议与复现见[自动化记录](../.agents/notes/experiments/game_state/2026-12-02-auto-grounding.md)。

- 整分全员入口：WHAM环境运行 `runtime/rally_tracking.py --experiment <新目录> --source <标定批次> --grounding <自动脚点批次> prepare`，再依次`run`、`report`；自动选每侧6身份、同镜头标定扩展、碎片关联与状态化缺口，复用前端缓存，无需GPU。见[整分记录](../.agents/notes/experiments/game_state/2026-12-02-rally-tracking.md)及[全员审阅](http://127.0.0.1:18765/r/vnl-rally-tracking/review/index.html)。
- 遮挡止血与四方案对照入口（v2.1）：WHAM环境运行 `runtime/rally_occlusion_repair.py --experiment <新目录> prepare|features|run|report`（`features` 自动调度 `core` 环境 OSNet）；同页对比 `B0/L1/L2A/L2B` 并输出 5 张视觉自检拼图，见[四方案实验记录](../.agents/notes/experiments/game_state/2026-12-03-rally-occlusion-repair.md)与[v2.1 审阅](http://127.0.0.1:18765/r/vnl-rally-occlusion-repair-v2/review/index.html)。
- 网前身份纠错 A/B 对照与 10 回合泛化入口：
  - 两例对照（`vnl_net_occlusion_ab_v1`）：WHAM 环境运行 `runtime/net_ab_experiment.py --experiment <目录> prepare|run|evaluate`（[两例记录](../.agents/notes/experiments/game_state/2026-12-03-net-occlusion-ab.md)）；
  - 10 回合泛化（`vnl_net_occlusion_gen_v1`）：WHAM 环境经 `runtime/net_gen_experiment.py` / `net_gen_batch.py` / `net_gen_review.py` 串联运行，复用隔离环境 `external-data/game_state/envs/{sam21,kpr}` 与共享缓存 `${VOLLEY_DATA_ROOT}/shared_assets/{game_state_net_occlusion,game_state_vnl10_20261203}/`；同页对比 10 回合 `L1/B/AB` 与 SAM 2.1 掩码，见[10 回合实验记录](../.agents/notes/experiments/game_state/2026-12-03-net-occlusion-generalization.md)与[10 回合审阅](http://127.0.0.1:18765/r/vnl-net-occlusion-gen/review/index.html)。

## 当前已知限制与约束

- 探索期可基于既有公开数据集或外部工作独立验证，具体技术路线待调研后确定。
- 已完成 120 帧运行检查及 VNL 8 段 / 4,170 帧双模型诊断，已获人类整体认可并归档；轨迹 ID 不代表实名身份。见 [VNL 实验记录](../.agents/notes/experiments/2026-12-01-vnl-dual-baseline.md)。
- 首轮场地跳跃诊断被人工判为需要改进；第二轮 D 组整体视觉效果已获基本认可，但依赖人工标注。联动 1 固定边界与自动起落已交付，推理采用本项目脚/髋运动拟合＋WHAM 接触分数，非 PoseConvSpot 复现。
- `v2.1 L1` 止血底座与两例 `B/AB` 已获人类认可（球衣号 OCR 已正式否决）；10 回合泛化对照（`vnl_net_occlusion_gen_v1`）已完成 5 轮视觉迭代并待人类验收：**融合方案 `AB`（SAM 2.1 过桥 + KPR 部位一致性复核/兜底）在 196 个冲突窗回接 135 窗，较纯 `B` 多保 4,296 帧、少 24 条 U 链且已绑定名额 0 冲突**；剩余结构性边界为超长回合 U 链断开后尚未在后续空旷帧回并空缺名额，以及重度遮挡双人拦网缺乏可靠接地端点。
- 未实现跨场未知机位自动标定、整分零断裂实名身份或完整三维比赛状态重建；同机位自动标定迁移仍以同场已验收参考帧为锚点。
- 资料入口：[Volley3D 资源记录](../.agents/notes/implemented/2026-12-01-volley3d-resources.md)。

## 关联权威文档

- 整体框架与方向职责：[2026-12-01-project-framework.md](../.agents/notes/implemented/2026-12-01-project-framework.md)
