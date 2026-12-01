# .agents/notes 使用约定

这里只放**组织好的纯文本 markdown 文档**，是项目的原子知识与证据仓库。实验数据、json、图片、视频、模型权重、日志等一律不放，统一用路径引用（目录大重构导致旧路径失效时，查或维护 `path-mapping.md`）。

外部路径的变量记法遵循根 [AGENTS.md 的机器路径约定](../../AGENTS.md#机器路径约定)；执行文档中的命令前先在同一次 Shell 调用中加载 `paths.local.sh`。

## 目录

| 目录 | 内容 |
|---|---|
| `proposed/<模块>/` | 提议中、尚未实现的设计、Idea 与问题观察 |
| `implemented/<模块>/` | 已实现的设计、协议、规格（含实现位置与验证边界） |
| `rejected/<模块>/` | 曾提议或实现过、但已放弃的内容及放弃原因 |
| `experiments/<模块>/` | 结构化正式实验记录（目的、设置、结果、失败边界、数据/归档路径） |
| `templates/` | 根/模块、任务、提案与实验记录的统一模板 |

`<模块>` 名称与仓库顶层代码模块目录保持一致，按需创建子目录。

跨模块的项目级文档直接放在对应状态目录根部，frontmatter 使用 `module: project`；这是文档作用域，不要求创建同名代码模块。

## 文件与 Frontmatter 约定

- 文件名统一 `YYYY-MM-DD-kebab-case.md`：日期前缀为文档所述工作发生的日期；同一主题持续更新时保持最初日期，不再改名。
- 文件开头必须有 frontmatter：

```markdown
---
status: proposed | implemented | partial | rejected
module: <模块名>
date: YYYY-MM-DD
tier: major | minor
task: <所属任务文件名，可选>
---
```

- `status: partial` 表示部分实现，正文必须写清哪些已实现、哪些未实现；`experiments/` 下的实验记录不强制要求 `status`，但必须含 `module`、`date`、`tier`（及可选 `task`）。
- **`tier` 权重分级（防止重要方向与碎记录混杂）**：
  - `major`：总体架构、关键技术路线抉择、唯一评测协议、阶段性里程碑结论。所有 `major` 文档同时登记到根 [AGENTS.md](../../AGENTS.md) 的“关键文档与模块入口”。
  - `minor`（默认）：常规模块设计、局部优化与普通实验。

## 流转与降噪规则

1. **一对一严格流转**：`proposed → implemented` 或 `rejected` 必须**同时移动文件夹并更新 `status`**。一份 `proposed` 对应一份 `implemented`/`rejected`（不合并进既有文档），后续文档必须保留原提案完整内容以保证意图可追溯。
2. **退休不删文**：`implemented` 的内容被废弃时移入 `rejected/`，在**文档顶部追加退休日期与放弃原因**，保留下方原内容。
3. **顶部追加覆盖（仅限已定稿的 `notes/` 文档）**：人类中途更改范围、撤回要求或纠偏时，在对应 `notes/` 文档正文顶部追加带 `YYYY-MM-DD HH:MM` 的纠偏说明，不静默修改历史推理。注意该规则**不适用于 `.agents/tasks/*.md`**（任务文件直接覆写“当前状态”并在“推进脉络”顶部按时间倒序追加）。
4. **控制 `experiments/` 建档粒度**：只有能回答明确问题、产出阶段性结论的正式实验才单开一篇 `experiments/` 文档；小排查、脚本微调、单次修图/排版优先追加到既有主题文档内，或留在对应运行目录 `README.md` 中随实验归档。

## 图片、数据与诚实披露

- notes 中不放图片或大文件；需要大量配图的文档放在 `${VOLLEY_DOCS_ROOT}`，或文字引用实验目录 / `${VOLLEY_DATA_ROOT}/Archived/eval/` 下的路径。
- 严格区分“运行/交付完成”与“质量验收通过”；保留失败样本与异常记录，不隐瞒限制或静默替换坏结果。
