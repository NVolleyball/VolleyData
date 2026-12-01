---
status: implemented
module: project
date: 2026-12-01
tier: minor
task: volley3d-resource-research.md
---

# Volley3D 上游组件环境与首次运行

> **2026-12-01 23:55 人类审阅与归档记录**：用户认可两批 120 帧冒烟初步效果（已据此推进至 VNL 长片段测试）。`deep-eiou-smoke` 与 `wasb-smoke` 的 `review/approval.json` 均已标记 `approved`，实验目录已归档至 `/share/XiaoYiFei/volley_data/Archived/eval/` 并同步 `reports.json`。

## 2026-12-01 WHAM 后续完成（优先于下文首次运行状态）

WHAM 官方视频前端、SMPL 网格与 DPVO 世界坐标链路现已实际跑通；环境与入口见 [WHAM 运行记录](pose_motion/2026-12-01-wham-video-runtime.md)，完整结果及质量待审阅边界见[官方示例实验](../experiments/pose_motion/2026-12-01-wham-official.md)。下方首次运行表中的 WHAM 未配置状态仅保留为历史记录。

## 2026-12-01 审阅入口更新（优先于下文原离线交付描述）

用户要求将已有两批冒烟结果接入当前 SSH 多媒体框架。已复用现有审阅服务，注册 [Deep-EIoU 球员追踪](http://127.0.0.1:18765/r/deep-eiou-smoke/review/index.html) 与 [WASB 排球检测](http://127.0.0.1:18765/r/wasb-smoke/review/index.html)；本机 SSH 隧道操作以 [review_tools/README.md](../../../review_tools/README.md) 为准。

- 两页复制 `review-client.js` 与 `video-review.js`，支持原片/叠加视频同步播放、0–119 帧定位与前后逐帧、远程审批加载/保存、未保存提醒和失败时导出备份。审批保持各自原路径 `review/approval.json`，本轮结束均为 `pending`。
- WASB 原页跨报告相对媒体路径已改为 `../input.mp4`，报告根目录显式链接同一份 game_state 输入。未重跑推理、改动预测或将质量状态标为通过。
- 真实服务下，两页 HTML、两份脚本及审批读取通过，四个视频地址均通过 1024 字节 HTTP Range（206）。复用 Chrome 对隔离副本验证两路实际播放、定位第 80 帧及前后逐帧、审批保存后刷新恢复、旧页面保存冲突拒绝并保留输入；两页脚本错误均为 0。
- 证据在 `experiments/20261201_review_tools_ssh/volley3d-smoke-validation/`（`browser-results.json`、两张截图、浏览器与服务日志）。初次 Chrome 因临时 socket 路径超长未启动，改用 `/data1/XiaoYiFei/myTmp/volley-smoke-review/` 后通过；该失败不涉及模型推理。
- **服务端与远程浏览器验证完成；用户本机 SSH 隧道和视觉质量仍待验收。** 直接点击远程 HTML 文件不再作为交付入口。

## 已实现的范围

用户追加授权配置环境并尝试跑通后，优先落地与 `game_state` / `ball_interaction` 直接相关的二维组件。完成两条真实权重推理链路及四个模型结构检查；这是一份工程实施记录，**不是 Volley3D 全流水线复现，也不是正式精度评测**。论文、固定源码提交与资源谱系仍以 [资源记录](2026-12-01-volley3d-resources.md) 为唯一来源。

| 仓库/部件 | 本轮实测状态 | 未完成边界 |
|---|---|---|
| Deep-EIoU 内置 YOLOX + OSNet | 两个 SportsMOT checkpoint 真实加载，120 帧追踪完成 | 未评测 ID 切换、实名身份、场地坐标或比赛全过程 |
| WASB-SBDT | 官方排球 checkpoint 严格加载，120 帧检测完成 | 当前短片仅 3 帧有候选，未核对真值；不能称检测质量通过 |
| TrackNetV3 / InpaintNet | 随机权重前向、反向、输出形状及梯度有限性通过 | 无 Volley3D 重训的排球 checkpoint；未训练、未做真实排球推理 |
| PVT / Cream-TinyViT | PVTv2-B0、TinyViT-5M 随机权重 224×224 前向通过 | 只是分类骨干；作者场地关键点头、标注、训练权重未公开 |
| 独立 YOLOX 仓库 | 仅资料准备；实际推理使用 Deep-EIoU 固定的 vendored YOLOX | 未单独安装第二套重复环境 |
| WHAM / ViTPose 子模块 | 源码与 WHAM 527,307,587 字节 checkpoint 已齐 | SMPL neutral/male/female 与身体辅助数据现已补齐并检查通过（见 [SMPL 记录](pose_motion/2026-12-01-smpl-assets.md)）；尚未配置其旧版 OpenMMLab / SLAM 环境及视频前端，未跑完整人体恢复 |
| Volley3D / PoseConvSpot | 展示仓库可读 | 核心算法尚未发布，无法执行完整论文流程 |
| SportsMOT / SportsJumpMotion / deep-activity-rec | 数据说明、入口及可得标注已获取 | 不是可直接运行的推理项目；申请数据与完整下载边界见资源记录 |
| monotrack / tt3d / blurball / ball3d | 代码与方法资料已准备 | 本轮未安装或运行；需要各自数据、几何与模型资产，不能泛称 16 仓库全部跑通 |

## 环境与源码适配

- 环境入口：`game_state/runtime/setup_env.sh`；运行解释器 `external-data/volley3d/envs/core/bin/python`，供本轮两个模块共用。
- 只读复用本机 `/data1/XiaoYiFei/miniconda3/envs/hair-gs/bin/python` 的 Python 3.10.19、PyTorch 2.7.1+cu118、torchvision 0.22.1+cu118；venv 使用 `--system-site-packages`，未卸载或修改基础环境。
- 覆盖依赖固定在 `game_state/runtime/overlay-lock.txt`；直接依赖说明为 `requirements.txt`。NumPy 1.26.4、OpenCV 4.10.0.84、timm 0.6.13、Hydra 1.3.2。完整现场版本在 game_state 运行目录的 `environment-freeze.txt`。此环境依赖指定基础 Python，不能宣称任意机器上独立可复现。
- 临时安装目录 `/data1/XiaoYiFei/myTmp/volley3d-runtime`；GPU 使用 A6000 设备 1、2。未启动训练任务。
- `game_state/runtime/prepare_sources.py` 核对 Deep-EIoU 固定提交后生成 `_upstream/Deep-EIoU` 运行副本；原始下载仓库保持不变。可审阅差异在 `compatibility.patch`：NumPy 旧别名兼容、旧官方 checkpoint 的 PyTorch 加载参数适配。
- 追踪入口仅将检测框坐标除以缩放倍率，保留类别/置信度；ReID 输入由 OpenCV BGR 转为 PIL 预期 RGB；无检测时仍推进追踪器时间。这些是显式工程适配，不伪称逐行执行原 demo。OSNet 身份分类头尺寸不匹配按官方加载器丢弃，特征提取主干已加载。
- WASB 入口直接复用上游 HRNet 和后处理，RGB / ImageNet 归一化、官方仿射变换、512×288 输入、3 入 3 出、步长 3、0.5 热图阈值。每帧选区域热图和最高的候选，保留所有候选供审阅；尾帧复制补足输入但不增加输出条数。

## 输入与可核查产物

输入为共享 `volley3d/datasets/volliq_sample_m1_an01/` 中前 120 张图；从尚未完整下载的 ZIP 连续前缀提取，各图片通过原 ZIP CRC，`source.json` 保存来源。完整数据包仍在下载，不能将样本当作完整数据集。

使用 25 fps 生成 `experiments/20261201_game_state_runtime_smoke/input.mp4`（1920×1080，120 帧）；**25 fps 仅为播放假定**，不是核定原生帧率。该片段包含回合间状态，球可见性未逐帧标注。不能用它计算召回率、速度或物理恢复误差。

| 执行项 | 结果 | 运行产物 |
|---|---|---|
| Deep-EIoU | 120 帧、1,427 条框轨迹；推理循环约 17.70 秒 | `experiments/20261201_game_state_runtime_smoke/deep-eiou/`：`result.json`、MOT 格式 `tracks.txt`（帧从 1 开始）、叠加视频与截图 |
| WASB | 120 帧、3 帧检出候选；推理循环约 3.28 秒 | `experiments/20261201_ball_interaction_runtime_smoke/wasb/`：`result.json`、`predictions.csv`（帧从 0 开始）、`candidates.json`、叠加视频与截图 |
| TrackNet / InpaintNet | 输出分别为 `[1,8,288,512]`、`[1,8,2]`；前向/反向有限 | ball_interaction 运行目录 `tracknet/result.json` |
| PVTv2 / TinyViT | 输出均为 `[1,1000]`；前向有限 | game_state 运行目录 `backbones/result.json` |

运行时间包含解码、绘图与视频写出且只测一次，不是可比较的模型速度基准。未建立正式评测协议，未填写精度分数。

审阅入口分别为两个运行目录的 `review/index.html`，可同步播放原始输入和 H.264 输出、按帧定位、导出人工决定；`review/approval.json` 当前均为 `pending`。抽看追踪截图可看到多人检测框，尚未核对每人的连续身份；WASB 少量候选不能替代质量验收。没有以程序退出码宣布效果合格。

首次编码时样本提取尚未完成，生成的 12 帧视频另存 `input-partial-12frames.mp4`；重新编码后的当前输入已核对为 120 帧。下载器首次本机测试受代理影响返回 502，失败日志保留，修正本机请求的 NO_PROXY 后通过。没有删除失败现场或挑选成功帧替代完整输出。

## 复现入口

以下从项目根目录执行；若环境已存在直接复用，运行副本已存在时不重复生成。输出目录应换用新的实验目录，避免覆盖现有审阅产物。

```bash
bash game_state/runtime/setup_env.sh
python3 game_state/runtime/prepare_sources.py
CUDA_VISIBLE_DEVICES=2 external-data/volley3d/envs/core/bin/python game_state/runtime/run.py --video experiments/20261201_game_state_runtime_smoke/input.mp4 --output experiments/新的运行目录/deep-eiou
CUDA_VISIBLE_DEVICES=1 external-data/volley3d/envs/core/bin/python ball_interaction/runtime/run.py --video experiments/20261201_game_state_runtime_smoke/input.mp4 --output experiments/新的运行目录/wasb
CUDA_VISIBLE_DEVICES=1 external-data/volley3d/envs/core/bin/python ball_interaction/runtime/check_tracknet.py --output experiments/新的运行目录/tracknet
CUDA_VISIBLE_DEVICES=2 external-data/volley3d/envs/core/bin/python game_state/runtime/check_backbones.py --output experiments/新的运行目录/backbones
```

实际运行配置均保存在对应 `result.json`，完整 stdout/stderr 在各运行目录的 `*-attempt1.log`。这些入口只承诺当前固定源码及本机基础环境的已验证路径。

## 大文件续传

`data_prep/runtime/fetch_volley3d.py` 支持 VolliQ 默认值与 `--name / --url / --expected-bytes`；每个包保存区间日志，已有连续前缀与稀疏断点均可恢复。每 15 秒先刷新文件再写有效区间，完成后检查总字节数、ZIP 中央目录，更新 JSON 和同目录下载报告。`.part` 逻辑大小不表示真实进度。

有意义的验证为 `python3 -m unittest data_prep/runtime/test_fetch_volley3d.py -v`：本机 Range 服务验证连续前缀恢复、带空洞/已完成区间恢复、拒绝非 Range 响应；2 项测试通过。当前后台下载及准确字节进度见共享台账，尚未完整下载的数据不得标为完成。

下一阶段可先在人类标注的短回合上核对 WASB 球点及 Deep-EIoU 身份连续性，再冻结统一评测口径；场地标定、TrackNet 排球训练、WHAM 与三维球路仍属于后续工作。
