---
status: partial
module: temporal_events
date: 2026-12-01
tier: minor
task: temporal-events-research.md
---

# VNL-STES 与 volleyball_analytics 运行准备

## 范围与当前结论

用户于 2026-12-01 要求做好记录并尝试让两个候选项目运行，为后续研究准备。本记录负责环境、适配与可运行边界；研究动机与最初资料来源见[候选调研记录](../../proposed/temporal_events/2026-12-01-vnl-stes-volleyball-analytics.md)。

当前为工程运行准备，不是正式方法对比或质量验收。两个环境与最小入口已可使用：VNL-STES 已通过 CPU/GPU 前向与反向传播；volleyball_analytics 的作者 VideoMAE 权重已下载，CPU/GPU 视频推理通过。记录标为 `partial`，因为 STES 尚无任务 checkpoint、完整训练与正式效果验证均未完成。

## 唯一运行入口

- [runtime/README.md](../../../../temporal_events/runtime/README.md)：环境重建、运行命令和已知边界。
- [run.sh](../../../../temporal_events/runtime/run.sh)：调用相应环境，默认单张 GPU，关闭 W&B 与 Hugging Face 联网。
- [prepare_sources.py](../../../../temporal_events/runtime/prepare_sources.py)：从固定 Git 版本重建模块内运行副本，应用可审阅补丁。原始 `external-data` 仓库保留原样。
- [fetch_game_state.py](../../../../temporal_events/runtime/fetch_game_state.py)：从作者公开权重 ZIP 分段获取推理文件。

## 环境与改动

两个环境分别在 `external-data/temporal_events/envs/{spot,analytics}/`，只读继承 `/data1/XiaoYiFei/miniconda3/envs/hair-gs` 中的 Python 3.10.19、PyTorch 2.7.1+cu118 与 torchvision 0.22.1+cu118；新增依赖写入各自环境。本轮未修改基础环境。宿主机驱动为 550.67，使用一张 RTX A6000；沙箱看不到 GPU 不代表宿主机 GPU 故障。

运行副本在 `temporal_events/runtime/_upstream/`，仅补丁与适配脚本入库。具体版本沿用来源记录：spot `bbaa249c285c6bc133b091e50e6da2bf4ed42a39`，ML 子模块 `18f7bc9b0670cb0bf89484d2be351bd1a9c8538c`。

1. STES 上游使用 `timm.layers`，尝试 timm 0.6.13 后实际失败，固定为 1.0.22。添加骨干预训练开关，使随机 smoke 和完整 checkpoint 加载可以离线运行；GSM 填充改为跟随输入的设备及 dtype。
2. analytics 包入口引用缺失的 `training.trainer`，运行副本移除此导入；不伪造训练器。代码还使用了 Python 3.11 的 `StrEnum`，在 Python 3.10 下通过 StrEnum 0.4.15 回移包适配。VideoMAE 的 CPU 路径改用 float32，CUDA 保留 float16，预处理 dtype 跟随模型。
3. analytics 上游 `classify()` 会将内部异常转成 UNKNOWN；验证入口直接调用会抛异常的预处理和推理步骤，避免用退出码 0 掩盖运行失败。
4. 作者 STES 推理脚本默认九类，且默认单层 GRU；论文候选为六类、三层。真实 checkpoint 入口要求显式提供类别顺序及结构配置，示例不能代替权重本身的训练配置。

## 已完成的检查

- GPU STES：16 帧演示视频输入，RegNetY-008/GSM + 三层 GRU + 空间头，随机初始化；输出有限、分类概率归一、坐标在归一化范围内，285 组参数得到有限梯度。
- CPU STES：同一结构、16 帧合成输入，前向及反向检查通过。
- VideoMAE 随机小模型：GPU 上完成保存、加载、预处理和 16 帧分类调用检查。
- VideoMAE 作者权重：GPU 完成 64 帧、4 个窗口的离线视频推理；CPU 完成前 16 帧推理。模型加载无缺失权重报错。GPU 四个窗口输出依次为 NO_PLAY、SERVICE、SERVICE、SERVICE，置信度均为 1.0；这只是实际运行输出，饱和置信度不代表准确，尚无人工真值。
- 原始失败日志保留，补丁可以反向检查通过，入口脚本语法检查通过；两个环境均通过 `pip check`。新增依赖的精确版本记录为 `runtime/{spot,analytics}-overlay.freeze.txt`，重建脚本将其作为约束使用。

## 资产与运行现场

- 原始运行现场：`experiments/20261201_temporal_events_runtime_smoke/`；完成后归档至 `/share/XiaoYiFei/volley_data/Archived/eval/20261201_temporal_events_runtime_smoke/`，本地运行目录清理。输入为仓库演示 GIF 导出的 64 帧 MP4（25 FPS，720×480），带上游覆盖图层，仅用于检查运行。JSON 中保留最初调用路径，归档内的对应相对文件可直接查看。
- [离线审阅页](/share/XiaoYiFei/volley_data/Archived/eval/20261201_temporal_events_runtime_smoke/review/index.html)包含输入视频、模式、设备与状态分类输出。没有人类质量批准，本次不请求效果验收，也不创建虚假的 approval。
- 作者状态模型来源：README 的公开 Drive 文件 `18vtJSLIpaRHOlvXNmwvSd9stYYAEsMcK`；ZIP 为 956,873,398 字节，其中优化器状态占大部分，推理文件压缩后约 320 MB。
- 共享资产：`/share/XiaoYiFei/volley_data/shared_assets/temporal_events/volleyball_analytics/game_state/`，已包含模型、预处理配置、类别配置和来源 JSON；ZIP 解压的 CRC 检查通过。已登记共享根台账及 `temporal_events/README.md`，再次执行下载脚本会复用现有完整资产。
- 最初完整下载的中断片段保留在 `/data1/XiaoYiFei/myTmp/volley-runtime/game-state-full-download.part`；它不是完整 ZIP。依赖安装尝试日志和 StrEnum/timm 首次失败日志随运行现场归档。

## 未完成与后续边界

- VNL-STES 尚无公开任务 checkpoint；README、项目页与 [Releases](https://github.com/hoangqnguyen/spot/releases) 未提供已确认的权重下载。随机网络可运行不等于已具备排球事件识别能力；下一步需取得训练权重或准备数据后训练。
- 当前未复现完整训练、统一评测、GUI/数据库及全套检测系统，也未建立从窗口类别到回合边界的可靠规则。
- 状态分类模型可直接本地推理；下一步应换用干净比赛视频与人工真值，核查帧采样、覆盖图层影响和窗口边界，建立回放过滤与回合切分方案。
- TeX 原始源码获取仍待新的公开来源或作者提供。
