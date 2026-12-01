# ball_interaction 模块（现态快照）

> 本文件只描述当前生效状态，严格控制在 80 行以内。详细设计、演进与实验证据均放在 `.agents/notes/` 中，这里只放链接。

## 职责与边界

- **负责**：排球的检测与追踪、二维与三维球轨迹恢复，以及触球时刻与触球球员的交互关联（对应方向 3，主要归属功能主线 A）。
- **不负责**：宏观比赛回合与回放时间结构切分（由 `temporal_events` 负责，两者在触球事件上可互相提供证据）；全局球员身份追踪（由 `game_state` 负责）。

## 当前唯一有效入口

当前入口为 `runtime/run.py`：使用 WASB 官方排球权重进行短片球检测。运行环境复用 `../game_state/runtime/setup_env.sh` 建立的 `external-data/volley3d/envs/core/bin/python`；参数为 `--video <视频> --output experiments/<运行目录>/wasb`。

## 关键目录与文件

- `runtime/run.py`：输出逐帧 CSV、所有候选点、结果 JSON 与叠加视频。
- `runtime/check_tracknet.py`：TrackNetV3 / InpaintNet 随机权重前向、反向检查，参数 `--output experiments/<运行目录>/tracknet`。
- [运行记录与复现命令](../.agents/notes/implemented/2026-12-01-volley3d-runtime.md)。
- VNL 双模型批次复用本模块入口；编排与三路审阅模板位于 `../game_state/runtime/vnl_batch.py`、`vnl_review.html`，参数及选片冻结在实验 `plan.json`，不改动 WASB 默认阈值。

## 当前已知限制与约束

- 二维追踪、三维轨迹恢复与人球交互理解作为模块内部不同子问题保留，具体技术路线待调研后确定。
- WASB 已完成 VNL 8 段 / 4,170 帧诊断，存在明确有效球漏检；候选覆盖不是召回率，人工审阅 pending。配置、完整输出和 HTTP 审阅见 [VNL 实验记录](../.agents/notes/experiments/2026-12-01-vnl-dual-baseline.md)。
- 未取得 Volley3D 重训的 TrackNetV3 排球权重；随机权重检查不表示球检测能力。未实现触球归属或三维球路。
- 资料入口：[Volley3D 资源记录](../.agents/notes/implemented/2026-12-01-volley3d-resources.md)。

## 关联权威文档

- 整体框架与方向职责：[2026-12-01-project-framework.md](../.agents/notes/implemented/2026-12-01-project-framework.md)
