---
module: pose_motion
date: 2026-12-01
tier: minor
task: wham-video-runtime.md
---

# WHAM 官方视频全流程验证

> **2026-12-01 23:55 人类审阅与归档记录**：用户审阅反馈目前效果差强人意。4 份 `review/approval.json` 已标记 `needs_work`，实验目录已冷归档至 `/share/XiaoYiFei/volley_data/Archived/eval/20261201_pose_motion_wham_official/`（内部符号链接已同步更新），`reports.json` 已同步指向归档路径。

## 问题与结论

验证本机能否以官方前端和真实权重完成视频 → 检测/追踪 → ViTPose/HMR2 → WHAM/SMPL → 网格视频，并进一步完成 DPVO 世界坐标恢复。两段官方 README 指定视频的 local 与 global 共四次运行均完成，原生帧率、全长处理，完整帧数和数值检查通过。**这是工程可运行性结论；没有三维真值，不产生精度分数，人体质量仍待人工验收。**

用户明确优先官方示例；因官方包可用，本轮未触发 VNL 5–10 段的备选分支，不能推断排球比赛表现。

## 冻结设置与来源

- 运行根目录：`experiments/20261201_pose_motion_wham_official/`；配置与输入见 `plan.json`、`inputs.json`，资源低频记录见 `resources.jsonl` 及各运行同名文件。
- 固定代码、兼容补丁、依赖、资产来源与复现入口以[运行记录](../../implemented/pose_motion/2026-12-01-wham-video-runtime.md)为准。WHAM `2b54f7797391c94876848b905ed875b154c4a295`，主权重 `wham_vit_bedlam_w_3dpw.pth.tar`。
- 官方视频来源为 `examples.tar.gz`，共享路径 `/share/XiaoYiFei/volley_data/shared_assets/volley3d/wham_video/examples/`。包内另有 IMG_9730/9731，本次按 README 明确命令选择 IMG_9732 与 drone，不按结果挑选。
- 前端：YOLOv8x、ViTPose-H multi-coco、HMR2a；neutral SMPL；flip evaluation 开启，Temporal SMPLify 关闭。
- `IMG_9732.mov`：660 帧，30 fps，22 秒；原 HEVC HDR 视频带 90° 旋转标记，OpenCV 解码尺寸 1080×1920。
- `drone_video.mp4`：664 帧，30000/1001 fps，约 22.16 秒，1920×1080；DPVO 使用官方标定 `1321 1321 960 540`。人体投影仍沿用 WHAM 的 CLIFF 焦距估计。
- global 复用同视频已经完成的 local 前端缓存和独立 DPVO 输出，不重复检测/姿态提取。DPVO 随机种子为 0，两份轨迹分别为 660×7、664×7，均为有限值。

## 权威运行结果

以下为完整性结果，不能解释为跟踪准确率或三维精度：

| 运行目录 | 模式 | 输入/渲染帧数 | 主轨迹 ID 0 覆盖 | 其他保留轨迹 | 状态 |
|---|---|---|---|---|---|
| `img9732-local/IMG_9732/` | 相机坐标 | 660 / 660 | 0–659 | ID 1：500–531；ID 2：533–565 | completed |
| `img9732-global/IMG_9732/` | DPVO 世界坐标 | 660 / 660 | 0–659 | 同上 | completed |
| `drone-local/drone_video/` | 相机坐标 | 664 / 664 | 0–663 | ID 4：432–463；ID 5：435–477 | completed |
| `drone-global/drone_video/` | DPVO 世界坐标 | 664 / 664 | 0–663 | 同上 | completed |

所有输出数组有限、帧号单调且处于输入范围，每轨迹每帧为 6,890×3 网格顶点。额外短轨迹原样保留，它们不等于新增独立真人，可能涉及背景人物、误检或身份切换，待审阅。固定采样画面中主体网格能跟随坐下、起身和行走；脚部贴地、局部贴合、短轨迹及时间抖动尚不能判为通过。

每个结果子目录保存 `wham_output.pkl`、`tracking_results.pth`、`slam_results.pth`、`output.mp4` 和 `joints-camera-<id>.npz`；NPZ 含相机坐标 31 关节、帧号、手腕和脚踝，前 17 关节为 COCO 顺序（手腕 9/10，脚踝 15/16）。各运行根目录 `run.json` 是完整性状态来源。

global 的官方地面展示仅绘制最长轨迹，且展示相机随人物运动；不能把画面当作固定球场坐标，也不能把单目估计称为真实尺度测量。原始参数保留全部有效轨迹。

## 失败与恢复证据

- 系统 Eigen 3.3.7 编译的 DPVO 在 Lie 群 CUDA 运算阻塞；改用官方要求的 Eigen 3.4.0 后，最小运算及两个完整视频均通过。独立 DPVO 记录在 `slam-img9732/slam-run.json`、`slam-drone/slam-run.json`；各次失败日志保留。
- IMG local 首次已完成人体推理，但缺失 imageio FFMPEG 插件，保存 `run-attempt1.json` 与 `wham_output-before-video-fix.pkl` 后补依赖、复用缓存生成完整视频。
- 两份 local 在完整渲染后遇到上游修改 locale 引发中文 JSON 写入失败，原文件保存为 `run-encoding-failure.json`；显式 UTF-8 后以 `--validate-only` 复核既有完整输出。其 `elapsed_seconds` 只是复核时间，不是推理耗时；本轮没有速度评测。
- 中途入镜轨迹的相机角速度改按实际帧号索引，回归证据 `camera-frame-alignment-check.json`。上游原始源码未修改，补丁位于独立运行副本 `compatibility.patch`。
- 模型资产初次 Drive 慢速/失败、镜像初次超时、编译失败和浏览器首轮逐帧问题均保留在运行目录；最终完成状态以各运行 JSON 和审阅测试结果为准。

## 审阅与交付

- [统一 HTTP 审阅入口](http://127.0.0.1:18765/r/wham-official/review/index.html)，从中进入四份结果；已注册现有远程审阅服务。SSH 端口转发方法见 [review_tools/README.md](../../../../review_tools/README.md)。
- 页面支持原片/网格同步播放、逐帧定位与远程保存决定。原片以 OpenCV 同旋转解码生成 H.264 审阅副本；原始输入保留。
- 四份正式 `review/approval.json` 均为 `pending`，`quality_approved=false`。自动化测试仅操作 `review-test/` 隔离副本，未污染正式决定。
- `http-check.json`：正式媒体共八个 Range 请求返回 206；正式页面和审批读取成功。`review-test/browser-results.json`：四份页面播放、定位、前后逐帧、审批保存后刷新恢复全部通过，无浏览器脚本错误；截图与首轮失败日志一并保留。
- 固定采样预览：`img9732-global-contact-sheet.jpg`、`drone-global-contact-sheet.jpg`。**服务端及远程浏览器验证完成；用户本机访问和视觉质量尚待验收。**
- 运行目录暂保留用于在线审阅及决定回写，待人工验收后连同失败现场冷归档到 `/share/XiaoYiFei/volley_data/Archived/eval/`；本记录不宣称已完成冷归档。
