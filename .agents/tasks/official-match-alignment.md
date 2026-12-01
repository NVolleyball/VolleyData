---
status: active
updated: 2026-12-01 23:55
---

# VNL 官方赛事数据获取与录像对齐

## 当前状态

- **目标**：验证 VNL 官方 VIS 数据与比赛录像的对齐精度，并在此基础上推进低成本、纯程序化的官方数据自动对齐方案。
- **当前阶段**：两场先导对齐（16121 女排、18949 男排）已通过人类验收并归档；纯程序化对齐思路已落盘为提案，暂缓动工，待后续结合其他模块进展统筹讨论 → [纯程序化对齐提案](../notes/proposed/data_prep/2026-12-01-programmatic-vis-alignment.md)。
- **运行中实验**：无；已验收实验归档于 `/share/XiaoYiFei/volley_data/Archived/eval/20261201_data_prep_vis_mapping/`（审阅入口 `http://127.0.0.1:18765/r/vis-mapping-alignment/review/index.html`）。
- **待人类决策**：无（已按用户指示先落 `proposed`，后续由用户主动发起讨论决定推进方式）。
- **下一步**：待用户启动讨论，确定首版纯程序化比分牌对齐器及跨模块辅助信号（如哨声、镜头/球活动等）的集成方案。

## 推进脉络

> 严格按 `YYYY-MM-DD HH:MM` 时间倒序排列。

- [ ] **2026-12-01 23:55 | 纯程序化 VIS 对齐方案落盘提案**：汇总程序化对齐可行性讨论（官方逐分骨架、粗扫+密扫、全序列匹配、双时钟分离拟合与局部辅助接口），落盘 `proposed` 待后续结合其他模块统筹讨论 → [提案](../notes/proposed/data_prep/2026-12-01-programmatic-vis-alignment.md)。
- [x] **2026-12-01 21:00 | 两场对齐人类验收通过并归档**：用户确认两场对齐与可视化质量高、无明显错漏，可作后续低成本方案参考；`approval.json` 标记 `approved`，实验目录归档并更新 HTTP 映射 → [对齐实验记录](../notes/experiments/data_prep/2026-12-01-vis-mapping-alignment.md)。
- [x] **2026-12-01 20:43 | 完成三时间轴对齐与 SSH 可视化交付**：确认不依赖 `volleyball_analytics` 辅助，补齐 8 个未观测回合与 102 条拒帧归因（含 18949 #73 改判），证实男排第 3 局 +3.7 s 偏移来自官方双时钟内部差；完成 21 回合发球锚点与 5 回合多触球诊断（官方非发球动作中位滞后 2.30 s）→ [对齐实验记录](../notes/experiments/data_prep/2026-12-01-vis-mapping-alignment.md)。
- [x] **2026-12-01 14:38 | 两场 VIS 获取与身份/局间先导核验**：确认两场官方 VIS ID 与完整 XML，核验比分板同场身份与 5 处局间保留情况，发现男排局间存在秒级时钟变化 → [先导记录](../notes/experiments/data_prep/2026-12-01-official-match-alignment.md)。
