---
module: temporal_events
date: 2026-12-01
tier: minor
task: temporal-events-research.md
---

# volleyball_analytics：完整 VNL 转播运行与状态质量诊断

## 目的与结论

用户要求优先高效跑通完整比赛，检验固定相机示例之外的转播适用性，暂以随时间变化的 game status 为目标，不要求回合边界。本批完成两场整场推理、时间轴校验、固定窗口盲审和异常排查。

**工程运行完成，当前权重效果不合格，不能作为可靠状态标签。** 分类头有 4 个 −7165.625 参数，而其他头部权重约为千分位；原作者调用路径、FP32 和 eager 均复现代表性错误。现存文件与作者公开 ZIP 的大小及 CRC 一致，不能归咎于此次优化或通常的下载损坏，也不能单独断言是固定相机到转播的域差异。未清零异常值、交换类别或宣称恢复正确权重。

## 冻结来源与口径

- 输入复用第 0 阶段：2023 女排 VNL 美国—日本 `BV1Z94y1q7ZQ_p1`；2024 男排 VNL 日本—加拿大 `BV1vZ421M7h9_p1`，没有重新下载录像。
- 模型：共享 `temporal_events/volleyball_analytics/game_state/`，作者公开 ZIP `18vtJSLIpaRHOlvXNmwvSd9stYYAEsMcK`，映射保持 0=no-play、1=play、2=service，原文件保留。
- 基础提交 `00b2128`，ML 子模块 `18f7bc9b0670cb0bf89484d2be351bd1a9c8538c`；实际整场入口快照为归档 `source/stream_analytics.py`、`source/run.sh`。`source/final/` 为收尾版本，另修复末批后/汇总前中断的恢复、按 PTS 汇总时长并补 CPU 时间采样，不改变模型推理。
- 每 30 源帧均匀取 16 帧，短尾重复末帧；RGB → cv2 224×224 → 作者 processor 缩放/归一化。批次 8、FP16、SDPA，单解码线程预取；每场一张 RTX A6000，两场并行。
- 女排窗口约 1.001 秒，男排 1.2 秒；使用实际显示 PTS 标注起止，包数与显示帧数一致。女排平均/标称帧率存在约 5 毫秒整场终点差异，未将近似帧率累计为输出时间轴。
- `plan.json` 冻结输入/源码；`protocol.json`（`broadcast-status-diagnostic-v1`）冻结抽样和标签；`results.json` 是本批唯一权威诊断结果。不是正式方法排名或人工准确率基准。
- 样本在看整场预测前固定：片头片尾、分散时点、660–788 秒每 8 秒；73 窗，每窗看 4 帧，助手先写 `samples.json`、`blind-labels-frozen.json`。11 个混合边界/无法判断直播回放窗口标为 UNCERTAIN，全部保留。
- 本批操作定义：SERVICE=真实比赛发球准备/动作，PLAY=接发后真实争球，NO_PLAY=死球、特写、回放、休息等。原训练标签的精确阶段定义未找到，不把本批定义宣称为作者真值。

## 整场运行

| 输入 | 视频流时长 | 窗口数 | 端到端耗时（含加载、解码） | 倍实时 | 模型推理累计 |
|---|---:|---:|---:|---:|---:|
| 美国—日本女排 | 8146.710 秒 | 8139 | 682.34 秒（11:22） | 11.94× | 36.79 秒 |
| 日本—加拿大男排 | 6905.680 秒 | 5755 | 466.14 秒（7:46） | 14.81× | 26.06 秒 |

两场峰值进程 RSS 约 1553 MiB，模型峰值分配显存 475 MiB；nvidia-smi 占用约 853 MiB，两种口径不混用。只保留当前/下一批小图和轻量元数据，主要耗时为解码，不以模型耗时冒充端到端速度。

每 5 分钟写 `resources.jsonl`。两场外层执行会话在后续收取时返回 143，但日志均已写最终 complete；独立校验 244157 / 172642 帧从 0 连续覆盖至最后帧、PTS 区间无空洞、末端匹配视频流时长、概率归一。完整性结论来自文件校验，不依赖外层退出码。

60 秒先导含初始化用时 9.90 秒，优化预处理与作者 processor 最大绝对差 7.16e-7，首窗单窗/批次概率相同。真实续跑检查保留前 16 窗和一条未写完 JSON，恢复后 60 窗全部字段与完整先导一致。单元检查覆盖尾部 1 帧、续跑定位、提前解码失败和连续段导出。

## 画面初筛与失败

73 个样本中 62 个初筛明确，仅 22 个与模型一致（35.5%）：女排 15/32，男排 7/30。**这是助手四帧盲审一致率，未经人工确认，不是正式准确率或整场按时长统计。** 11 个 UNCERTAIN 全部保留；抽样含密集开场段，不能当作整场分布的随机估计。

| 助手初筛 | 模型 NO_PLAY | 模型 PLAY | 模型 SERVICE |
|---|---:|---:|---:|
| NO_PLAY | 19 | 19 | 2 |
| PLAY | 13 | 3 | 0 |
| SERVICE | 2 | 4 | 0 |

代表错误（原图/视频/结果均保留）：

- `women-00`（0 秒城市标志）→ PLAY；`women-01`（119 秒采访）→ SERVICE。
- `women-04/05`（659.66 / 667.67 秒争球）、`men-05`（667.2 秒争球）→ NO_PLAY。
- `women-07`（683.68 秒持球准备）→ NO_PLAY；`men-08`（691.2 秒持球准备）→ PLAY。
- `women-09`（699.70 秒低机位回放）、`men-07`（684 秒底线回放）→ PLAY。

这些输出置信度接近/等于 1，不代表准确。模型没有回放类别，但误判不限于回放，不能只加平滑便认定可用。

## 权重与实现排查

`diagnostics.json` 保存六个代表窗口的 logits、概率和加载信息。FP16+SDPA、FP32+SDPA、FP32+eager 及直接调用作者模块，类别均一致；无 missing/unexpected/mismatched keys。

直接读取 safetensors（绕过 Transformers）后，全模型绝对值大于 100 的参数只有以下 4 个，均为 −7165.625：`classifier.bias[0]`、`classifier.bias[2]`、`classifier.weight[0,186]`、`classifier.weight[2,374]`。见 `raw-weight-inspection.json`、`weight-outliers.json`。FP32 代表 logits 达数百至数千，而 play 类约 −0.03 至 −0.19，解释了异常饱和与头部失衡。**异常原因未知，未证明是训练、发布、故意设置或其他环节造成。**

发现异常后仅读取作者 ZIP 中央目录核验，没有重新下载模型。远端条目 `game-state/3-states/checkpoint/model.safetensors` 为 344940412 字节、CRC32=732033158，与现存文件一致。见 `archive-integrity.json`。这支持异常存在于当前公开文件，不证明训练质量正常。

## 交付、限制与下一步

- 入口：[runtime/README.md](../../../../temporal_events/runtime/README.md)。每场交付 `windows.jsonl`、`status.csv`、`segments.json`、`summary.json`；连续同类段未平滑，不是回合边界。
- `review/index.html` 支持原片、全场状态时间线点击跳转、局部三类概率、错误筛选、人工标签和 approval.json 导出。服务器原片无法访问时，可选择同一 BVID 的本地文件。
- JS 语法、数据/媒体链接及完整覆盖检查通过；环境未提供浏览器，未声称完成实际浏览器交互验收。
- 人类审阅明显错误后，若继续追求可靠状态，优先取得可信分类头/完整 checkpoint，再重评。当前不静默修补异常值或启动训练；更换方法/标签/测试集应另立版本。STES 保持原边界。
- 共享资产台账追加异常提示，原始模型保留。

## 数据与审阅路径

- 归档：`/share/XiaoYiFei/volley_data/Archived/eval/20261201_temporal_events_broadcast_status/`。
- 审阅：上述目录 `review/index.html`；`review/approval.json` 为 pending，未替用户验收。
- 先导失败日志、两场全部输出、六窗排查、73 样本及不确定项均保留；实验数据/图片不入 Git，代码、任务和本记录入库。
