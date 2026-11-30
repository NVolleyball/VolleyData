---
status: implemented
module: project
date: 2026-12-01
tier: major
task: project-framework.md
---

# VolleyData 整体框架与六个探索方向

## 背景与定位

VolleyData 围绕排球视频与相关数据开展技术探索，服务于两类功能目标：

- **A：比赛视频结构化与状态重建**——为赛事数据平台、比赛复盘和后续分析提供结构化信息。
- **B：个人技术动作拟合与分析**——为动作观察、对比和个人训练辅助提供能力。

围绕 A、B 两条功能主线，项目划分为六个并列的探索方向与对应顶层代码模块。各模块在探索期可基于既有开源或学术工作独立推进，待数据预处理逐步完善、各方向能力与需求清晰后，再考虑跨模块整合。

## 六个方向与模块划分

方向编号（0–5）仅用于指代与延续前序讨论，不代表串行依赖顺序；各方向在仓库中对应独立的顶层模块目录：

| 方向 | 代码模块 | 核心问题 | 职责范围与边界 |
|---|---|---|---|
| **0. 数据获取、整理与预处理** | [`data_prep/`](../../../data_prep/AGENTS.md) | 有哪些数据可用，如何整理成适合探索的素材？ | 比赛与训练视频、已有比赛记录和外部数据集的获取与整理；来源、比赛身份、录像版本和已有标注的关联；数据清洗、格式转换及既有数据间的对齐。不负责视觉内容的自动识别。 |
| **1. 比赛时间结构与事件定位** | [`temporal_events/`](../../../temporal_events/AGENTS.md) | 视频中什么时候在比赛，什么时候发生了什么？ | 有效比赛片段、局与回合区间、回放等时间结构，以及发球、触球、进攻等事件的时间定位。区间切分与瞬间事件定位作为内部不同子问题保留。 |
| **2. 比赛状态重建（GSR）** | [`game_state/`](../../../game_state/AGENTS.md) | 球员在球场哪里、怎样移动、身份是什么？ | 球场与相机几何、球员位置与轨迹、球队区分及身份关联。关注球场尺度的人员状态，人体关节与动作细节由 `pose_motion` 负责。 |
| **3. 球轨迹重建与人球交互** | [`ball_interaction/`](../../../ball_interaction/AGENTS.md) | 球怎样运动，与球员发生了什么交互？ | 球的检测与追踪、二维与三维轨迹恢复、触球时刻与触球人的关联。二维追踪、三维恢复和交互理解作为内部不同子问题保留。 |
| **4. 人体姿态与运动恢复** | [`pose_motion/`](../../../pose_motion/AGENTS.md) | 能从视频中恢复怎样的人体姿态和运动过程？ | 人体关键点、姿态、身体模型及连续运动恢复，覆盖比赛画面与个人训练画面等不同输入条件，产出动作表示。 |
| **5. 技术动作对齐与比较** | [`action_analysis/`](../../../action_analysis/AGENTS.md) | 不同动作如何对应，可以描述和比较哪些差异？ | 动作阶段划分、关键时刻提取、时间对齐、动作表示与可解释差异分析。自动评分与训练建议是否纳入，视后续调研结果决定。 |

## 功能归属与交叉边界

| 功能目标 | 主要关联模块 |
|---|---|
| A：比赛视频结构化与状态重建 | `temporal_events`、`game_state`、`ball_interaction` |
| B：个人技术动作拟合与分析 | `pose_motion`、`action_analysis` |
| 两条主线的数据准备 | `data_prep` |

主要归属不构成严格依赖链，交叉处按问题与产出划分：

- **`data_prep` 与 `temporal_events`**：前者处理已有数据之间的关联与整理，后者研究如何从视频中自动识别时间区间与事件。
- **`temporal_events` 与 `ball_interaction`**：前者关注事件的时间位置，后者从球路与人球关系研究触球及其归属，两者可互相提供证据。
- **`game_state` 与 `pose_motion`**：前者关注球员在球场中的位置、移动与身份，后者关注身体姿态与运动过程。
- **`pose_motion` 与 `action_analysis`**：前者负责获得人体运动表示，后者研究动作对应关系与可解释差异。

此外，`temporal_events` 的事件定位可为动作分析提供片段，`pose_motion` 也可辅助触球判断；B 主线可直接基于个人训练素材独立推进，各模块在探索阶段均可使用既有数据集或外部工作先行验证，再反向提出数据需求给 `data_prep`。

## 模块演进约定

- 顶层模块目录用于划清职责边界与多会话并发隔离，不提前约束各模块内部的模型框架、原型数据格式或跨模块统一接口。
- 探索阶段若某外部原型跨越多个方向，归属其核心产出所在模块并在对应 `<module>/AGENTS.md` 中注明；同一模块内也可并行尝试多套实现。
- 具体技术路线、实验设计与验收指标，在各模块实际启动调研后另立任务与方案文档确定。

---

## 实施记录

- **最终状态**：`implemented`（整体框架、六方向职责边界与顶层模块骨架已落地生效）
- **落地位置**：
  - 根项目说明与模块登记：[AGENTS.md](../../../AGENTS.md)、[README.md](../../../README.md)
  - 顶层模块快照：[data_prep/AGENTS.md](../../../data_prep/AGENTS.md)、[temporal_events/AGENTS.md](../../../temporal_events/AGENTS.md)、[game_state/AGENTS.md](../../../game_state/AGENTS.md)、[ball_interaction/AGENTS.md](../../../ball_interaction/AGENTS.md)、[pose_motion/AGENTS.md](../../../pose_motion/AGENTS.md)、[action_analysis/AGENTS.md](../../../action_analysis/AGENTS.md)
- **关联任务**：[project-framework.md](../../tasks/_archived/project-framework.md)
