---
status: active
updated: 2026-12-03 11:32
---

# VNL 官方赛事数据获取与录像对齐

## 当前状态

- **目标**：验证 VNL 官方 VIS 数据与比赛录像的对齐精度，并在此基础上推进低成本、纯程序化的官方数据自动对齐方案。
- **当前阶段**：通用纯程序化 VNL 对齐管线已完成实现、四场双层验证（回归 `323/323`、跨场盲测 `348/349`）并**通过人类视觉验收**，原提案已迁移至 [implemented](../notes/implemented/data_prep/2026-12-01-programmatic-vis-alignment.md)，实验已冷归档 → [四场验证实验记录](../notes/experiments/data_prep/2026-12-03-programmatic-vis-alignment.md)。
- **运行中实验**：无；最新已验收实验归档于 `${VOLLEY_DATA_ROOT}/Archived/eval/20261203_data_prep_programmatic_vis_align/`（审阅入口 `http://127.0.0.1:18765/r/programmatic-vis-alignment/review/index.html`，`approval.json` 已标记 `approved`）；先导归档位于 `${VOLLEY_DATA_ROOT}/Archived/eval/20261201_data_prep_vis_mapping/`。
- **待人类决策**：无。
- **下一步**：下游切小分采用非对称前导窗口（`[预测发球 - 5~6s, 跳分 + 1s]`）规避预测发球系统性偏晚（1–2.5 s）；待后续与其他模块（球/人体/哨声/主镜头）联动时，基于预留的 `AuxiliarySignal` 接口补齐精确发球起止精修与单帧动画复核降噪，或按需扩展新赛事版式。

## 推进脉络

> 严格按 `YYYY-MM-DD HH:MM` 时间倒序排列。

- [x] **2026-12-03 11:32 | 四场通用纯程序化对齐人类验收通过并归档收尾**：补齐审阅页实时官方事件联调与逐分/逐动作跳转（默认提前量调至 4 s）；用户确认纯比分牌小分分割整体效果符合预期并批准通过，`approval.json` 标记 `approved`，实验归档并更新 SSH 映射，提案迁至 `implemented/`；明确记录“预测发球因末动作→跳分延迟系统性偏晚 1–2.5 s”及“单帧动画复核提醒偏保守”两项后续演进项 → [四场验证实验记录](../notes/experiments/data_prep/2026-12-03-programmatic-vis-alignment.md) / [已实施规格](../notes/implemented/data_prep/2026-12-01-programmatic-vis-alignment.md)。
- [x] **2026-12-03 10:05 | 通用纯程序化对齐管线实现与四场双层验证交付待审**：调度 Codex（`gpt-6.2-astra / high`）落地通用管线 `data_prep/runtime/programmatic_vis_align.py` 及 VNL 底部版式配置，7 项单测通过；开发回归覆盖率由 315/323 提至 323/323（319/319 GT 区间相交、8/8 旧缺口自动找回、自动检出 18949 #73 改判与第 3 局 Action 时钟偏移、零视觉锚点 ±5s 覆盖 21/21 发球与 21/21 清晰非发球动作）；新增 2 场盲测（16146 意大利—古巴、16058 克罗地亚—美国）零调参覆盖 348/349 并检出 16058 #57 疑似改判；4 场 SSH 审阅页已完成服务端与隔离 Chrome 校验 → [验证实验记录](../notes/experiments/data_prep/2026-12-03-programmatic-vis-alignment.md)。
- [x] **2026-12-01 23:55 | 纯程序化 VIS 对齐方案落盘提案**：汇总程序化对齐可行性讨论（官方逐分骨架、粗扫+密扫、全序列匹配、双时钟分离拟合与局部辅助接口），落盘提案（现已实施并迁至 `implemented/`）→ [已实施规格](../notes/implemented/data_prep/2026-12-01-programmatic-vis-alignment.md)。
- [x] **2026-12-01 21:00 | 两场对齐人类验收通过并归档**：用户确认两场对齐与可视化质量高、无明显错漏，可作后续低成本方案参考；`approval.json` 标记 `approved`，实验目录归档并更新 HTTP 映射 → [对齐实验记录](../notes/experiments/data_prep/2026-12-01-vis-mapping-alignment.md)。
- [x] **2026-12-01 20:43 | 完成三时间轴对齐与 SSH 可视化交付**：确认不依赖 `volleyball_analytics` 辅助，补齐 8 个未观测回合与 102 条拒帧归因（含 18949 #73 改判），证实男排第 3 局 +3.7 s 偏移来自官方双时钟内部差；完成 21 回合发球锚点与 5 回合多触球诊断（官方非发球动作中位滞后 2.30 s）→ [对齐实验记录](../notes/experiments/data_prep/2026-12-01-vis-mapping-alignment.md)。
- [x] **2026-12-01 14:38 | 两场 VIS 获取与身份/局间先导核验**：确认两场官方 VIS ID 与完整 XML，核验比分板同场身份与 5 处局间保留情况，发现男排局间存在秒级时钟变化 → [先导记录](../notes/experiments/data_prep/2026-12-01-official-match-alignment.md)。
