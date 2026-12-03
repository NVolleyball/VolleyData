---
module: ball_interaction
date: 2026-12-03
tier: minor
task: volley3d-resource-research.md
---

# VNL 连续四回合人球联动 v3：紧约束、统一接地与残差拆解

## 问题与结论

针对 [v2 四回合连续联动](2026-12-02-rally-linkage.md) 中用户对男排新增回合 `18949_r035` 判定的 `needs_changes`（优化器 `±1 m` 水平漂移主动制造人球分离、新回合退回粗糙 bbox 底及错误起落边界、异常手腕未拒止、极短网口段 `76.85 m/s` 爆速、女排新增 `16121_r049` 大残差），本轮在固定原四回合（37 个事件节点 / 33 段飞行）上建立新协议 `vnl_rally_human_linkage_v3`，不扩回合数、不重跑高成本视觉前端，集中验证**“把人固定对、不乱拉球”后的主线 A 2D 球场还原真实上限**。

**运行、硬红线门控与双层视觉初筛交付完成，最终质量待人类验收（`review/approval.json` 保持 `pending`）。**

- **人球分离与粗糙接地已实质缓解**：585/585 自动化硬红线全部通过；可信人体节点最大水平偏移由 `v2` 的 ~1 m 收紧至 `0.017 m`（`fixed` 变体为 `0 m`）；男排 `18949_r035` 中 `f159`、`f290` 飘出远侧边线外 >1 m 的明显尖刺均拉回边线附近；极短网口段 `f172–174` 等全部显式降级，不再产生 `76.85 m/s` 非物理速度。
- **像素 RMSE 全面上升但 2D 形态更诚实（不得宣称无回归）**：锁紧人体约束后，四例同源留出像素 RMSE 均高于 `v2`（原女排 `5.66 → 10.88 px`，原男排 `11.71 → 17.99 px`，新增女排 `27.61 → 31.94 px`，新增男排 `13.93 → 19.40 px`）。这暴露了原先被 `±1 m` 端点松弛掩盖的真实瓶颈：**触球时刻 ±1–2 帧敏感性、网口疑似未分段擦拦（女排 `209–251`）以及离地高度/相机几何冲突（男排 `f252` 投影偏低）**。

## 权威协议、输入与复用

- **归档目录**：`${VOLLEY_DATA_ROOT}/Archived/eval/20261203_ball_interaction_rally_linkage_v3/`（本地 `experiments/` 已归档清理）；代码提交 `2268432`（仅修改 `ball_interaction/` 内 7 文件）。
- **唯一求解协议与结果**：`plan.json`（`vnl_rally_human_linkage_v3`）、`results.json`、`gate_checks.json`、`v2_vs_v3_comparison.json`；事件标注升级为 `annotations.json`（`vnl_rally_events_v3`），全部 6 条起落边界修订与视觉依据完整披露于 `annotation_diff.json`，**未改动任何触球帧**。
- **零重跑资产复用**：只读复用 `${VOLLEY_DATA_ROOT}/Archived/eval/20261202_ball_interaction_rally_linkage/`（v2 基线、标定、审阅视频与证据）、`${VOLLEY_DATA_ROOT}/shared_assets/volley3d/rally_linkage_20261202/`（新增两例 WHAM 缓存）、`${VOLLEY_DATA_ROOT}/Archived/eval/20261202_pose_motion_wham_mot/` 与 `${VOLLEY_DATA_ROOT}/Archived/eval/20261201_game_state_vnl_dual_baseline/`。未覆盖历史 v2 目录与原审阅入口 `vnl-rally-linkage`。

## 改造内容与门控边界

1. **人球紧约束双变体对照**：
   - `tight_human`（主结果）：可信人体触球节点每轴水平微调 `≤ 0.25/√2 m`（水平总偏移硬上限 `≤ 0.25 m`）、垂直 `≤ 0.30 m`，强先验 `sigma=[0.12, 0.12, 0.20] m`；**段内球像素对可信人体节点停止梯度**，仅用于约束无人体/弱高度节点，像素重投影偏差保留为诊断告警。
   - `fixed_human`（纯 Volley3D BVP 对照）：可信人体节点完全固定（0 m 偏移），仅优化无人体/降级节点。
2. **统一足部网格接地与特殊姿态支撑**：全部具备 WHAM 缓存的球员统一采用四足部顶点（Soft-Pitch 最低脚加权 + 连续段中值）投至球场平面；跪地救球（如男排 `f214/215`）改用最低身体支撑面投影并保留手部相对支撑面的伸手偏移；已标跳跃用接地侧 3 帧锚点插值；缺失人体显式标记 `bbox` 回退。求解器与俯视审阅页读取同一份 `players-v3`。
3. **起落边界修订（6 条，见 `annotation_diff.json`）**：修正男排 `18949_r035` 的 `e1([61,78]→[61,81])`、`e4([149,169]→[148,173])`、`e7([189,203]→[187,205])`、`e10([282,299]→[279,302])`，撤销女排 `16121_r049 e2([101,112]→null)`（跨步接球有支撑脚），调整 `e4([198,219]→[198,223])`。均标注为 ±2–3 帧候选，非精确离地/触地真值。
4. **异常手腕拒止**：置信度 `> 0.3`、距球 `≤ 30 px` 且 `≤ 0.35` 框高，发/扣/拦高度 `≥ 2.0 m`；单腕不通过尝试另一腕，双腕拒止则显式标记 `wrist_rejected` 并降级为弱节点（粗接地点水平可达半径 `≤ 1.0 m`）。
5. **极短网口段降级**：所有 1–2 帧段（男排原例 `172–174`、`280–281`，男排新增 `159–160`、`290–292`）及超 `38 m/s` 物理段显式标为 `short_net_degraded`（线性共享端点、`speed=null`、`degraded_not_physical`），不混入正常物理速度统计。
6. **审阅页显示修正**：仅当前精确事件帧绘制实线高亮白圈，邻近 `±2` 帧事件改为虚线淡圈并标注帧号（消除 `f159` 无标注双白圈误导）；支持 `v3 tight` / `v3 fixed` / `v2` 同页切换并展示硬红线与女排残差拆解摘要。

## 量化对照、争议探针与女排残差拆解

### 四回合留出像素 RMSE 与硬红线（同一留出集，960×540 px）

- **自动化硬红线（`gate_checks.json`）**：**585/585 通过**。可信人体最大水平微调 `0.01697 m`（`fixed` 为 `0 m`）；共享端点最大间隙 `0 m`；正常物理段最高初速度 `< 28.65 m/s`，全部轨迹 `z ≥ 0`。

| 回合 | v2 全量留出 RMSE | v3 tight | v3 fixed | 备注 |
|---|---:|---:|---:|---|
| 女排 `16121_r001` | 5.66 px | 10.88 px | 11.24 px | 2D 形态基本一致；像素误差升高，不能宣称无回归 |
| 男排 `18949_r143` | 11.71 px | 17.99 px | 18.54 px | `f172–174`（76.85 m/s）与 `f280–281` 已显式降级 |
| 女排 `16121_r049` | 27.61 px | 31.94 px | 32.48 px | 仅剔除孤立背景误点 `f147` 后 tight 诊断为 `21.04 px`（v2 同集 `13.57 px`） |
| 男排 `18949_r035` | 13.93 px | 19.40 px | 20.49 px | `f159`/`f290` 场外尖刺收敛；`f252` 原片垂直偏低暴露 |

### 男排 `18949_r035` 六处历史争议探针对照

| 探针帧 | 对应触球帧 | v2 球到当帧球员地面点 | v3 tight | 核心变化与剩余偏差 |
|---|---:|---:|---:|---|
| f72 | f71 | 1.672 m | 1.003 m | 发球后 1 帧合理飞行位移；f71 节点微调 `1.003 → 0.0145 m`；原片 f72 投影略滞后/偏低 |
| f153 | f159 | 0.704 m | 0.713 m | 触球前 6 帧探针，不造假事件；原片模型点与真实球点重合度优于 v2 |
| f159 | f159 | 1.181 m | 0.163 m | 双腕拒止并显式标弱节点；黄球与 D8 支撑点收敛至远侧边线内侧 |
| f214 | f215 | 0.703 m | 0.683 m | 跪地采用全身最低支撑面，保留向中路伸臂救球偏移 |
| f252 | f252 | 1.208 m | 0.343 m | 水平偏移 `0.935 → 0.003 m`；**原片中模型球点较真球偏低约 20–30 px（离地几何冲突暴露）** |
| f290 | f290 | 0.397 m | 0.186 m | 起落修正 `282/299 → 279/302`，接地点相对远侧边线外偏 `1.561 → 0.056 m` |

### 女排新增 `16121_r049` 大残差拆解（`clips/16121_r049/residual-diagnosis.json`）

- **唯一确凿背景误检 `f147`**：绿色候选落在远侧高处看台/广告背景，在冻结球场空间、8 px 像素锥、38 m/s 速度与 60.35 m/s² 加速度松弛下三帧物理必要条件无解。所有原始候选全部保留，仅诊断剔除 `f147` 后 tight RMSE 从 `31.94 px` 降至 `21.04 px`。
- **其余三段非误检归因**：
  - `f74–106`（发球段）：原片黄圈沿飞行方向系统性超前 20–30 px；固定空间端点仅将起点 `+2` 帧诊断 RMSE 从 `27.34 → 14.31 px`，提示触球时刻偏早叠加发球弱高度误差（未据此自动重标）。
  - `f106–158`（一传高球段）：剔除 `f147` 后仍 `21.10 px`，下落段 `f152` 明显超前/偏低；固定空间端点仅扰动两端时刻 `−1/+1` 帧可降至 `5.62 px`，强指向触球时刻误差。
  - `f209–251`（进攻过网段）：`f209` 腕点（37.58 px / 0.38 框高）被门控拒止；过网帧 `f219/220` 真实球贴网低飞而模型弧线被迫拉高 35–45 px 进看台，即使 `±2` 帧时刻扰动最佳仍 `27.83 px`，高度疑似**网口擦拦减速变向未分段**叠加离地几何误差。

## 独立视觉初筛与剩余边界

在 Codex 内部子代理自检后，由 Antigravity 启动独立只读视觉子代理核查全部 6 张紧凑拼图（`visual_audit/*.jpg`）：
- **确认有效改进**：`18949_r035` 触球节点人球分离与 `f159`/`f290` 场外尖刺实质消除；6 条起落修订方向全部正确（撤销女排 `e2` 跨步接球跳跃 100% 合理）；`f147` 孤立背景误点 100% 确凿；`v3 tight` 与 `v3 fixed` 2D 形态高度一致且无帧错配或图层错位 bug。
- **独立揪出的待人类复核与剩余风险**：
  1. 女排 `16121_r049 e7`（D13 后排进攻 `[315,338]`，未修订）在 `f339` 后脚仍抬离地面，落地 `338` 可能略偏早 1–2 帧；女排 `e4` 落地 `223` 较初触地偏紧（`224–226` 更稳妥）。
  2. 非触球拦网球员（如男排 `f159` 网左、`f290` 网右）因未标注跳跃区间，在起跳高点经单应性投影会短暂飘出远侧边线——后续需待联动 1 自动起落与网前遮挡修复统一解决。
  3. 原两例（`16121_r001`、`18949_r143`）与 `18949_r035 e3` 起落未进 6 张拼图，需在交互审阅页抽检。

## 交付、验证与复现

- **正式远程审阅入口**：[四回合连续人球联动 v3 审阅](http://127.0.0.1:18765/r/vnl-rally-linkage-v3/review/index.html)（已指向归档目录，保留原 `vnl-rally-linkage` v2 现场）。
- **验证证据**：
  - 单元测试：Antigravity 独立复验全部 **34 项单元测试通过**（`test_rally_linkage`、`test_human_linkage`、`test_physics_solver`、`test_vnl_physics`）。
  - 隔离浏览器验证：`browser-test/browser-validation.json` 覆盖四回合连续播放、37 事件定位、`tight/fixed/v2` 三变体切换、精确实线圈与邻近虚线帧号、远程保存重读、保存失败保留意见及 390 px 移动端无溢出。
  - 归档后 HTTP 验证：归档迁移、修正隔离副本软链（0 个失效软链）并更新 `reports.json` 注册后，重新执行 `check_rally_linkage_http.py` 全部 **51 项正式 HTTP 检查通过**，`review/approval.json` 保持 `pending`。服务端已验证，用户本机 SSH 观看体验与最终算法质量仍待人类验收。
- **复现命令**：
  ```bash
  source ./paths.local.sh
  external-data/volley3d/envs/wham/bin/python ball_interaction/runtime/rally_linkage_v3.py \
    --experiment experiments/20261203_ball_interaction_rally_linkage_v3_rerun prepare
  external-data/volley3d/envs/wham/bin/python ball_interaction/runtime/rally_linkage_v3.py \
    --experiment experiments/20261203_ball_interaction_rally_linkage_v3_rerun run
  external-data/volley3d/envs/wham/bin/python ball_interaction/runtime/rally_linkage_v3.py \
    --experiment experiments/20261203_ball_interaction_rally_linkage_v3_rerun check
  external-data/volley3d/envs/wham/bin/python ball_interaction/runtime/rally_linkage_v3.py \
    --experiment experiments/20261203_ball_interaction_rally_linkage_v3_rerun report
  ```
