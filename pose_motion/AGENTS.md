# pose_motion 模块（现态快照）

> 本文件只描述当前生效状态，严格控制在 80 行以内。详细设计、演进与实验证据均放在 `.agents/notes/` 中，这里只放链接。

## 职责与边界

- **负责**：从比赛画面与个人训练视频中恢复人体关键点、三维姿态、身体模型及连续运动过程，产出可供分析的动作表示（对应方向 4，主要归属功能主线 B，同时可为触球判断提供辅助）。
- **不负责**：球场尺度上的球员全局位置与身份追踪（由 `game_state` 负责）；跨动作的时间对齐与差异比较分析（由 `action_analysis` 负责）。

## 当前唯一有效入口

当前获取入口为 `runtime/fetch_smpl_assets.py`，下载 HMR2 neutral、STAF Colab male/female 与 WHAM 辅助包；默认写入共享资产 `volley3d/body_models/`，`--only-gender` 仅补两个性别文件。male/female 原版下载后运行 `runtime/prepare_gender_models.py --output experiments/<运行目录>/gender-check` 转换、验证并挂接。

兼容性检查入口为 `runtime/check_smpl_assets.py --gender neutral|male|female --output experiments/<运行目录>/check`，使用 `external-data/volley3d/envs/core/bin/python`（由 `game_state/runtime/setup_env.sh` 配置，含 `smplx==0.1.28`、`chumpy==0.70`）。

## 关键目录与文件

- `runtime/fetch_smpl_assets.py`：来源固定、断点续传、辅助包解压；不重复下载托管异常的 gender 别名。
- `runtime/check_smpl_assets.py`：三种性别 SMPL 与 WHAM 身体模型封装的数值检查。
- `runtime/prepare_gender_models.py`：验证转换无损、三种模板互异及 male/female 前向后启用运行链接；保留原始文件和旧错误来源现场。
- `runtime/compare_smpl_versions.py`：原版 Chumpy 与 NumPy neutral 的关键参数比较；本次 7 类参数最大绝对差均为 0。
- [SMPL 渠道、文件对应与验证记录](../.agents/notes/implemented/pose_motion/2026-12-01-smpl-assets.md)。

## 当前已知限制与约束

- 需兼顾比赛广播画面与个人训练画面两类输入条件，可直接使用个人训练素材先行探索。
- neutral/male/female 已全部补齐，模板及形状基底两两不同，三种 SMPL / WHAM 身体封装运行检查通过；WHAM 视频全流程、ViTPose 与姿态精度尚未验证。
- 统一复用共享资产 `volley3d/body_models/smpl/`；旧 HMR2 错误 gender 别名移存 `body_models/rejected/hmr2_gender_aliases/`。完整 SMPL 模型仍遵循原始模型许可，不随 Git 分发。

## 关联权威文档

- 整体框架与方向职责：[2026-12-01-project-framework.md](../.agents/notes/implemented/2026-12-01-project-framework.md)
