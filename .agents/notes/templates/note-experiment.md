---
module: <module_name>
date: YYYY-MM-DD
tier: minor
task: <task-name.md>
---

# <实验主题>

## 目的与范围

- 要验证的核心假设或对比问题：
- 关联方案 / 协议：

## 实验设置与冻结来源

- **代码与入口**：`<module>/...`（注明是否冻结快照及关键参数）
- **数据与评测口径**：（若是正式对比，注明遵循的评测协议版本）
- **资源与运行条件**：GPU / 并行度 / 预算或时长

## 结果摘要

| 方法 / 条件 | 核心指标 1 | 核心指标 2 | 有效样本数 | 备注 |
|---|---:|---:|---:|---|
| Baseline | | | | |
| Candidate | | | | |

## 失败案例、限制与诚实边界

- 明确列出失败或异常样本及保留现场路径；
- 区分“流程跑通/交付完成”与“质量验收通过”，说明不可外推的边界。

## 结论与下一步

- 一到三条可执行的明确结论，并同步回填对应 `.agents/tasks/<task>.md`。

## 数据、审阅与归档路径

- **归档路径**：`/share/XiaoYiFei/volley_data/Archived/eval/<YYYYMMDD>_<module>_<topic>/`
- **人类审阅入口**：`<归档路径>/review/index.html`（或对照 PDF / `approval.json`）
