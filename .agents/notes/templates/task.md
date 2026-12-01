---
status: active
updated: YYYY-MM-DD HH:MM
---

# <任务名称>

## 当前状态

- **目标**：一句话说清要解决的问题与验收标准。
- **当前阶段**：一句话说明目前最新进度与结论。
- **运行中实验**：无（或填 `experiments/YYYYMMDD_<module>_<topic>`）
- **待人类决策**：无（若有，将顶部 `status` 改为 `needs_human`，并写明具体审阅入口或待拍板事项）
- **下一步**：下一步明确动作。

## 推进脉络

> 严格按 `YYYY-MM-DD HH:MM` **时间倒序**排列（最新在最上面）；只写一行结论与 `notes/` 链接，不复述正文，不新增其他 `##` 小节。

- [ ] **YYYY-MM-DD HH:MM | 简短主题**：核心假设或待验证计划 → [提案](../notes/proposed/<module>/YYYY-MM-DD-xxx.md)
- [x] **YYYY-MM-DD HH:MM | 简短主题**：一句话结论（区分工程完成与质量验收）→ [实验](../notes/experiments/<module>/YYYY-MM-DD-xxx.md)
- [-] **YYYY-MM-DD HH:MM | 简短主题**：放弃或未通过原因 → [归档](../notes/rejected/<module>/YYYY-MM-DD-xxx.md)
