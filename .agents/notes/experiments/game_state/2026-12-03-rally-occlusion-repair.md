---
module: game_state
date: 2026-12-03
tier: minor
task: vnl-court-jump-validation.md
---

# 整分全员网前遮挡止血与离线身份纠错四方案对照（v2 → v2.1）

> **2026-12-03 12:50 人类审阅验收与冷归档**：用户审阅 v2.1 后确认除网前身份混乱外其余问题已基本解决（2D 俯视图已无乱飘，认可 **`L1` 止血与质量门控底座**，正式 `approval.json` 记为 `approved_with_known_limits`）；同时指出男排 **80 号接应拦网前后编号仍不一致**，并**明确否决球衣号 OCR/JNR 路线**（拦网站位、扣球等最关键网前技术瞬间看不到球衣号，无继续探索意义）。v2（`superseded`）与 v2.1 均已冷归档至 `${VOLLEY_DATA_ROOT}/Archived/eval/`，本地 `experiments/` 已清理，HTTP 注册已同步指向归档目录并验证可达。

## 1. 实验问题与协议口径

针对整分全员 v1 在男排 `18949_r143` 暴露的网前高重叠串人（`D8/D11`、`D8/D9`）、3 帧短缺口切断起落扫描与错配端点放行问题，在同一两段 VNL 主镜头（女排 `16121_r001` 177 帧、男排 `18949_r143` 254 帧；不扩大样本数、推理不读人工标注）上开展两轮受控四方案对照（`B0` 原 v1 基线、`L1` 止血与硬门控底座、`L2A` 离线切纯 + OSNet/球场全局重连、`L2B` L2A + 三分区外观/球场速度外推及球衣裁片诊断）：

- **首轮协议 `vnl_rally_tracking_v2`**（保留于 `experiments/20261203_game_state_rally_occlusion_repair/`，HTTP id `vnl-rally-occlusion-repair`）：工程验证通过，但暴露两项明确缺陷——① 硬接地接触门槛（`contact_mean_min=0.35 / peak=0.55 / frame=0.30`）过严，误杀女排 `D2`、男排 `D3` 两个原参考事件（`reference-regression.json` 记 `failed`）；② `connect_global` 把时间上可串联的同一人后续纯段当成歧义竞争者，造成男排 185 条误判歧义拒绝、男排已知槽位跌至 3/12、女排永久退化至 9/12。
- **升级协议 `vnl_rally_tracking_v2_1`**（位于 `experiments/20261203_game_state_rally_occlusion_repair_v2/`，HTTP id `vnl-rally-occlusion-repair-v2`，代码提交 `cc74419`）：不覆盖首轮，升级协议修复上述算法根因——① 歧义仅比较时间上互斥的真实同时段候选（`unmatched_cost` 仅作绝对代价上限）+ 聚焦同侧高重叠 + 最早合格纯段作种子；② 柔化广播接触门槛并新增**起落高度基线对称性（Landing Return）**与**事件内连续同侧高重叠风险**门控；③ 球衣裁片引入 ViTPose 肩髋关键点居中裁切与朝向代理过滤。

## 2. 资产复用与本机环境实况

- **复用高成本资产**（未重跑 WHAM / YOLOX / Deep-EIoU）：
  - 标定与原片/MOT：`${VOLLEY_DATA_ROOT}/Archived/eval/20261201_game_state_court_jump`
  - WHAM-MOT 人体与关键点：`${VOLLEY_DATA_ROOT}/Archived/eval/20261202_pose_motion_wham_mot`
  - 接触概率与自动脚点基线：`${VOLLEY_DATA_ROOT}/Archived/eval/20261202_game_state_auto_grounding`
  - 整分全员 v1 基线：`${VOLLEY_DATA_ROOT}/Archived/eval/20261202_game_state_rally_tracking`
  - SportsMOT ReID 模型：`${VOLLEY_DATA_ROOT}/shared_assets/volley3d/models/deep_eiou_sports_osnet.pth.tar-60`（两片共缓存 **5,069 个主镜头观测框**的 512-D OSNet 与三分区特征）
- **本机 OCR 探测结论**：`core` / `wham` / `base` / 系统 Python 均无可用离线 OCR 包，PATH 无 `tesseract`；遵循不乱装重框架原则，未生成自动球衣号识别，`L2B` 实际落地为“头肩/上身/下身三分区外观 + 球场双向速度外推 + 球衣可读性诊断”。

## 3. 两轮量化对照结果（v2 → v2.1）

> “有位置人帧”统计固定 12 个身份名额（女排分母 2,124、男排分母 3,048）；**覆盖率不是身份准确率**。U 链为遮挡后未确认身份链，单独列示不混入名额覆盖。

| 视频 / 方案 | 有位置人帧 (v2 → v2.1) | 同时有 12 框帧数 (v2 → v2.1) | U 链数 (v2 → v2.1) | 连接数 / 歧义拒绝 (v2 → v2.1) |
|---|---:|---:|---:|---:|
| 女排 `B0` | 2124 → 2124 | 171 → 171 | 0 → 0 | 0/0 → 0/0 |
| 女排 `L1` | 1794 → **1890** | 171 → 171 | 0 → 0 | 0/0 → 0/0 |
| 女排 `L2A` | 1607 → **1752** | 93 → **100** | 5 → **2** | 2/12 → 4/9 |
| 女排 `L2B` | 1623 → **1752** | 100 → 100 | 5 → **2** | 2/10 → 4/7 |
| 男排 `B0` | 2983 → 2983 | 169 → 169 | 0 → 0 | 0/0 → 0/0 |
| 男排 `L1` | 2312 → **2401** | 169 → 169 | 0 → 0 | 0/0 → 0/0 |
| 男排 `L2A` | 1227 → **1569** | 0 → **38** | 22 → **12** | 24/185 → 33/163 |
| 男排 `L2B` | 1211 → **1784** | 0 → **40** | 17 → **7** | 29/64 → 38/38 |

### 三原参考事件与男排异常事件对照

| 事件 | B0 | v2 L1 | v2.1 L1 | v2.1 L2A / L2B |
|---|---|---|---|---|
| 女排 `D2` 网口进攻 (149–175) | 通过 | 低接触拒绝（误杀） | **通过** | 仍拒绝（`D2/D5` 同时间段真实竞争断链，缺落地回落上下文） |
| 男排 `D3` 右侧跳传 (235–252) | 通过 | 低接触拒绝（误杀） | **通过** | **通过** |
| 男排 `D11` 左侧跳传 (141–159) | 通过 | 通过 | **通过** | **通过** |
| 男排 `D9` 串人假跳 (161–180) | 误放行 | 低接触拒绝 | **精准拒绝**（`landing_asymmetry` + 连续 7 帧同侧重叠风险） | 拒绝 |
| 男排 `D8` 偏后事件 (157–168) | 偏后放行 | 低接触拒绝 | 拒绝（落地端遮挡/回落证据不足，真实起落仍未恢复） | 拒绝 |

## 4. 两轮独立视觉子 Agent 抽检结论（非人类最终验收）

由独立视觉检查子 Agent 只读核查两轮各 5 张视觉自检拼图（`review/visual_audit/`），关键视觉实证如下：

1. **v2.1 `L1` 达到稳健止血基线水准**：
   - 女排正常回合彻底消除 v2 过拒，`f145/150/160` 全员 12/12 完整，`R1/D2`（背号 24）仅在 `f168`（`sameIoU=0.51`）与队友叠框时标红拒止，`f180/200` 干净恢复 12/12，参考跳跃 `149–175` 通过；
   - 男排干净压制 `f147/151/160/170/175/285` 网前高重叠错误接地漂移，`D9 161–180` 单调阶跃假跳被高度对称性与连续同侧重叠风险精准拦下。其固有边界为不拆 MOT 身份，故遮挡后串人延续。
2. **`L2A` / `L2B` 暴露纯外观+运动离线重连在同队网前遮挡下的真实天花板**：
   - 曲线直接证实 SportsMOT 通用 OSNet 在男排同队黑衣网前真实互换瞬间，滑动窗口余弦距离全程 `< 0.25`，几乎无区分尖峰；
   - **`L2B` 的 `D8 f168 → D9 f183` 视觉复检结果（局部对、整体错）**：仅就 `U016`（`f160→f185`）而言，该跨 MOT 边确实把靠网起跳球员接回了遮挡后的靠网球员；**但种子槽位 `L2` 绕过了 `U016`，直接连回 `f183+` 已串到 80 号的同 MOT 片段 `D8`（并在 `f310` 跟着 `D8` 二次串到 33 号）**，比 `L2A` 诚实标为 `U021/D8` 更具误导性；
   - **其他跨 MOT 边目检**：`D6 f182 → D5 f187`（L2A/L2B 均有）经背号核对为**明确误连**（将右队 `14 号` 误嫁接到 `6 号`）；`D9 f257 → D2 f262` 因 5 张拼图未含 `f255–265` 过渡帧，标为**缺帧未验证 / 可疑**；
   - 女排 `D2`（24 号）与 `D5` 在 `f168` 叠框切纯后因同时段真实候选竞争，在 `L2A/L2B` 中均永久滞留 `U013/U014`，构成明确回归。
3. **球衣号 OCR/JNR 路线可行性实证与踩坑预警**：
   - 首轮 16 张清晰非重叠球衣裁片中 **62.5%（10/16）肉眼极清晰可读**（含勉强可辨 81.25%），男排串人主角（`80 号`、`33 号`、`14 号`、`7 号`）与女排主要球员（`24/23/1/6/4/11`）笔画锐利，证实**“专用球衣号 JNR/OCR 稀疏锚点 + 轨迹级投票”**是攻克同队网前 ID 交换最具决定性的信号；
   - v2.1 引入关键点躯干居中裁切后，成功消除了男排 `D10` 边缘混入白衣邻人 `18` 号的串号问题（精准露出自身 `7` 号），但同时暴露**水平收紧过窄（18–22 px 宽）会把两位号码截断成一位**（如 `D12` 的 `18` 被切剩 `8`、`D8` 的 `33` 右半截被切），下一阶段接入 JNR/OCR 时须将水平裁切放宽约 30–40%。

## 5. 验证、交互审阅入口与复现

- **自动化工程验证（全部通过）**：单元测试 39 项（`test_rally_occlusion_v21.py` 14 + `test_rally_occlusion_repair.py` 14 + `test_auto_grounding.py` 6 + `test_rally_tracking.py` 5）；真实 Chrome 浏览器测试覆盖两片×四方案切换、96 次名额高亮、U 链选择、快捷跳帧、播放/移动端与隔离副本审批保存/重读/冲突检测（页面异常 0，正式 `review/approval.json` 保持 `pending`）；28 项 HTTP/媒体 Range 检查及 755 帧完整解码通过。
- **HTTP 交互审阅入口（待人类最终验收）**：
  - **推荐重点查看（v2.1）**：http://127.0.0.1:18765/r/vnl-rally-occlusion-repair-v2/review/index.html
  - 首轮历史对照（v2）：http://127.0.0.1:18765/r/vnl-rally-occlusion-repair/review/index.html
  - v2.1 视觉自检拼图（5 张）：
    - 男排网前遮挡对照：http://127.0.0.1:18765/r/vnl-rally-occlusion-repair-v2/review/visual_audit/men_net_occlusion_compare.jpg
    - 男排起落与曲线对照：http://127.0.0.1:18765/r/vnl-rally-occlusion-repair-v2/review/visual_audit/men_jump_curves_compare.jpg
    - 男排碎片重连对照：http://127.0.0.1:18765/r/vnl-rally-occlusion-repair-v2/review/visual_audit/men_fragment_relink_compare.jpg
    - 女排回归检查：http://127.0.0.1:18765/r/vnl-rally-occlusion-repair-v2/review/visual_audit/women_regression_check.jpg
    - 球衣裁片前后对照：http://127.0.0.1:18765/r/vnl-rally-occlusion-repair-v2/review/visual_audit/jersey_crops_audit.jpg
- **归档位置（已清理本地 `experiments/`，HTTP 注册指向归档目录）**：
  - `${VOLLEY_DATA_ROOT}/Archived/eval/20261203_game_state_rally_occlusion_repair/`（v2，`superseded`）
  - `${VOLLEY_DATA_ROOT}/Archived/eval/20261203_game_state_rally_occlusion_repair_v2/`（v2.1，`approved_with_known_limits`）
- **代码入口与复现**：`game_state/runtime/rally_occlusion_repair.py`（配合 `rally_occlusion_algorithms.py`、`rally_occlusion_features.py`、`rally_occlusion_report.py`、`rally_occlusion_audit_v21.py`）。运行前于仓库根执行 `source ./paths.local.sh`，使用 `external-data/volley3d/envs/wham/bin/python` 依次执行 `prepare`、`features`（自动调用 `core` 环境 OSNet）、`run`、`report`。
