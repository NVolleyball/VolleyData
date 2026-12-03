---
status: active
updated: 2026-12-03 21:14
---

# 外部相关工作与开源项目调研台账

## 当前状态

- **目标**：统一收录并持续评估排球视频分析、球场几何、球路追踪、姿态与动作分析相关的外部开源项目与学术工作，明确其对 VolleyData 各模块的参考价值与验证优先级，避免重复调研或整套盲目引入。
- **当前阶段**：已建立跨模块统一评估台账，并完成首条项目 `DL-Volleyball-Analysis/volleyball-analysis`（含上游 `asigatchov/vball-net`、`fast-volleyball-tracking-inference`）的**球检测专项源码静态审计**——实锤 `VballNet`/`RAVEL-VB` 开源权重在转播域远逊于官方 WASB 且对方微调 WASB 权重未公开下载，已将 `VballNet` 权重直移 VNL 降级，改为保留其开源的 `train_wasb.py` 微调配方、`ball_track.py` 固定误检过滤思路，以及待审计的自动球场标定与审阅交互 → [外部工作调研台账](../notes/proposed/2026-12-03-external-work-watchlist.md)。
- **运行中实验**：无。
- **待人类决策**：无（后续收集到新项目时按统一格式持续追加，或按需授权专项源码审计/对照实测）。
- **下一步**：持续收录后续发现的相关开源项目与论文工作；当 `ball_interaction` 恢复推进 2D 球检测补强时参考 `train_wasb.py` 做 VNL 域内微调，或当 `game_state` 启动跨场自动标定时定点审计其球场注册源码。

## 推进脉络

> 严格按 `YYYY-MM-DD HH:MM` **时间倒序**排列；只写一行结论与 `notes/` 链接，不复述正文，不新增其他 `##` 小节。

- [x] **2026-12-03 21:14 | 完成 W-01 球检测源码静态审计并纠偏优先级**：克隆核查 `volleyball-analysis` 与 `asigatchov` 两上游仓及 `v0.1.0` Release，确认对方微调 WASB 权重（`wasb_gym`/`wasb_mixed`）未公开下载，且其 5.4 万帧转播评测显示 `VballNet V4c`（F1 `0.394`）/`RAVEL-VB-011`（`0.441`）远低于官方 WASB（`0.942`）；下调 `VballNet` 直移 VNL 优先级，改保留 MIT 协议的 `train_wasb.py` 微调配方与 `ball_track.py` 后处理思路 → [外部工作调研台账](../notes/proposed/2026-12-03-external-work-watchlist.md)
- [x] **2026-12-03 19:26 | 建立统一台账并初筛 `DL-Volleyball-Analysis/volleyball-analysis`**：完成基于公开仓库资料的首轮评估；定位偏固定端线机位端到端 Web 应用，不替代现有 VNL 视觉底座，初步列出球检测、自动球场注册与阶段缓存/审阅交互三项线索 → [外部工作调研台账](../notes/proposed/2026-12-03-external-work-watchlist.md)
