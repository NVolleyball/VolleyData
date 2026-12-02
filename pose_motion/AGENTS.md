# pose_motion 模块（现态快照）

> 本文件只描述当前生效状态，严格控制在 80 行以内。详细设计、演进与实验证据均放在 `.agents/notes/` 中，这里只放链接。

## 职责与边界

- **负责**：从比赛画面与个人训练视频中恢复人体关键点、三维姿态、身体模型及连续运动过程，产出可供分析的动作表示（对应方向 4，主要归属功能主线 B，同时可为触球判断提供辅助）。
- **不负责**：球场尺度上的球员全局位置与身份追踪（由 `game_state` 负责）；跨动作的时间对齐与差异比较分析（由 `action_analysis` 负责）。

## 当前唯一有效入口

运行、资产维护与环境准备命令先在仓库根加载 `source ./paths.local.sh`；变量约定见根 [AGENTS.md](../AGENTS.md#机器路径约定)。

视频恢复入口为 `runtime/run_wham.py --video <视频> --output experiments/<实验>/<运行> --mode local|global`，使用 `external-data/volley3d/envs/wham/bin/python`，运行时设置空闲 GPU 的 `CUDA_VISIBLE_DEVICES`。

- `local`：官方 YOLOv8x → ViTPose-H → HMR2a → WHAM → SMPL 相机坐标恢复与叠加视频。
- `global`：加入官方 DPVO 相机运动，保存世界坐标参数与官方地面视图；不允许静默降为 local。
- 默认 neutral、flip evaluation 开启、Temporal SMPLify 关闭。两段完整官方视频已验证两种模式；人工反馈效果差强人意。
- `runtime/build_wham_review.py --experiment <实验目录>` 生成同步/逐帧对照与远程保存页面并注册 HTTP 报告；[当前官方示例](http://127.0.0.1:18765/r/wham-official/review/index.html)。
- VNL 批次入口：同一 WHAM Python 运行 `runtime/vnl_wham.py --experiment experiments/<实验> prepare|run|report`；`run` 用 `--gpu <索引>`。沿用已标定的两段主镜头，保留原片帧号、逐帧 MOT 关联与相机坐标手腕；[VNL 审阅](http://127.0.0.1:18765/r/wham-vnl/review/index.html)。
- MOT 前端对照：`runtime/vnl_wham_mot.py --experiment experiments/<实验> prepare|run|report`；`run --gpu <索引>`。复用同两片与基线，用冻结MOT身份/框驱动ViTPose与WHAM；单视频可用 `run_wham.py --mot-input <JSON>`，数据契约与配置见[对照记录](../.agents/notes/experiments/pose_motion/2026-12-02-wham-mot-frontend.md)。

## 关键目录与文件

- `runtime/fetch_smpl_assets.py`：来源固定、断点续传、辅助包解压；不重复下载托管异常的 gender 别名。
- `runtime/check_smpl_assets.py`：三种性别 SMPL 与 WHAM 身体模型封装的数值检查。
- `runtime/prepare_gender_models.py`：验证转换无损、三种模板互异及 male/female 前向后启用运行链接；保留原始文件和旧错误来源现场。
- `runtime/compare_smpl_versions.py`：原版 Chumpy 与 NumPy neutral 的关键参数比较；本次 7 类参数最大绝对差均为 0。
- `runtime/setup_wham.sh`、`prepare_wham.py`：隔离依赖与固定上游运行副本；原生扩展构建步骤见运行记录。
- `runtime/fetch_wham_assets.py`：复用/补充共享视频前端权重及官方示例，`--mirror` 支持经内容核验的镜像续传。
- `runtime/wham_slam.py`：独立 DPVO 预处理；与同视频已完成 tracking 缓存一起用于 global 运行。
- WHAM 输出保留原始参数、6,890 顶点网格、逐帧 ID、相机坐标关节/手腕/脚踝 NPZ；`run.json` 记录完整性而非精度。
- `runtime/export_wham_contacts.py --source <WHAM-MOT批次> --output <接触缓存目录>`：WHAM环境重放既有前端特征，补出逐段四足接触分数与相机足点；不重跑检测、姿态前端或渲染。原contact是未限幅回归分数，按官方0.5阈值使用，不能擅自加sigmoid；37段重放网格与旧输出一致，见[自动联动记录](../.agents/notes/experiments/game_state/2026-12-02-auto-grounding.md)。
- [SMPL 渠道、文件对应与验证记录](../.agents/notes/implemented/pose_motion/2026-12-01-smpl-assets.md)。
- [WHAM 环境、兼容补丁和复现入口](../.agents/notes/implemented/pose_motion/2026-12-01-wham-video-runtime.md)；[官方示例实验](../.agents/notes/experiments/pose_motion/2026-12-01-wham-official.md)。

## 当前已知限制与约束

- 需兼顾比赛广播画面与个人训练画面两类输入条件，可直接使用个人训练素材先行探索。
- neutral/male/female 已全部补齐并通过身体模型检查；完整视频使用官方默认 neutral，不能解释为三种性别的视频效果均已验收。
- WHAM 两段官方视频全流程已通；VNL 两片共 407 帧原生 local 恢复已归档，因遮挡漂移与场边干扰审阅记 `needs_changes`，见[VNL 实验记录](../.agents/notes/experiments/pose_motion/2026-12-02-wham-vnl.md)。无三维真值精度评测；global 不等于球场标定，官方世界视图仅显示最长轨迹且相机随动。
- VNL 的 WHAM ID 与 Deep-EIoU ID 独立；逐帧关联拒绝低 IoU/歧义匹配，不自动合并人物或填补缺帧。重投影差异仅是前后端一致性，不能用于证明三维手腕精度。
- MOT 对照通过 `frontend.json` 映射连续段到原MOT身份；任意缺帧拆段，少于2帧的孤立段拒绝。球员集合为助手候选，输入MOT与框内姿态仍可能串人；不将绑定覆盖当作身份准确率，不自动补遮挡动作。
- [MOT对照审阅](http://127.0.0.1:18765/r/wham-mot/review/index.html)已完成两片 407 帧交付并获主线 A 下游 2D 联动阶段性认可（两段 `approval.json` 记 `approved`），暂缓死磕少数重叠帧姿态串人；源与结果归档路径见对照记录，后续联动见[2D 联动方案](../.agents/notes/proposed/2026-12-02-mainline-a-2d-linkage.md)。
- 本机原生扩展使用 CUDA 11.8 / A6000；DPVO 必须使用已验证的 Eigen 3.4.0，系统 3.3.7 编译版曾出现 CUDA 几何运算阻塞。
- 统一复用共享资产 `volley3d/body_models/smpl/`；旧 HMR2 错误 gender 别名移存 `body_models/rejected/hmr2_gender_aliases/`。完整 SMPL 模型仍遵循原始模型许可，不随 Git 分发。
- 身体资产维护仍用 `fetch_smpl_assets.py`、`prepare_gender_models.py`、`check_smpl_assets.py`；后两者使用既有 `envs/core/bin/python`，用法见 SMPL 记录。

## 关联权威文档

- 整体框架与方向职责：[2026-12-01-project-framework.md](../.agents/notes/implemented/2026-12-01-project-framework.md)
