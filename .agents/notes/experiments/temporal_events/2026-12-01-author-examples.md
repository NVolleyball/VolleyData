---
module: temporal_events
date: 2026-12-01
tier: minor
task: temporal-events-research.md
---

# volleyball_analytics：作者原始示例与目标转播对照

## 结论与用户既定取舍

**同一公开权重在作者固定底线视角示例上基本正常，在目标 VNL 转播上明显失败。证据支持适用域不匹配，不能再仅凭分类头大参数认定 checkpoint 已坏。** 按用户“若作者固定视角正常、目标转播差，则不再投入该项目”的标准，停止将当前预训练状态模型作为一般比赛转播的现成候选；不继续做权重修补、平滑调参或训练。该判断限于当前交付能力，不宣称所有模型设计都无价值。

本轮工程与诊断完成；标签来自助手预测前视觉初筛，**尚未经过人工质量验收**。固定相机位置、人物尺度、背景、镜头切换、素材选取等差异没有被分别控制，不能宣称已证明唯一原因是相机视角，也没有拿到训练集划分以严格证明测试输入的 OOD 身份。

## 问题、来源与配置

- 用户要求补齐作者示例对照，以区分复现问题和目标数据适用性。之前仅用法国—波兰 GIF 前 64 帧做运行检查，不能回答这个问题。
- 作者仓库版本 `05195cf35d8944541cca16439bccc86d9efc551e`；ML 子模块 `18f7bc9b0670cb0bf89484d2be351bd1a9c8538c`。保留现有 Python 3.10 兼容补丁；未改动公开模型文件。
- 主要输入：作者 `notebooks/setup.ipynb` 链接的 `tokyo2020-poland-vs-iran.mp4`，Drive ID `1kmPY_a2OZ9m484Ypx-DDuK_pE0QLxxaR`。无模型叠字，1920×1080，固定底线视角，42.10 秒，含剪接、发球、争球和死球。名称沿用作者文件，不另行确认对阵身份。
- 辅助输入：README 三段 `11_f1.gif`、`20_2_demo.gif`、`22_2_DEMO.gif`，分别标示法国—波兰、美国—加拿大、美国—波兰；15.08 / 8.08 / 16.08 秒。推理直接解码 GIF 原帧；MP4 转码仅用于浏览器回看。覆盖字样可见，不能将其初筛称为独立于作者展示标签的盲法。
- 每 30 源帧取 16 帧。原 MP4 为 50 FPS，窗口约 0.6 秒；GIF 为 25 FPS，窗口约 1.2 秒。当前作者路径：BGR→RGB，cv2 resize 224，再作者 processor；round 均匀取帧；无平滑。
- `plan.json` 为本轮机器可读协议 `author-examples-diagnostic-v1`；`results.json` 为唯一诊断汇总；逐窗原始输出为 `predictions.json`。本轮不另造此前两场的整场分数。
- 105 个窗口全部保留，其中 101 个完整窗口、4 个短尾。预测前检查每窗四帧并冻结 `blind-labels.json`；101 个完整窗口中 18 个跨剪接或状态边界，标 UNCERTAIN，其余 83 个可判定。SERVICE 包括发球准备及动作；PLAY 为接发后的持续争球；NO_PLAY 为死球。

## 结果

以下是与助手初筛的一致数，**不是独立随机样本的正式准确率，也不是人工真值**。相邻窗口强相关，原片是精选短片。

| 输入 | 可判定完整窗口 | 当前 FP32 eager | 当前 FP16 SDPA | 历史 BGR 预处理、旧版缩放默认 |
|---|---:|---:|---:|---:|
| 作者原始 MP4 | 60 | 58 | 57 | 57 |
| 法国—波兰 GIF | 10 | 10 | 10 | 10 |
| 美国—加拿大 GIF | 3 | 3 | 3 | 3 |
| 美国—波兰 GIF | 10 | 10 | 10 | 10 |

原 MP4 可判定标签包括 40 个 PLAY、11 个 SERVICE、9 个 NO_PLAY。FP32 两个错误：21.0–21.6 秒争球→NO_PLAY；40.8–41.4 秒发球准备→NO_PLAY。没有删除这些失败或用正确窗口替换。FP16 与 FP32 在全部 105 窗口中只有 1 个类别不同；原片 FP16 与初筛一致率 95%，FP32 为 96.7%。

对照此前[两场转播诊断](2026-12-01-broadcast-status.md)：原冻结初筛为 22/62（35.5%）。本轮只复测此前 `diagnostics.json` 已固定的六个失败窗，不另抽好坏样本：

| 窗口 | 内容/助手标签 | 当前路径 | 历史路径 |
|---|---|---|---|
| women-00 | 城市标志 / NO_PLAY | PLAY | PLAY |
| women-04 | 争球 / PLAY | NO_PLAY | NO_PLAY |
| women-07 | 发球准备 / SERVICE | NO_PLAY | NO_PLAY |
| men-00 | 宣传剪辑 / NO_PLAY | PLAY | PLAY |
| men-05 | 网前攻防 / PLAY | NO_PLAY | NO_PLAY |
| men-08 | 发球准备 / SERVICE | PLAY | PLAY |

六窗当前 FP32 输出与原诊断一致，旧预处理也全部误判。不能把这 0/6 当作无偏准确率；它仅验证历史路径没有消除这些已知错误。

## 复现与版本排查

1. **我们的流式预处理**：作者原片 71 窗逐窗比较，输入张量最大绝对差为 0，含短尾；不支持自写流式预处理破坏输入的解释。
2. **展示时期代码**：三段 GIF 于 `82bfd03`（2024-02-27）加入。该版本 `GameStateDetector` 使用 BGR、UniformTemporalSubsample 向下取整、先归一化再 torchvision Resize；当前模块使用 RGB、round、先 cv2 缩放。旧 requirements 为 torch~=2.1.1、torchvision~=0.16.1、transformers~=4.36.2。
3. **旧版缩放默认**：torchvision 0.16 Tensor Resize 默认不抗锯齿，本轮显式 `antialias=False` 复测。初次历史路径使用当前默认 `True` 的结果也保留，命名 `historical_bgr_fp32`（原片58/60）；对齐旧默认的版本为 `historical_bgr_aa_false`（57/60）。未声称重建了完整2024环境。两者都不能解释目标转播误判。
4. **公开文件来源**：代码下载器的完整包 `1AVc5DrM7tJuRxVJA7EJ6QSkg-ZLHBiRQ` 内 `game_state/model.safetensors` 为344940412字节，CRC32=732033158，与已有单模型包及本地模型一致，没有重复下载模型。README 的完整包 `1__zkTmGwZo2z0EgbJvC14I_3kOpgQx3o` 返回404。清单与失败信息保留。
5. **大参数不等于坏权重**：四个 −7165.625 参数仍存在，但同一文件在原始示例上正常。作者 ZIP 中 `trainer_state.json` 指向 `triple/checkpoint-5424`，附带最终 eval_accuracy≈0.990689；历史展示配置亦指向 checkpoint-5424。训练日志有很大的早期损失。它们提示不能仅靠数值异常宣称发布文件损坏；附带训练指标未经我们复评，名称一致也不证明展示权重逐字节相同。

## 现场、失败与交付

- 归档：`/share/XiaoYiFei/volley_data/Archived/eval/20261201_temporal_events_author_examples/`。
- 共享原视频：`/share/XiaoYiFei/volley_data/shared_assets/temporal_events/volleyball_analytics/author_examples/`，来源 JSON 与共享台账已登记。GIF 复用仓库原文件。
- 原 MP4 容器报告2351帧，ffprobe与OpenCV均实际解码2101帧。最初按容器帧数检查失败，随后改为实际解码 PTS 与逐帧计数一致性；完整保留70窗加1帧尾窗，末端42.10秒，不悄悄截掉数据。
- 单连接下载过慢被中断后改为 Range 分块，分块暂存 `/data1/XiaoYiFei/myTmp/volley-author-example/`。首次预览转码进程中断（143），零字节失败文件保留为 `.interrupted.mp4`；限制 OpenCV 与 ffmpeg 线程后恢复。后续所有媒体检查通过。
- `source/` 保留展示时期代码、第一轮脚本及最终脚本；`resources.jsonl` 记录资源采样。推理为单卡执行，六窗复核使用另一张空闲卡，不重跑整场、不训练。
- 审阅 HTTP：`http://127.0.0.1:18765/r/author-examples/review/index.html`；SSH 转发约定见 [review_tools](../../../../review_tools/README.md)。支持四视频、105窗、全部四种配置、失败对照、人工标签和远程审批保存。
- 服务端检查视频 Range=206，真实浏览器检查全部105张图、四视频播放及隔离副本保存后刷新恢复。正式 `review/approval.json` 保持 pending；用户本机访问与人工验收仍未替代完成。

## 当前边界

本轮足以做“现成模型不适合我们的目标数据”的工程去留判断；不足以推断相机视角是唯一因素、训练集无泄漏、所有固定视角都可靠，或重训练后仍然无用。后续若重新研究该方法，应作为新的训练/适配任务立项，不能继续沿用“修坏权重即可解决”的假设。
