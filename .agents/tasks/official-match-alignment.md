---
status: active
updated: 2026-12-03 15:30
---

# VNL 官方赛事数据获取与录像对齐

## 当前状态

- **目标**：验证 VNL 官方 VIS 数据与比赛录像的对齐精度，并形成低成本、纯程序化的官方数据自动对齐与小分切分能力。
- **当前阶段**：通用纯程序化 VNL 对齐及轻量主镜头起点精修均已完成实现、四场双层验证（回归 `323/323`、盲测 `348/349`、21 个发球真值点新起点覆盖 `21/21`）并**通过人类视觉验收**；单帧瞬态复核降噪已合入，发球前窄窗哨声已证实不适合全自动消偏并止损。全部实验已冷归档 → [起点精修与降噪实验记录](../notes/experiments/data_prep/2026-12-03-rally-start-refinement.md) / [四场基础验证记录](../notes/experiments/data_prep/2026-12-03-programmatic-vis-alignment.md) / [已实施规格](../notes/implemented/data_prep/2026-12-01-programmatic-vis-alignment.md)。
- **运行中实验**：无；最新已验收归档位于 `${VOLLEY_DATA_ROOT}/Archived/eval/20261203_data_prep_rally_start_refinement/`（审阅入口 `http://127.0.0.1:18765/r/rally-start-refinement/review/index.html`，`approval.json` 已标记 `approved`）；历史归档分别位于 `20261203_data_prep_programmatic_vis_align/` 与 `20261201_data_prep_vis_mapping/`。
- **待人类决策**：本轮轻量起点精修已验收收口，待确认是否直接将本任务标记 `done` 移入 `_archived/`，或保留继续验证第 5 场录像（2024 挑战者杯）跨赛事版式迁移。
- **下一步**：当前阶段已达纯比分牌+镜头切入的能力上限；**回合结束死球帧与中间各触球事件的帧级精修**按预期留待后续与下游球轨迹/人体姿态模块联动时解决。

## 推进脉络

> 严格按 `YYYY-MM-DD HH:MM` 时间倒序排列。

- [x] **2026-12-03 15:30 | 主广角镜头起点精修、单帧复核降噪与窄窗哨声探真验收通过并归档**：不依赖球/人检测模型，落地纯 CPU 主镜头切入精修 `vis_camera.py` 与保守单帧动画降噪；四场自动学出主镜头模板均准确对准球场，21 个发球真值点新起点覆盖从 `2/21` 提至 `21/21`（中位提前 `1.80 s`），复核队列由 37 降至 34 且真实改判/缺口零漏杀；同步完成窄窗哨声探真并证实其不适合作全自动发球消偏，不接入主流程。用户本机抽查确认发球起点准确（`16121 #20/#22` 晚切为转播回放/特写自身特性），确认回合结尾与中间事件帧级定位留待下游人球联动；实验已冷归档并更新审阅注册表 → [起点精修实验记录](../notes/experiments/data_prep/2026-12-03-rally-start-refinement.md)。
- [x] **2026-12-03 11:32 | 四场通用纯程序化对齐人类验收通过并归档收尾**：补齐审阅页实时官方事件联调与逐分/逐动作跳转（默认提前量调至 4 s）；用户确认纯比分牌小分分割整体效果符合预期并批准通过，`approval.json` 标记 `approved`，实验归档并更新 SSH 映射，提案迁至 `implemented/`；明确记录“预测发球因末动作→跳分延迟系统性偏晚 1–2.5 s”及“单帧动画复核提醒偏保守”两项后续演进项 → [四场验证实验记录](../notes/experiments/data_prep/2026-12-03-programmatic-vis-alignment.md) / [已实施规格](../notes/implemented/data_prep/2026-12-01-programmatic-vis-alignment.md)。
- [x] **2026-12-03 10:05 | 通用纯程序化对齐管线实现与四场双层验证交付待审**：调度 Codex（`gpt-6.2-astra / high`）落地通用管线 `data_prep/runtime/programmatic_vis_align.py` 及 VNL 底部版式配置，7 项单测通过；开发回归覆盖率由 315/323 提至 323/323（319/319 GT 区间相交、8/8 旧缺口自动找回、自动检出 18949 #73 改判与第 3 局 Action 时钟偏移、零视觉锚点 ±5s 覆盖 21/21 发球与 21/21 清晰非发球动作）；新增 2 场盲测（16146 意大利—古巴、16058 克罗地亚—美国）零调参覆盖 348/349 并检出 16058 #57 疑似改判；4 场 SSH 审阅页已完成服务端与隔离 Chrome 校验 → [验证实验记录](../notes/experiments/data_prep/2026-12-03-programmatic-vis-alignment.md)。
- [x] **2026-12-01 23:55 | 纯程序化 VIS 对齐方案落盘提案**：汇总程序化对齐可行性讨论（官方逐分骨架、粗扫+密扫、全序列匹配、双时钟分离拟合与局部辅助接口），落盘提案（现已实施并迁至 `implemented/`）→ [已实施规格](../notes/implemented/data_prep/2026-12-01-programmatic-vis-alignment.md)。
- [x] **2026-12-01 21:00 | 两场对齐人类验收通过并归档**：用户确认两场对齐与可视化质量高、无明显错漏，可作后续低成本方案参考；`approval.json` 标记 `approved`，实验目录归档并更新 HTTP 映射 → [对齐实验记录](../notes/experiments/data_prep/2026-12-01-vis-mapping-alignment.md)。
- [x] **2026-12-01 20:43 | 完成三时间轴对齐与 SSH 可视化交付**：确认不依赖 `volleyball_analytics` 辅助，补齐 8 个未观测回合与 102 条拒帧归因（含 18949 #73 改判），证实男排第 3 局 +3.7 s 偏移来自官方双时钟内部差；完成 21 回合发球锚点与 5 回合多触球诊断（官方非发球动作中位滞后 2.30 s）→ [对齐实验记录](../notes/experiments/data_prep/2026-12-01-vis-mapping-alignment.md)。
- [x] **2026-12-01 14:38 | 两场 VIS 获取与身份/局间先导核验**：确认两场官方 VIS ID 与完整 XML，核验比分板同场身份与 5 处局间保留情况，发现男排局间存在秒级时钟变化 → [先导记录](../notes/experiments/data_prep/2026-12-01-official-match-alignment.md)。
