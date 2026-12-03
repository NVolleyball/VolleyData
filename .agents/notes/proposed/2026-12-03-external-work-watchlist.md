---
status: proposed
module: project
date: 2026-12-03
tier: minor
task: external-work-watchlist.md
---

# 外部相关工作与开源项目调研台账

## 背景与定位

VolleyData 覆盖比赛视频结构化与状态重建（主线 A：`data_prep`、`temporal_events`、`game_state`、`ball_interaction`）以及个人技术动作拟合与分析（主线 B：`pose_motion`、`action_analysis`）。在探索过程中会陆续收集到各类排球开源项目、端到端应用与学术代码库。

本台账用于统一收录这些外部工作，并按一致口径给出：

- **信息来源与核验深度**：区分“仅公开页面/文档初筛”“已克隆源码静态审计”“已在本项目 VNL/训练素材上实测”，严禁将 README 描述当作已验证效果。
- **参考分级**：
  - `高（优先拆件验证）`：直击当前已知短板，且成本低、预期收益明确。
  - `中（按需借鉴）`：在特定子问题或中后期工程整合时有参考价值。
  - `低 / 暂不投入`：当前底座已超出、适用域明显不匹配，或路线已被既有实验证伪。

---

## 收录总览

| 编号 | 项目 / 工作 | 链接 | 协议 | 关联模块 | 核验深度 | 参考分级 | 核心可用线索 / 结论摘要 |
|---|---|---|---|---|---|---|---|
| W-01 | `DL-Volleyball-Analysis/volleyball-analysis`（含上游 `asigatchov/vball-net`、`fast-volleyball-tracking-inference`） | https://github.com/DL-Volleyball-Analysis/volleyball-analysis | MIT | `ball_interaction`、`game_state`、`review_tools` | 球检测已克隆源码静态审计；其余模块公开资料初筛 | 局部参考（WASB 微调配方中-高；自动标定/球后处理/UI 中；`VballNet`/`RAVEL-VB` 权重直移 VNL 低；其余低） | 固定端线机位端到端 Web 复盘系统；不替代现有底座。源码审计证实 `VballNet`/`RAVEL-VB` 开源权重在转播域远不如官方 WASB，且其微调 WASB 权重未公开下载；真正值得保留的是 `train_wasb.py` 微调配方、`ball_track.py` 固定误检过滤思路，以及待审计的自动球场注册与审阅交互 |

---

## 条目明细

### W-01：`DL-Volleyball-Analysis/volleyball-analysis`

> **2026-12-03 21:14 球检测专项源码静态审计纠偏**：已完成 `DL-Volleyball-Analysis/volleyball-analysis`、`asigatchov/vball-net` 与 `asigatchov/fast-volleyball-tracking-inference` 三个仓库的只读克隆与源码/评测核验，以及 `v0.1.0` Release 资产核查。**结论修正**：此前初筛将 `VballNet` 标为“高优先级替代候选”不成立——对方在 54,817 帧转播测试集上的实测已证 `VballNet V4c`（F1 `0.394`）与 `RAVEL-VB-011`（F1 `0.441`）在转播域远逊于我们现用的官方 WASB（F1 `0.942`），且其微调 WASB 权重（`wasb_gym.onnx` / `wasb_mixed.onnx`）未公开发布下载；应将 `VballNet`/`RAVEL-VB` 权重直移 VNL 降级为低优先，改为重点沉淀其开源的 `train_wasb.py` 微调配方与 `ball_track.py` 后处理思路。

- **收录日期**：2026-12-03（球检测源码审计：2026-12-03）
- **来源链接**：https://github.com/DL-Volleyball-Analysis/volleyball-analysis（关联上游球检测：https://github.com/asigatchov/vball-net 、https://github.com/asigatchov/fast-volleyball-tracking-inference ）
- **背景与许可**：起源于台湾海洋大学本科毕业专题（`capstone-*` 归档仓），已重构为 Spec 驱动的模块化分析包（`src/vball/`）与 Web 应用（FastAPI + React / TypeScript），MIT 协议。
- **核心前提差异**：瞄准单机位固定视角（以端线后方战术机位为主）的整场复盘产品原型；而 VolleyData 主线 A 面对的是含频繁切镜、回放、微摇变焦与网前重度叠压的 VNL 职业转播录像，主线 B 面对细粒度人体姿态与技术动作对比。历史实验与本次源码审计均证实固定球馆域检测器直接迁移至职业转播存在严重 OOD 退化，因此只做拆零件参考，不整套引入。
- **球检测源码审计与开源权重盘点（已核验）**：
  - **上游 `asigatchov/fast-volleyball-tracking-inference`（MIT，权重同 MIT）**：权重直接随 Git 仓库 `models/` 分发，共 7 个现成 ONNX 模型——`VballNet` 9 帧灰度 512×288 系列（`VballNetV4c` 965 KB 含热图+半径图、`VballNetGridV2b` 4.5 MB、`VballNetGridV3` 4.6 MB、`VballNetFastV1` 50 KB）与 `RAVEL-VB` 9 帧联合检测系列（`RAVEL-VB-011` 1024×576 灰度人+球、`RAVEL-VB-012` 640×360 RGB 人+球+头、`RAVEL-VB-013` 增配 `["Touch", "none"]` 触球头）。另有 `asigatchov/vball-net` 提供训练代码、标注脚本与业余广角球馆数据集（`volleyball-orel.ru`）。
  - **`volleyball-analysis` 球检测现状与微调权重可用性**：主流水线默认仍运行 `VballNet V4c`。其 `models/manifest.json` 登记了自训的 `wasb_gym.onnx` 与 `wasb_mixed.onnx`（各约 5.18 MB 及 SHA256），但**没有公开发布下载链接**（`v0.1.0` Release 仅源码压缩包，`scripts/fetch_models.py` 明确注明自训权重需自行训练或手动拷贝）。仓库完整开源了微调脚本 `training/ball/train_wasb.py` 与 `notebooks/train_ball_detector.ipynb`（从官方 `wasb_volleyball_best.pth.tar` 出发，CenterNet Focal Loss + 翻转/亮度对比度增强 + 数据源配比采样 + ONNX 导出）及后处理追踪器 `src/vball/ball_track.py`。
  - **对方有标注横向评测（源自 `docs/results/ball-tracking.md` 与 `CHANGELOG.md`，10 px 阈值 F1）**：
    - **职业转播集**（Volleyball dataset 16 场、54,817 帧）：官方 WASB **`0.942`**（P `0.981` / R `0.907`）显著领先 `RAVEL-VB-011`（`0.441`，R `0.313`）、`VballNet V4c`（`0.394`，R `0.301`）与 `RAVEL-VB-012`（`0.284`），作者结论为球馆检测器无法迁移到转播域。
    - **业余球馆集**（`volleyball-orel.ru` 5,116 帧）：官方 WASB 仅 `0.527`（R `0.366`），`VballNet V4c` 为 `0.859`，微调后 `wasb_gym` 达 **`0.946`**、`wasb_mixed` 达 **`0.942`**；但 `wasb_gym` 在固定 NCAA 端线机位检出率跌至 23–26%（VballNet 为 76–79%），且 `wasb_mixed` 尚未完成转播集复评。
- **逐模块对照判断**：
  1. **2D 球检测与微调（[`ball_interaction`](../../../ball_interaction/AGENTS.md)）— 参考价值：微调配方中-高 / 后处理中 / 开源权重直移 VNL 低**
     - **不建议将 `VballNet` / `RAVEL-VB` 开源权重作为 VNL 主检测替代方案**（转播域实测召回率仅 ~0.30，远不如我们现役官方 WASB）；仅可在后续有余力时以极低成本测试其在 1080p VNL 偶发漏检帧中能否补出候选。
     - **高价值复用件 1（`training/ball/train_wasb.py`）**：直接复用本地已有的 `WASB-SBDT` 源码与 `wasb_volleyball_best.pth.tar`，未来若要根治 VNL 在高亮 LED 广告板、特定球衣与网口残影处的漏检，可抽少量 VNL 困难回合标注并混合原转播数据集做防遗忘域内微调。
     - **高价值复用件 2（`src/vball/ball_track.py`）**：相位相关对齐镜头平移 → 剔除随镜头静止的固定背景假球点（标线/Logo/记分牌）→ Viterbi 路径链接 → 短空窗二次多项式插补；对清理偶发孤立背景误检（如 `r049 f147`）有参考价值，但对方实测也显示直接套默认参数到高精度 WASB 会轻微拉低召回（F1 `0.942 → 0.912`），需保守调参。
  2. **自动球场标定（[`game_state`](../../../game_state/AGENTS.md)）— 参考价值：中**
     - 重写版结合关键点模型（`court_kpt` / `court_kpt_broadcast`）与固定视角空场背景板画线拟合（`court_lines.py`）+ 帧间相机运动配准（`camera_motion.py`），并由球网上沿定焦距。
     - 我们目前尚未实现跨场未知机位全自动标定（同机位迁移仍依赖同场已验收参考帧锚点），后续启动跨场自动标定时可定点审计其 `court_registration.py`、`court_lines.py` 与 `camera_motion.py`；需验证其对 VNL 频繁裁切与遮挡的鲁棒性。
  3. **工程管线与复核交互（[`review_tools`](../../../review_tools/AGENTS.md)）— 参考价值：中（偏中后期）**
     - 采用带版本化的分阶段缓存管线、`models/manifest.json` 校验和登记与 SQLite 多 worker 租约队列，并在前端显式标出不可靠/低置信阶段供人工核对，与本项目人工审阅桥理念一致，可供后期整合参考。
  4. **球员追踪与球衣号识别（[`game_state`](../../../game_state/AGENTS.md)）— 参考价值：低**
     - 新版采用 `YOLO26s`（SportsMOT 微调）+ `BoT-SORT` 与跨帧投票球衣数字识别。本项目已在 VNL 上定型 `Deep-EIoU + WHAM 接触接地 + SAM 2.1 局部掩码过桥 + KPR 部位一致性复核/半场 6 人闭集排重（AB）` 底座，且已在真实审阅中否决以球衣号 OCR 解决网前关键瞬间身份混乱的路线。
  5. **单目 3D 球路重建（[`ball_interaction`](../../../ball_interaction/AGENTS.md)）— 参考价值：低**
     - 新版采用球员锚定弹道拟合（仅在最近球员明确无歧义时锚定），思路与本项目已验收归档的 `rally_linkage_v4`（WHAM 人体手部先验 + 球网平面硬约束 + 连续地面交点 + 轻量全局候选优选）同源且未超出我们方案。
  6. **动作识别与回合切分（[`temporal_events`](../../../temporal_events/AGENTS.md) / [`pose_motion`](../../../pose_motion/AGENTS.md) / [`action_analysis`](../../../action_analysis/AGENTS.md)）— 参考价值：低**
     - 新版已从旧 `YOLOv11m` 升级为单人裁剪 `YOLO26s-cls` 分类 + 规则/HGB 回合分类（依赖球场/球员/球线索及记分牌读数），缺少细粒度时空动作定位与人体姿态/运动表征，不满足本项目中 `temporal_events`、`pose_motion` 与 `action_analysis` 的目标。
- **核验边界与风险**：
  - 本轮仅对**球检测与权重管理模块**完成了源码级静态审计，尚未在本项目 VNL 8 段上实际运行其权重或脚本；自动球场注册、相机运动与 WebApp 仍停留于 README/目录级了解，未读实现细节。
  - `volleyball-analysis` 自训权重均未公开托管，仅 `asigatchov` 上游的 `VballNet`/`RAVEL-VB` ONNX 权重可直接随仓获取。
- **建议动作**：
  - 优先保留：将 `training/ball/train_wasb.py`（WASB 域内微调配方）与 `src/vball/ball_track.py`（固定背景假球点过滤思路）记为 `ball_interaction` 后续补强 2D 球检测时的直接参考入口，暂不急于在 `ball_interaction` 暂缓期内开跑实验。
  - 次优先：若 `game_state` 启动跨场自动标定，定点审计其 `court_registration.py`、`court_lines.py` 与 `camera_motion.py`。
  - 降级 / 跳过：不再优先做 `VballNet` / `RAVEL-VB` 替代 WASB 的对照实验；跳过整套 WebApp、球员追踪、球衣数字识别、3D 球路与静态裁剪动作分类。
