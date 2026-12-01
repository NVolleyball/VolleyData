---
module: data_prep
date: 2026-12-01
tier: minor
task: official-match-alignment.md
---

# 两场 VNL 官方数据与本地录像的比分对应、三时间轴映射与可视化审阅

## 2026-12-01 人类验收与归档说明（最新，优先于下文）

本实验已通过人类视觉验收（`review/approval.json` 标记 `approved`）：质量高、无明显错漏，可作为后续更廉价/纯程序化对齐方案的 GT 参考。原 `experiments/20261201_data_prep_vis_mapping/` 已归档至 `/share/XiaoYiFei/volley_data/Archived/eval/20261201_data_prep_vis_mapping/`，且 `experiments/20261201_review_tools_ssh/reports.json` 中 `vis-mapping-alignment` 已同步指向归档目录。

## 2026-12-01 路线收束说明

用户查看 `temporal_events` 中 `volleyball_analytics` 在两场完整转播录像上的输出后确认效果不合格，决定不再继续以开源时间事件模型辅助本次对齐，改为直接完成本模块基于独立比分牌读取、视觉发球锚点与局部多触球核验的官方数据映射，并接入 `review_tools/` SSH 多媒体审阅流程供人工检视。

## 目的、冻结协议与输入来源

本实验位于运行目录 `experiments/20261201_data_prep_vis_mapping/`（待人类审阅后再归档，不提前删除），复用共享原始官方 VIS 响应与本地两场完整比赛录像：

- 共享官方数据：`/share/XiaoYiFei/volley_data/shared_assets/official_vis/two_matches_20261201/{raw,derived}`（16121 女排美国—日本 180 回合 / 1332 动作；18949 男排日本—加拿大 143 回合 / 773 动作）。
- 共享原视频：通过实验目录内相对符号链接 `videos/16121.mp4`、`videos/18949.mp4` 复用 `/share/XiaoYiFei/volley_data/shared_assets/match_videos/byebyeace_20261201/` 原文件，不转码、不裁剪。
- 评测协议（禁止混拼口径）：
  - **冻结基线 `vis_mapping_v1`**（`protocol.json`、`mapping/results.json`）：关键帧独立读取队名/局数/比分，按单调比分序列关联官方回合；仅使用计分变化夹帧宽度 `<= 10.1` 秒的区间，按 `rally % 5 == 0` 留出测试，`last_action` 与 `rally_end` 两条时钟分别拟合 `constant / affine / per_set_constant`。
  - **审阅与锚点扩展 `vis_mapping_audit_v1`**（`protocol_extensions.json`）：在**不改写冻结 `vis_mapping_v1` 任何分数**的前提下，新增比分缺口与被拒帧核查、`serve_anchor_v1`（21 个代表回合发球 0.1s 细窗视觉锚点，每局首末拟合、中间留出，14 train / 7 test，仅当训练中点 MAE 改善 > 0.5 秒才选分局模型）、`local_contact_v1`（5 个代表性多触球回合的相对触球时间核验，纯诊断、不外推全场）以及全体有效计分区间的分局残差诊断。
- 脚本入口（均已统一归入 `data_prep/runtime/`，并清理原位于 `temporal_events/runtime/` 的未跟踪比分牌脚本）：`scoreboard_probe.py`、`read_scoreboard.py`、`align_vis_scoreboard.py`、`sample_alignment_windows.py`、`complete_vis_mapping.py`、`alignment_review.{html,css,js}`、`validate_vis_mapping.py`、`test_alignment_review.cjs`。

## 1. 独立比分对应与缺口/拒帧核查

### 冻结 `vis_mapping_v1` 计分变化映射结果（留出测试集 `rally % 5 == 0`）

| 比赛 | 观察覆盖（自动） | 可用计分变化区间（train/test） | 时钟 / 模型 | 偏移参数（秒） | 留出集区间距离 MAE（秒） | 留出集中点误差中位数 / p90（秒） | 区间命中率 |
|---|---:|---:|---|---:|---:|---:|---:|
| 16121 女排美国—日本 | 177 / 180 | 152（121 / 31） | `rally_end / constant` | `+570.50` | `0.077` | `1.03 / 2.53` | `87.1%` |
| 16121 女排美国—日本 | 177 / 180 | 152（121 / 31） | `rally_end / affine` | `0.99994·t + 570.92` | `0.061` | `1.04 / 2.55` | `87.1%` |
| 16121 女排美国—日本 | 177 / 180 | 152（121 / 31） | `last_action / constant` | `+622.79` | `0.279` | `1.14 / 3.82` | `77.4%` |
| 16121 女排美国—日本 | 177 / 180 | 152（121 / 31） | `last_action / per_set` | `622.90 / 623.22 / 622.85 / 622.04` | `0.272` | `1.14 / 3.88` | `80.6%` |
| 18949 男排日本—加拿大 | 138 / 143 | 112（89 / 23） | `rally_end / constant` | `+599.77` | `0.025` | `0.94 / 2.24` | `95.7%` |
| 18949 男排日本—加拿大 | 138 / 143 | 112（89 / 23） | `rally_end / affine` | `0.99997·t + 599.82` | `0.025` | `0.95 / 2.28` | `95.7%` |
| 18949 男排日本—加拿大 | 138 / 143 | 112（89 / 23） | `last_action / constant` | `+666.96` | `0.622` | `2.50 / 5.32` | `56.5%` |
| 18949 男排日本—加拿大 | 138 / 143 | 112（89 / 23） | `last_action / per_set` | `666.56 / 666.16 / 668.81` | `0.361` | `1.55 / 3.77` | `69.6%` |

> 注：以上衡量的是官方时钟到“画面比分牌跳变区间”的对应误差，**不是**球触球或死球精确帧误差；关键帧间隔约 5 秒，中点误差包含区间半宽贡献。

### 未观测回合补查与全部 102 条被拒帧归因

- **全部 8 个未观测回合补查通过（无录像缺帧证据）**：
  - 16121 缺失的 3 个回合（#48、#94、#180）与 18949 局末 3 个回合（#50、#93、#143）均为局末终局比分短显示后收起，被约 5 秒关键帧间隔漏拍或叠加收起动画；局部密抽均找到确切比分变化前后帧（`mapping/gap_audit.json`）。
  - 18949 局内 2 个缺失回合（#62、#116）均能在录像中看到对应比分变化（`2923–2924s` 与 `5159–5160s`），漏读原因是转播发球指示图标改变了队名区域版式，导致固定模板拒绝。
- **全部 102 条被拒帧分类（16121 2 帧 + 18949 100 帧，`mapping/rejected_frame_audit.json`、`mapping/anomalies.json`）**：
  - `team_layout_serve_icon`：91 帧（发球标记导致队名区域模板偏移）；
  - `graphic_animation_or_wipe`：8 帧（比分牌切换/收起动画）；
  - `visible_score_correction`：2 帧（18949 第 73 回合 `3241–3274s`，转播画面先短暂显示 `13–10`，经回放与裁判过程后改判为官方最终比分 `12–11`；该处官方 `other_events` 为空，不臆断挑战类型，旧单调拒帧原样保留）；
  - `digit_template_uncertain`：1 帧。

## 2. 双时钟偏移诊断：查明男排第 3 局跳变来源

按 `mapping/clock_diagnostics.json` 统计两场全部有效计分变化区间的分局中位数偏移（视频计分变化中点 − 官方时间）：

| 比赛 | 局次（n） | `rally_end` 偏移中位数 `[p10, p90]` | `last_action` 偏移中位数 `[p10, p90]` | 官方两时钟内部差 `RallyEnd − LastAction` 中位数 |
|---|---:|---:|---:|---:|
| 16121 女排 | Set 1（41） | `570.43s [568.46, 573.38]` | `622.69s [620.66, 626.78]` | `52.59s` |
| 16121 女排 | Set 2（37） | `570.97s [568.95, 572.69]` | `623.11s [620.54, 624.82]` | `52.28s` |
| 16121 女排 | Set 3（38） | `570.47s [568.70, 573.05]` | `622.85s [620.94, 625.80]` | `52.20s` |
| 16121 女排 | Set 4（36） | `570.13s [567.96, 571.66]` | `622.14s [620.30, 624.71]` | `52.11s` |
| 18949 男排 | Set 1（40） | `599.93s [597.65, 602.27]` | `666.46s [663.55, 669.99]` | `66.39s` |
| 18949 男排 | Set 2（32） | `600.03s [597.81, 601.79]` | `666.36s [663.70, 668.92]` | `66.18s` |
| 18949 男排 | Set 3（40） | `599.70s [597.18, 602.06]` | `670.11s [666.26, 673.21]` | `69.67s` |

**核心结论**：男排 18949 第 3 局 `rally_end` 对视频计分板仍稳定在 `599.70s`（相对第 2 局仅变动 `-0.33s`），而 `last_action` 偏移骤增 `+3.75s`，同时官方数据内部 `RallyEnd − LastAction` 也同步增加了 `+3.49s`。这说明先导阶段观察到的男排第 3 局数秒偏移变化源于**官方 Action 时钟相对 Rally 时钟的局间漂移/重置**，而非该处录像存在整段删节；同时也证明两条官方时钟必须严格分开建模，不能共用偏移。

## 3. 发球视觉锚点精修与局部多触球核验

### 21 个代表回合发球锚点（`serve_anchor_v1`，`contact_visual_audit_2` 修订版）

对 7 局首/中/末共 21 个代表回合做 0.1 秒级局部抽帧视觉夹帧（并经二次连续球路与挥臂复核修订 9 处区间，修订轨迹记于 `mapping/annotation_revision.json`；旧版 `*_superseded_pre_contact_audit.json` 仅保留作追溯，不作现态分数）。按训练规则（每局首末拟合，中间留出，仅训练中点 MAE 改善 > 0.5 秒才启用分局模型）：

| 比赛 | 选定模型（训练规则） | 偏移参数（秒） | 留出集（n） | 留出集区间距离 MAE | 留出集中点绝对误差中位数 / p90 | 同口径 `rally_start / constant` 留出中位数 |
|---|---|---|---:|---:|---:|---:|
| 16121 女排 | `first_action / constant` | `+620.865` | 4 | `0.158s` | `0.250s / 0.356s` | `1.322s` |
| 18949 男排 | `first_action / per_set_constant` | Set 1 `+666.36` / Set 2 `+665.33` / Set 3 `+669.03` | 3 | `0.547s` | `0.620s / 0.948s` | `1.061s` |

- 男排 18949 启用分局模型后，训练中点 MAE 由 `1.58s` 降至 `0.43s`（留出中点误差中位数由 `1.45s` 降至 `0.62s`），第 3 局发球偏移较第 2 局增加 `+3.70s`，与计分板双时钟诊断完全吻合。
- 发球锚点上 `first_action` 明显优于 `rally_start`；但 `RallyEnd` 在计分变化时刻上比 `last_action` 更稳。因此最终输出 `mapping/{16121,18949}_aligned_rallies.json` 对每个回合与每条动作**分列保留三条时间轴**（视频 PTS 视觉锚点/比分变化区间、官方 Rally 起止映射、官方 Action 映射）。

### 局部多触球诊断（`local_contact_v1`，5 个代表回合，34 条动作）

选定 16121 回合 #1/#49、18949 回合 #1/#35/#94 共 5 个回合核查“官方 Action 相对首动作时间差 − 视觉触球相对视觉发球时间差”（`mapping/contact_results.json`）：

- 有效清晰的非发球动作共 **21 条**：相对差值中位数 **`+2.30s`**（`p10 = -0.20s`，`p90 = +3.70s`），绝对误差中位数 `2.30s`（`p90 = 3.70s`）。正值表示官方统计录入时间普遍**晚于**实际视觉触球约 2–3 秒。
- 其余 8 条非发球动作因视觉/记录边界保留为排除项（`attempt_uncertain` 3 条、`occluded_block` 2 条、`no_visible_contact` 1 条、`association_uncertain` 1 条、`identity_uncertain` 1 条），绝不静默删改。
- **18949 第 35 回合阵容告警核查**：按原始 `summary.json` 确认告警对应第 2 条动作（官方记录为一传 `Yamauchi #6`，`NoPlayer=146409`，不在该回合六人 `lineup`）；画面中为白衣自由人接发，具体球衣号待人工在审阅页复核；已纠正此前中途摘要将告警误指到第 4 条进攻（`Miyaura #4`）的笔误（见 `mapping/annotation_revision.json`）。

**可用性边界**：官方 Action 映射可为下游提供秒级（发球约亚秒级、后续触球约 ±3–4 秒窗）检索与弱标签索引，**不能**直接充当逐帧物理触球真值或有效球视觉起止真值；5 个诊断回合结果不能外推全场精度。

## 4. 交互式可视化审阅交付与验证边界

- **审阅目录**：`experiments/20261201_data_prep_vis_mapping/review/index.html`（配合 `alignment-review.{css,js}`、`review-client.js`、`data.json`、`evidence/` 及待审阅 `approval.json`）。
- **页面功能**：
  1. 两场原视频流式播放与一键跳转（跳转至预测发球、视觉锚点、比分变化区间及单条动作，支持播放时按 `currentTime` 实时同步高亮当前对齐的官方比分、回合与动作列表）；
  2. 原生 SVG 残差/偏移趋势图（对比 `rally_end` 与 `last_action`、标出局界与留出点）与评测指标表；
  3. 21 个发球锚点、5 个多触球回合、8 个比分缺口及被拒帧/改判/阵容告警的懒加载视觉证据画廊；
  4. 接入 `review_tools/client.js`（`VolleyReview.load/save`），审批写入受限路径 `review/approval.json`（当前保持 `status: "pending"`、`human_approved: false`）。
- **SSH 共用审阅入口**（已注册到 `experiments/20261201_review_tools_ssh/reports.json`，报告 ID `vis-mapping-alignment`，保留已有 `broadcast-status` 与 `author-examples`）：
  - 本机转发：`ssh -N -T -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -L 127.0.0.1:18765:127.0.0.1:18765 a6000_8_v1_xyf`
  - 入口地址：`http://127.0.0.1:18765/r/vis-mapping-alignment/review/index.html`
- **服务端已验证 vs 用户未验收**：
  - 已通过 `data_prep/runtime/validate_vis_mapping.py` 自动化核验（结果见 `experiments/20261201_data_prep_vis_mapping/validation.json`）：两场 180/143 回合与 1332/773 动作字段完整一致，正式服务 HTTP 页面、60 + 174 张相对图片、两场视频头/中/尾 Range 请求均通过；在隔离临时目录 `/data1/XiaoYiFei/myTmp/20261201_vis_mapping_review_test` 启动独立端口服务并用真实 Chrome（Playwright）验证播放跳转、保存后刷新恢复（`savedAndReloaded: true`）、保存失败保留编辑（`failedSaveRetainsEdits: true`）与移动端无溢出（`mobileNoOverflow: true`、`errors: []`），且正式 `approval.json` 与基线文件字节未变。
  - **尚未完成用户本机浏览器验收与人工对齐质量通过**；待用户审阅并在页面保存正式审批后，再决定归档至 `/share/XiaoYiFei/volley_data/Archived/eval/`。
