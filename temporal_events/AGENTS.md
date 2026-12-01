# temporal_events 模块（现态快照）

> 本文件只描述当前生效状态，严格控制在 80 行以内。详细设计、演进与实验证据均放在 `.agents/notes/` 中，这里只放链接。

## 职责与边界

- **负责**：比赛视频的时间结构切分（有效比赛片段、局与回合区间、回放等）以及关键事件（发球、触球、进攻等）的时间定位（对应方向 1，主要归属功能主线 A）。
- **不负责**：既有标注与多源录像之间的元数据对齐（由 `data_prep` 负责）；基于球轨迹与人球关系的触球人归属重建（由 `ball_interaction` 负责，两者可互相提供证据）。

## 当前唯一有效入口

运行入口为 `bash temporal_events/runtime/run.sh <模式> ...`，在仓库根执行；模式为 `spot`、`analytics`、`analytics-stream`、`volleylitics`、`volleylitics-smoke`。参数与环境重建见 [runtime/README.md](runtime/README.md)。调研脉络见[任务记录](../.agents/tasks/temporal-events-research.md)。

## 关键目录与文件

- `runtime/`：最小运行入口、依赖约束、固定版本源码准备及兼容补丁。
- `runtime/volleylitics_smoke.py`：作者公开音频的 DSP / 真实哨声 CNN 检查；`volleylitics_report.py` 生成此批短片审阅页。原版管线由 `run.sh volleylitics` 启动，独立环境与源码由 `setup_volleylitics.sh` 准备。
- `runtime/author_examples.py`：作者原视频与三段 GIF 的诊断准备、当前/历史预处理对照、转播错误复核及远程审阅；不是新的生产分类入口。
- `runtime/stream_analytics.py`：整场流式批处理、实际 PTS、逐窗概率、CSV、同类连续段和断点恢复；`status_review.py` / `.html` 生成审阅页，按 [共用审阅入口](../review_tools/AGENTS.md) 提供 SSH HTTP 访问及远程审批保存（生成时复制 `review-client.js`）。
- `runtime/_upstream/`：可重建的第三方运行副本（忽略，不入库）。
- 隔离环境：`external-data/temporal_events/envs/{spot,analytics}/`，只读继承本机 `hair-gs` 的基础 Python/PyTorch 库。
- 第三方代码与论文资料：`external-data/temporal_events/`（不入库；来源、版本与获取状态见下方调研记录）。
- 作者状态模型：`/share/XiaoYiFei/volley_data/shared_assets/temporal_events/volleyball_analytics/game_state/`，优先复用共享台账。
- Volleylitics 三份作者权重及示例短片：`/share/XiaoYiFei/volley_data/shared_assets/temporal_events/volleylitics/`；源码为 `external-data/temporal_events/repos/Volleylitics/`，环境为 `envs/volleylitics/`。
- 比赛输入复用[第 0 阶段共享录像](../.agents/notes/implemented/data_prep/2026-12-01-match-video-collection.md)；来源采集、整理及既有标注对齐由 `data_prep` 管理。

## 当前已知限制与约束

- 区间切分与瞬间事件定位作为模块内部不同子问题保留，具体技术路线待调研后确定。
- STES 已通过随机网络 CPU/GPU 前向与反向检查，尚无任务 checkpoint。
- Volleylitics 已用三份作者真实权重跑通作者 match27 的三分钟回合检测与 7 个切片；保留 11 个不确定区间及音频反例，未做正式质量评测。旧系统 FFmpeg 的 NVENC 参数不兼容，隔离环境 FFmpeg 7.0.2 自动使用 libx264 完成切片；详见[试跑记录](../.agents/notes/experiments/temporal_events/2026-12-01-volleylitics-smoke.md)。
- analytics 在作者固定视角示例上基本正常，在两场 VNL 转播上明显失败；新旧预处理均复现差异，支持适用域不匹配。**停止将当前现成模型用于一般转播**；大参数不再作为权重损坏证据。详见[作者示例对照](../.agents/notes/experiments/temporal_events/2026-12-01-author-examples.md)。
- 目前只有原始状态时间线与助手盲审初筛，待人类审阅；未完成可靠回合边界生成、完整 GUI/训练系统复现。

## 关联权威文档

- 整体框架与方向职责：[2026-12-01-project-framework.md](../.agents/notes/implemented/2026-12-01-project-framework.md)
- 候选项目与资料：[VNL-STES 与 volleyball_analytics](../.agents/notes/proposed/temporal_events/2026-12-01-vnl-stes-volleyball-analytics.md)
- 环境、验证结果与归档：[运行准备记录](../.agents/notes/implemented/temporal_events/2026-12-01-runtime-bootstrap.md)
