# .agents/tasks 使用约定

这里是项目的**任务脉络层**，用目录本身充当全局活跃看板（不另设 `TASKS.md`，避免双写失步）。

## 核心规则

1. **根目录即活跃看板**：`.agents/tasks/` 根目录**只放当前活跃的任务**（`active`、`needs_human`、`blocked`）。展开目录看到的几个文件，就是项目当前正在推进的全部主线。
2. **结项即归档**：任务完成（`done`）或放弃（`dropped`）后，更新 frontmatter 与最终结论，立即移入 `.agents/tasks/_archived/`，完整保留历史脉络。
3. **SSOT 边界（只写脉络，不抄正文）**：任务文件只维护顶部“当前状态”与下方“推进脉络 + `notes/` 链接”；详细方案、规格、实验参数与分析一律留在 `.agents/notes/` 中，不在此重复粘贴正文。
4. **建档门槛**：需要多轮推进、跨模块协调、并行/串行验证多个 Idea，或需要挂接多次实验的目标才建任务文件；单回合即可收尾的小改动直接完成，无需建档。

## 文件命名与 Frontmatter

- 文件名：`kebab-case.md`（或带起始日期 `YYYY-MM-DD-kebab-case.md`），归档时不改名。
- 顶部固定 frontmatter：

```markdown
---
status: active | needs_human | blocked | done | dropped
updated: YYYY-MM-DD
---
```

- 当有实验结果待人类审阅、方向待人类拍板或预算/资源待授权时，务必将 `status` 改为 `needs_human`，并在“待人类决策”一栏写明具体事项与审阅路径（如 `experiments/<id>/review/index.html`）。

## 标准模板

新建任务请直接参照 [task.md](../notes/templates/task.md)。
