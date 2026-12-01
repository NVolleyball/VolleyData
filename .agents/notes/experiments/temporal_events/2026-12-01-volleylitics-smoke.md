---
status: implemented
module: temporal_events
date: 2026-12-01
tier: minor
task: temporal-events-research.md
---

# Volleylitics：公开权重与作者示例基础试跑

## 目的与范围

用户要求克隆并基础跑通 [GYdevy/Volleylitics](https://github.com/GYdevy/Volleylitics)。本轮回答：公开资源是否足以运行作者代码、真实模型与作者示例。范围为环境、自带测试、四段公开音频及作者展示比赛的三分钟回合检测/切片；不重训、不开展整场评测、不复现落点热图和战术分析。

## 实验设置与冻结来源

- 代码：`external-data/temporal_events/repos/Volleylitics/`，浅克隆，commit `9d19566408a477fe7f9e372ceae35c301aceade9`。上游代码不修改。
- 环境：`external-data/temporal_events/envs/volleylitics/`，Python 3.10.19、只读继承 hair-gs 的 PyTorch 2.7.1+cu118 / torchvision 0.22.1+cu118；新增依赖见 `temporal_events/runtime/volleylitics-overlay.freeze.txt`。首次推理使用系统 FFmpeg 4.2.7，恢复切片使用隔离环境 FFmpeg 7.0.2-static。
- 入口：`bash temporal_events/runtime/run.sh volleylitics|volleylitics-smoke ...`；重建环境见模块 `runtime/README.md`。
- 权重：作者另行公开于 [Hugging Face](https://huggingface.co/GYdevy/Volleylitics-models)，revision `fe472c30704e2b12494f466f92ecb395379f7eaa`。GitHub 中没有权重、没有 Release，不能据此认定作者没有公开模型。
- 三份权重：`best_resnet_whistle_mix.pth`（44,828,427 字节）、`rally_model_best.pth`（44,790,603）、`temp_best_ball.pt`（18,432,897）。通过 hf-mirror.com 获取，文件大小与公开清单一致，三份均由原版定义在 RTX A6000 加载成功。
- 权重与示例资产：`/share/XiaoYiFei/volley_data/shared_assets/temporal_events/volleylitics/`，来源登记于该目录 `README.md` 与 `models/source.json`；必须复用。
- 音频：仓库 `docs/data/blog/images/` 的四段 WAV，每段 1 秒、22050 Hz、单声道，原样使用。CPU 执行原版 DSP 与已训练哨声 CNN。
- 视频：作者站点 `match27` 对应 [YouTube 原比赛](https://www.youtube.com/watch?v=-hMSylSN_X4)，获取 240–420 秒，格式 298+140（H.264 720p 与 AAC），保存为 `author_examples/match27_240-420.mp4`。
- 球场标定：在原比赛 250 秒预览图上由助手读取网顶线，720p 坐标 `net_y_img=348`。四个地面角点粗略估计（部分延伸到画外），只满足原版 preflight，本次跳过热图，实际只有网高参与回合推理。不能将其视为经过验收的完整球场几何。
- 管线：物理 GPU 1（RTX A6000）；作者默认阈值与批量策略；`--device gpu --skip-heatmap`；自动继续并保留 `hitl.json`，不伪造人工回合决定。
- `plan.json` 在真实短片推理前冻结上述配置。未建立正式对比评测，不报告准确率；作者站点历史时间段仅供浏览定位参照。

## 已完成验证

| 检查 | 结果 | 边界 |
|---|---|---|
| 源码与依赖 | 已克隆、独立环境已安装 | 新增依赖未改动基础环境 |
| 作者自带 unittest | 3/3 通过 | checkpoint、错误识别与恢复逻辑；恢复测试含 mock，不代表模型效果 |
| 作者 `validate_site.py` | 15 场、1276 回合元数据通过 | 12 项警告：10 张可选照片缺失、2 项历史表头 |
| 作者 `site_smoke_test.py` | 首页、2 项编译资产和所有比赛 JSON 经 HTTP 读取通过 | 不是重新生成了 1276 个回合 |
| 三份真实模型加载 | GPU 成功 | 哨声/回合 ResNet18 与 volleyball 单类检测器 |

### 作者音频结果

使用原版 `detect_whistles_dsp` 提取候选，同时将完整一秒音频送入 `wav_to_logmel_from_audio` 与已训练 `ResNetWhistle`；特征为 `6×96×173`，CNN 阈值复用上游 `>0.08`。

| 音频 | DSP 保留候选数 | 完整片段哨声概率 | CNN 结果 |
|---|---:|---:|---|
| 原始哨声 `match15_179.wav` | 1 | 0.99999344 | 保留 |
| 原始鞋声 `Shoe_squeak.wav` | 2 | 0.00008177 | 排除 |
| 带通哨声 `input_3700_4300.wav` | 1 | 1.00000000 | 保留 |
| 带通鞋声 `shoe_squeak_band.wav` | 1 | 0.99999976 | **误判为哨声** |

原始正负示例可区分；带通鞋声失败必须保留。DSP 候选不等于最终哨声；这里独立分类完整一秒片段，未通过整场候选居中/裁剪后再算事件指标。四段为作者演示素材，不可宣称独立测试精度。

## 视频管线结果

已跑通作者真实视频的哨声候选、CNN 过滤、视频模型扫描、回合判定与切片：

- DSP 保留 54 个候选，CNN 保留 25 个，NMS 后 19 个哨声中心。
- 输出 **7 个回合、11 个不确定区间**；7 个回合全部标为 `CNN`，不确定区间原样保留于 `hitl.json`，未经过人工修正。
- 作者日志耗时：DSP 19.5 秒（含首次 JIT）、哨声 CNN 0.9 秒、视频时间线 8.2 秒。首次管线运行 35.91 秒，在切片编码处失败；从保存结果恢复耗时 8.95 秒，最终 `phase=complete`、退出码 0。上述不是规范化速度基准。
- 7 个输出切片全部完成音视频全量解码，时长与带 0.5 秒 padding 的切片区间吻合（差异小于 0.15 秒），见 `media-validation.json`。
- 作者历史结果在本范围含 7 个完整回合及末尾一个跨越截取终点的回合；本次回合时间段在浏览参照上接近前 7 个，未计算正式差异指标，也不以历史输出代替真值。
- 输入容器报告 182.517 秒，但可播放视频流 180.025 秒、音频流 180.003 秒，浏览器显示约 3:00；关键帧复制截取保留了容器预卷计数。原版按帧数估计的进度总量比实际 5 fps 解码窗数略大，不把进度条未满误作输入损坏。媒体元数据保留于 `input-ffprobe.json`。

HTTP 审阅已完成服务端检查：视频 Range 返回 206；真实 Chrome 播放视频、回合跳转、四段音频均通过；在隔离副本保存后刷新，决定与备注成功重读，脚本错误 0。证据为 `browser-check/result.json`、`browser-check/review.png` 与 `http-range.txt`。**用户本机 SSH 体验与模型质量仍未验收**，正式 `review/approval.json` 保持 pending。

## 失败现场与限制

- GitHub 随库 `docs/data/howitworks/landing-extraction.mp4` 是 **0 字节**（Git blob `e69de29...`），不是有效示例视频；FFprobe 的 `moov atom not found` 不是本机解码器问题。改用作者站点提供的原比赛链接。
- 初始完整历史克隆与 PyPI 代理下载缓慢，最终用完整文件的浅克隆；PyPI 改为直连清华镜像后安装成功。临时稀疏检出时站点检查缺少 `docs/index.html`，完整浅克隆后的同一检查已通过；两次日志均保留。
- GitHub API 遇到共享出口限流，采用 Git 文件清单与官方网页核验；未使用账号凭据。
- 旧 FFmpeg 4.2.7 虽列出 `h264_nvenc`，却不支持上游指定的 `-preset p1`，导致首个切片为空。完整失败输出、状态、零字节切片保留于 `failures/ffmpeg-4.2/`，具体错误见 `nvenc-probe.log`。修复仅限运行环境：安装 `imageio-ffmpeg==0.6.0` 的便携 FFmpeg 7.0.2，该版本不含 NVENC，上游自然回退到 libx264。使用 `--resume-after-review` 恢复切片，未重跑推理、未修改作者源码；该参数名不代表真实人工审批已通过。
- 本批短片为 YouTube 压缩后 720p，作者站点历史输出可能基于原录像、不同分辨率、标定与整场上下文，不能当作冻结同协议基准或人工真值。
- 运行成功不等于回合边界可靠，更不能据此推断一般转播视频适用性。四段音频已暴露一个反例。

## 数据、审阅与归档

- 归档：`/share/XiaoYiFei/volley_data/Archived/eval/20261201_temporal_events_volleylitics_smoke/`；原 `experiments/20261201_temporal_events_volleylitics_smoke/` 已清理，日志中的原绝对路径属于历史现场。
- 可复用代码：`temporal_events/runtime/{setup_volleylitics.sh,volleylitics_smoke.py,volleylitics_report.py,test_volleylitics_review.cjs}` 与统一 `run.sh`。
- 人类审阅：[Volleylitics 基础试跑](http://127.0.0.1:18765/r/volleylitics/review/index.html)，含原片、7 个实际切片、作者历史区间、4 段音频和远程意见保存；接入方式见 `review_tools/README.md`。
- 已完成用户本轮基础试跑目标；是否扩展新视频与正式评测，由用户另行决定。不得将本轮记作质量验收通过。
