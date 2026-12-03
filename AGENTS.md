# AGENTS.md

## 项目是什么

**VolleyData**：围绕排球视频与相关数据开展技术探索，为比赛复盘与个人技术练习形成可复用的处理能力和经过验证的数据产物。整体框架与方向职责见[整体框架与六个探索方向](.agents/notes/implemented/2026-12-01-project-framework.md)。

当前模块（每个模块维护独立的 `<module>/AGENTS.md` 现态快照）：

- `data_prep`：数据获取、整理与预处理（比赛/训练视频、已有记录与外部数据集关联清洗）
- `temporal_events`：比赛时间结构与事件定位（有效片段、回合区间与关键事件时间定位）
- `game_state`：比赛状态重建（GSR：球场与相机几何、球员位置轨迹与身份关联）
- `ball_interaction`：球轨迹重建与人球交互（球检测追踪、2D/3D 轨迹与触球归属）
- `pose_motion`：人体姿态与运动恢复（关键点、姿态、身体模型与连续运动表示）
- `action_analysis`：技术动作对齐与比较（动作阶段、时间对齐与可解释差异分析）

## 目录地图

| 路径 | 内容 | Git |
|---|---|---|
| `AGENTS.md` | 全局宪法：项目地图、核心原则、硬性工作规范与关键文档入口 | 跟踪 |
| `<module>/AGENTS.md` | 各模块**现态快照**（≤80 行）：职责、唯一当前入口、用法与边界 | 跟踪 |
| `paths.example.sh` / `paths.local.sh` | 机器路径配置模板 / 本机实际值 | 仅模板跟踪 |
| `review_tools/` | 项目共用 HTML 审阅服务（SSH 访问、多媒体与远程保存），不属于六个研究方向 | 跟踪 |
| `.agents/tasks/` | **任务脉络层**：根目录仅放当前活跃任务（目录本身即看板），结项移入 `_archived/` | 跟踪 |
| `.agents/notes/` | **原子知识与证据层**：`proposed/`、`implemented/`、`rejected/`、`experiments/` 与模板 | 跟踪 |
| `.claude/` | Claude Code 项目配置（`settings.local.json` 为个人配置，不跟踪） | 跟踪（除 `settings.local.json`） |
| `experiments/` | **进行中**的实验数据与运行态产物，写完记录即归档清理 | 不跟踪 |
| `external-data/` | 外部数据集、第三方代码与只读研究资料 | 不跟踪 |
| `${VOLLEY_DATA_ROOT}/Archived/eval/` | 冷数据归档：已完成并写入结构化记录的历史实验 | 不跟踪 |
| `${VOLLEY_DATA_ROOT}/shared_assets/` | 共享高成本资产与复用台账（如数据集、预处理产物、外部模型等） | 不跟踪 |
| `${VOLLEY_DOCS_ROOT}` | Obsidian 图文文档库，存放需要大量配图（`attachments/`）的 markdown 文档 | 不跟踪 |
| `${VOLLEY_TMP_ROOT}` | 实验相关临时文件专用目录（不污染 `/tmp`） | 不跟踪 |

## 核心管控原则（SSOT）

每类信息**有且只有一个权威来源**，其他位置只放链接、不复制正文，避免多处失步：

1. **规则与边界** → 根 `AGENTS.md`
2. **某模块现在怎么用、入口在哪** → `<module>/AGENTS.md`（仅留现态，直接覆盖更新，**严禁按日堆流水账**）
3. **当前在推哪些线、在跑什么实验、待人类拍什么板、各 Idea 成败脉络** → `.agents/tasks/*.md`
4. **具体方案的设计、落地规格、放弃原因、权威协议** → `.agents/notes/{proposed,implemented,rejected}/`
5. **某次正式实验的完整配置、结果、失败边界与数据路径** → `.agents/notes/experiments/`

## 工作规范

1. **目录不混用**：代码改动只在对应代码模块目录内进行；实验产物只写 `experiments/` 下自己的实验目录；`.agents/notes/` 只放纯文本 markdown（不放图片与大文件）。
2. **模块 `AGENTS.md` 现态快照纪律**：改动模块结构、脚本入口或核心契约时，在同一提交内**覆盖更新**对应模块的 `AGENTS.md`（严格控制在 80 行以内），只保留当前生效事实，历史演进留在 `.agents/notes/`。
3. **任务驱动脉络（`.agents/tasks/`）**：跨多轮、多 Idea 或多实验的工作必须建立任务文件，详见 [.agents/tasks/README.md](.agents/tasks/README.md)。任务文件严格保持固定两节结构（**覆盖更新**顶部“当前状态”，下方“推进脉络”按 `YYYY-MM-DD HH:MM` **时间倒序**追加，附 `notes/` 链接），**严禁新增 `## 最新决定` 等零散小节或使用“优先于下文”等相对措辞**；需人类验收或拍板时将 `status` 标为 `needs_human`；结项后标为 `done` 或 `dropped` 并移入 `.agents/tasks/_archived/`。
4. **notes 流转与降噪（`.agents/notes/`）**：详见 [.agents/notes/README.md](.agents/notes/README.md)。核心要点：
   - `proposed → implemented / rejected` 必须一对一迁移（同时移动目录并更新 `status`），保留原提案完整内容；已实施内容退休时移入 `rejected/` 并在顶部追加退休说明。
   - frontmatter 用 `tier: major | minor` 区分权重（重大方向、架构决策、唯一评测协议标 `major` 并挂到本文件下方“关键文档入口”）。
   - 收紧 `experiments/` 建档门槛：仅能回答明确问题或产出阶段性结论的正式实验单开文档；零碎排查、小修补丁直接追加到相关原记录或留在运行目录 `README.md`。
5. **实验命名与生命周期**：
   - 命名：`<YYYYMMDD>_<模块>_<主题>`。
   - 流程：`plan`（冻结配置、输入与源码来源）→ `prepare` → `run`（可中断/续跑）→ `report`（产出汇总及面向人类的离线审阅视图 `review/`）→ **写结构化实验记录（完成标志）** → 归档到 `${VOLLEY_DATA_ROOT}/Archived/eval/` 并清理本地目录。
6. **诚实披露与审阅桥**：
   - 严格区分**“运行/交付完成”**与**“质量验收通过”**，不得以退出码 0 宣称效果合格。
   - 失败现场与坏样本原样保留，禁止静默删除、挑好结果或用中间检查点冒充完整交付。
   - 凡需人类主观/视觉评估的批次，主动生成离线可交互 `index.html` 或分页对照 PDF（置于 `experiments/<id>/review/`），并将人类审阅决定落盘为 `approval.json` 等结构化文件。
   - **HTML 交付必须适配本机 App 经 SSH 连接远程工作区的实际模式**：按 [review_tools/AGENTS.md](review_tools/AGENTS.md) 注册报告并交付 HTTP 入口；媒体用相对链接按需加载，人工决定保存回远程。单个远程 HTML 文件链接、浏览器本地文件选择或本地下载，不算完成远程审阅交付。须区分服务端已验证与用户本机已验收。
   - 人类中途改变范围或纠偏时：对已定稿的 `.agents/notes/` 文档，在正文顶部追加带 `YYYY-MM-DD HH:MM` 的纠偏说明，不静默改写历史推理；对 `.agents/tasks/*.md` 则直接覆盖更新“当前状态”并在“推进脉络”顶部追加带时间戳的记录（不另起 `## 最新决定` 小节）。
7. **统一评测单一入口（SSOT）**：所有正式对比与消融数值必须遵循统一评测协议（机器可读参数 JSON + 唯一权威结果页）。同一协议、同一测试集下同一方法只允许有一组权威分数；禁止混拼历史版本口径；修改评测参数必须升级协议版本号并重评。
8. **共享高成本资产复用**：高成本数据集、标注、预处理或外部 API 产物统一存放在 `${VOLLEY_DATA_ROOT}/shared_assets/`，并在其 `README.md` 登记资产与来源的对应关系，强制复用、避免重复计算或重复付费。
9. **长时间实验观察**：长任务运行期间每 5–10 分钟低频采样一次 GPU/CPU 与任务进度（写入实验目录 `resources.jsonl` 等），不过度轮询。
10. **临时文件位置**：实验相关临时文件统一存放在 `${VOLLEY_TMP_ROOT}`，不使用 `/tmp`。
11. **避免过度防御**：工作区为单用户自主管理，不需要做逐文件 SHA256 校验等无意义的过度防御逻辑。
12. **Git 规范**：代码、测试、规范、`.agents/` 入库；实验数据、大二进制、日志、缓存、凭据、备份不入库。
13. **语言与可读性**：一切文档以及对用户的回复统一使用中文（无论提问使用何种语言）。面向人类的回复、任务现态与结论段优先写清结论、对目标的影响和下一步，细节分层呈现，避免把大量内部变量名、零碎帧号与验证流水账堆成一句长段；模型名、推理等级、测试数等运行元信息收进简短附注或元信息区。

## 机器路径约定

- 本机外部路径统一配置于不入库的 `paths.local.sh`，变量定义见 [paths.example.sh](paths.example.sh)，首次配置与用法见 [README.md](README.md#本机路径配置)。运行相关命令前，在同一次 Shell 调用中于仓库根执行 `source ./paths.local.sh`；子进程继承环境变量。
- 入库代码不得硬编码含用户名或个人目录的绝对路径；仓库内路径使用相对路径或由脚本位置推导，仓库外路径通过配置变量获取。显式命令行路径优先，仅在需要默认路径时读取对应变量。
- 入库文档使用 `${VOLLEY_DATA_ROOT}`、`${VOLLEY_TMP_ROOT}`、`${VOLLEY_DOCS_ROOT}`、`${VOLLEY_BASE_PYTHON}` 表示对应位置，保留具体资源的相对子路径。变量记法不作为 Markdown 文件链接，审阅页面继续交付 HTTP 入口。
- 本地运行日志、实验产物和服务注册表可以保留解析后的真实路径；整理到入库文档时转换为变量形式。
- 不将本地配置中的真实值复制到代码默认值、模板或文档；工具的机器目录授权保存在被忽略的本地配置中。

## Session 协作与状态清理

基本人机交互单元为独立、短寿命且可能并行的 Session（Antigravity / Codex / Claude Code）。**聊天窗口视为易失上下文，仓库内的 `.agents/` 与代码提交才是唯一持久化记忆。**

1. **Session 开场**：新会话承接开发、讨论或实验任务前，先读取对应 `.agents/tasks/<name>.md` 与相关 `<module>/AGENTS.md`；若用户要求对齐进度或未指定具体任务，先扫描 `.agents/tasks/` 根目录，按 `needs_human / active / blocked` 汇总当前状态。
2. **Session 收尾与交接**：不把需要跨会话保留的关键结论仅留在聊天记录中，按任务类型区分落盘触发时机：
   - **纯讨论**：以**用户明确给出“收尾 / 整理 / 做好记录”等指令**作为讨论结束与落盘的触发标准（讨论进行中不擅自写入文档）。收到指令后：待验证方案落入 `.agents/notes/proposed/` 并挂回 `tasks/*.md`；讨论阶段即否决的想法直接在 `tasks/*.md` 脉络记一行原因，不必单开 `rejected/` 文档。
   - **开发 / 实验**：按清晰的阶段完成节点或会话中断/接近上下文上限时及时落盘交接——更新对应 `tasks/*.md` 顶部“当前状态”与“下一步”（半成品在 `notes/` 标 `status: partial` 写清余项；需人类验收/拍板标 `status: needs_human`），涉及入口改动时同步覆盖 `<module>/AGENTS.md`，尽量以干净的 `git commit` 结束。
3. **多 Session 并发隔离**：同时开启多个会话时，每个会话尽量认领独立的任务或代码模块，避免并发覆写同一个 `tasks/*.md` 或根/模块 `AGENTS.md`。
4. **Antigravity 主控 + Codex MCP 执行分工**：当本仓库以“Antigravity 主控 + Codex 通过 MCP 执行”模式推进时，实行明确读写分工（用户直接打开 Codex App 单独对话或单独执行任务时，仍按上述单 Session 规范执行）：
   - **Antigravity（面向人与统筹）**：独家负责与用户沟通、任务组织与结果验收，以及撰写/维护全部面向人类的仓库文档（`.agents/tasks/*.md`、`.agents/notes/**`、根与模块 `AGENTS.md`）和整轮验收后的 `git commit`。
   - **Codex（MCP 执行侧）**：可自由**读取** `.agents/` 与各级 `AGENTS.md` 获取上下文，但专注代码实现、测试、实验运行及实验流水线自身产物（日志、指标 JSON、图表与 `experiments/<id>/review/` 审阅页等），**不得擅自改写 `.agents/` 人类文档、根/模块 `AGENTS.md` 或自行 `git commit`**（除非派单显式指定），只向 Antigravity 返回供核验的精简技术事实与证据。
   - **授权内连续推进**：用户授权某项开发或实验后，Antigravity 可在授权范围内连续多轮调度 Codex 完成实现、实验、核验与同会话返工，整轮验收通过后再统一落盘文档与提交，不在执行中途无故打断。
5. **定期状态清理**：当用户发起“状态清理 / 项目盘点”时，按固定清单巡检并汇报待确认项：
   - 核查 `experiments/`：列出已结束或废弃但未写 `notes/experiments/` 或未归档至 `${VOLLEY_DATA_ROOT}/Archived/eval/` 的目录；
   - 核查 `.agents/tasks/`：提示将已结项或长期搁置的任务移入 `_archived/`，清理滞留的 `needs_human`；
   - 体检 `<module>/AGENTS.md`：收敛超 80 行或混入历史流水账的模块文件，恢复为纯粹现态快照；
   - 体检根 `AGENTS.md` 与 Git 状态：核对模块与 `tier: major` 关键文档登记完整，排查跨会话遗留的未提交改动。

## 关键文档与模块入口

### 核心架构与协议（`tier: major`）

- [整体框架与六个探索方向](.agents/notes/implemented/2026-12-01-project-framework.md)：项目功能主线、六方向职责边界与模块划分（`implemented`）。

### 模块入口

- [data_prep/AGENTS.md](data_prep/AGENTS.md)：数据获取、整理与预处理
- [temporal_events/AGENTS.md](temporal_events/AGENTS.md)：比赛时间结构与事件定位
- [game_state/AGENTS.md](game_state/AGENTS.md)：比赛状态重建（GSR）
- [ball_interaction/AGENTS.md](ball_interaction/AGENTS.md)：球轨迹重建与人球交互
- [pose_motion/AGENTS.md](pose_motion/AGENTS.md)：人体姿态与运动恢复
- [action_analysis/AGENTS.md](action_analysis/AGENTS.md)：技术动作对齐与比较

### 共用工具入口

- [review_tools/AGENTS.md](review_tools/AGENTS.md)：面向 SSH 工作模式的 HTML、多媒体与人工审阅保存。

## 当前明确的非目标

- 暂不提前统一各模块内部的数据格式、模型接口或运行框架；待各方向探索成熟、需求清晰后再考虑跨模块整合。
- 当前不展开完整赛事网站建设、自动技术评分、训练建议或完整战术评价；相关能力是否纳入后续探索，视调研结果另行决定。
