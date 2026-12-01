# temporal_events 模块（现态快照）

> 本文件只描述当前生效状态，严格控制在 80 行以内。详细设计、演进与实验证据均放在 `.agents/notes/` 中，这里只放链接。

## 职责与边界

- **负责**：比赛视频的时间结构切分（有效比赛片段、局与回合区间、回放等）以及关键事件（发球、触球、进攻等）的时间定位（对应方向 1，主要归属功能主线 A）。
- **不负责**：既有标注与多源录像之间的元数据对齐（由 `data_prep` 负责）；基于球轨迹与人球关系的触球人归属重建（由 `ball_interaction` 负责，两者可互相提供证据）。

## 当前唯一有效入口

运行与环境准备命令先在仓库根加载 `source ./paths.local.sh`；变量约定见根 [AGENTS.md](../AGENTS.md#机器路径约定)。

运行入口为 `bash temporal_events/runtime/run.sh <模式> ...`，在仓库根执行；模式为 `spot`、`analytics`、`analytics-stream`、`volleylitics`、`volleylitics-smoke`、`volleylitics-vnl`。参数与环境重建见 [runtime/README.md](runtime/README.md)。调研脉络见[任务记录](../.agents/tasks/temporal-events-research.md)。

## 关键目录与文件

- `runtime/`：最小运行入口、依赖约束、固定版本源码准备及兼容补丁。
- `runtime/volleylitics_vnl.py`：两场完整 VNL 的原版推理与阶段缓存；`volleylitics_vnl_report.py` 及 `volleylitics_vnl_review.{html,css,js}` 提供官方逐分起止对照、全量预测/不确定区间和远程审阅。
- `runtime/volleylitics_smoke.py`：作者公开音频的 DSP / 真实哨声 CNN 检查；`volleylitics_report.py` 生成此批短片审阅页。原版管线由 `run.sh volleylitics` 启动，独立环境与源码由 `setup_volleylitics.sh` 准备。
- `runtime/author_examples.py`：作者原视频与三段 GIF 的诊断准备、当前/历史预处理对照、转播错误复核及远程审阅；不是新的生产分类入口。
- `runtime/stream_analytics.py`：整场流式批处理、实际 PTS、逐窗概率、CSV、同类连续段和断点恢复；`status_review.py` / `.html` 生成审阅页，按 [共用审阅入口](../review_tools/AGENTS.md) 提供 SSH HTTP 访问及远程审批保存（生成时复制 `review-client.js`）。
- `runtime/_upstream/`：可重建的第三方运行副本（忽略，不入库）。
- 隔离环境：`external-data/temporal_events/envs/{spot,analytics}/`，只读继承`${VOLLEY_BASE_PYTHON}` 所属基础环境的 Python/PyTorch 库。
- 第三方代码与论文资料：`external-data/temporal_events/`（不入库；来源、版本与获取状态见下方调研记录）。
- 作者状态模型：`${VOLLEY_DATA_ROOT}/shared_assets/temporal_events/volleyball_analytics/game_state/`，优先复用共享台账。
- Volleylitics 三份作者权重及示例短片：`${VOLLEY_DATA_ROOT}/shared_assets/temporal_events/volleylitics/`；源码为 `external-data/temporal_events/repos/Volleylitics/`，环境为 `envs/volleylitics/`。
- 比赛输入复用[第 0 阶段共享录像](../.agents/notes/implemented/data_prep/2026-12-01-match-video-collection.md)；来源采集、整理及既有标注对齐由 `data_prep` 管理。

## 当前已知限制与约束

- 区间切分与瞬间事件定位作为模块内部不同子问题保留，具体技术路线待调研后确定。
- STES 已通过随机网络 CPU/GPU 前向与反向检查，尚无公开任务 checkpoint，当前搁置。
- Volleylitics 已用三份作者真实权重跑通作者 match27 的三分钟回合检测与 7 个切片，**已通过人类基础试跑验收**，可继续推进至一般转播录像验证；保留 11 个不确定区间及音频反例，尚未做正式质量评测。详见[试跑记录](../.agents/notes/experiments/temporal_events/2026-12-01-volleylitics-smoke.md)。
- Volleylitics 两场 VNL 整场测试已完成：269 个接受区间与 455 个不确定区间，包含片头/赛后误检及百秒合并，**尚待人类质量验收**；官方 323 小分与 21 个发球锚点只作审阅参照，不参与检测。见 [VNL 记录](../.agents/notes/experiments/temporal_events/2026-12-01-volleylitics-vnl.md)。
- analytics 在作者固定视角示例上基本正常，但在一般变动视角 VNL 转播上严重失败（适用域不匹配），**已由人类确认正式放弃**，不再投入。详见[作者示例对照](../.agents/notes/experiments/temporal_events/2026-12-01-author-examples.md)。

## 关联权威文档

- 整体框架与方向职责：[2026-12-01-project-framework.md](../.agents/notes/implemented/2026-12-01-project-framework.md)
- 候选项目与资料：[VNL-STES 与 volleyball_analytics](../.agents/notes/proposed/temporal_events/2026-12-01-vnl-stes-volleyball-analytics.md)
- 环境、验证结果与归档：[运行准备记录](../.agents/notes/implemented/temporal_events/2026-12-01-runtime-bootstrap.md)
