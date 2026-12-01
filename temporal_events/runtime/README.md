# 候选项目最小运行入口

涉及外部路径的命令先在仓库根执行 `source ./paths.local.sh`，配置说明见根 [README.md](../../README.md#本机路径配置)。

本目录为 `temporal_events` 提供 VNL-STES 与 volleyball_analytics 的模型运行准备。原始克隆仓库不修改；运行副本来自固定 Git 版本，并应用本目录内可审阅补丁。运行检查与效果验收分开记录。

## 整场转播状态入口

`analytics-stream` 已在两场完整 VNL 转播上运行并完成时间轴校验，但输出不能作为可靠状态标签。后续作者固定视角示例基本正常，新旧预处理均复现“示例好、目标转播差”，支持适用域不匹配；按用户标准停止投入当前现成模型，不再将大参数直接等同于权重损坏。详见[作者示例对照](../../.agents/notes/experiments/temporal_events/2026-12-01-author-examples.md)。

```bash
bash temporal_events/runtime/run.sh analytics-stream \
  --video /绝对路径/match.mp4 \
  --model-dir "${VOLLEY_DATA_ROOT}/shared_assets/temporal_events/volleyball_analytics/game_state" \
  --batch-size 8 --window-frames 30 --verify-upstream \
  --output-dir experiments/自己的实验目录/比赛名
```

- 默认覆盖整场；`--start-seconds`、`--duration-seconds` 可限定片段。每 30 源帧均匀抽取 16 帧（29.97 fps 约 1.001 秒，25 fps 为 1.2 秒），尾窗补末帧。保留作者 RGB、cv2 224×224 缩放和归一化；单解码线程预取下一批，模型 FP16 + SDPA 批处理；CPU 为 FP32。
- 时间来自 ffprobe 的显示 PTS，当前要求包数与显示帧数一一对应；这已在两场 H.264 输入上核验。输出 `windows.jsonl` 保存三类概率、帧号和起止秒数，`status.csv` 方便绘图，`segments.json` 仅合并相邻同类，不做平滑、不代表回合边界。
- 每批落盘，`progress.json` 记录进度，每 5 分钟写 `resources.jsonl`；同一命令加 `--resume` 续跑，自动截去最后未写完整的 JSON 行，拒绝配置不一致。全窗已存但汇总未写时可恢复导出，不补造历史耗时。
- `summary.json` 区分运行完成与 `quality_approved: false`；耗时和速度以本次实际新处理部分为准。保持同一权重目录内容不变再续跑。
- 两场同时各用一张 RTX A6000，实测约 12× / 15× 实时，峰值进程内存约 1.52 GiB，模型峰值分配显存约 0.46 GiB；GPU 速度不代表整个流程速度，当前主要耗时是解码。
- `status_review.py prepare|build --experiment <目录>` 提供本次固定样本及时间线审阅；`prepare` 使用本次两场/时点清单，必须在看预测前运行且勿覆盖已标样本。`build` 读取该实验 `plan.json`、`samples.json`、两场完整输出并复制共用 `review-client.js`。按 [共用审阅工具](../../review_tools/AGENTS.md) 注册报告后，通过 SSH HTTP 入口播放与跳转，人工决定直接保存到远程 `review/approval.json`；本地导出仅作为备用。
- `diagnose_analytics.py --experiment <目录>` 检查原作者路径、FP16/FP32 与 SDPA/eager；不修补、不重映射权重。`test_stream_analytics.py` 验证尾窗、时间连续、解码失败和恢复规则。

## 作者示例诊断

在 analytics 环境运行 `author_examples.py prepare|infer|controls|report --experiment <目录>`。先准备 `plan.json`，`prepare` 生成抽帧，再在读取预测前冻结 `blind-labels.json`；`infer` 比较四种配置，`controls` 复核此前六个转播失败窗，`report` 生成结果与审阅页。`infer --variant <名称>` 可补跑新配置，拒绝覆盖已有配置。此脚本限定本批作者示例与协议，不能当作通用评测器。原视频优先复用共享 `author_examples/`；缺失时用 `fetch_author_example.py` 获取。HTTP 注册与人工保存遵循共用审阅约定。

## 环境与源码

### Volleylitics 基础试跑

`bash temporal_events/runtime/setup_volleylitics.sh` 准备独立 `envs/volleylitics` 环境及固定源码 `9d19566408a477fe7f9e372ceae35c301aceade9`，只读继承`${VOLLEY_BASE_PYTHON}` 所属基础环境的 Python/PyTorch。新增依赖固定于 `volleylitics-overlay.freeze.txt`。需要联网时可设置 `PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple`；本机直连该域名明显快于代理下载。

模型复用 `${VOLLEY_DATA_ROOT}/shared_assets/temporal_events/volleylitics/models/`，来源为作者 [Hugging Face 模型库](https://huggingface.co/GYdevy/Volleylitics-models)，冻结版本 `fe472c30704e2b12494f466f92ecb395379f7eaa`，来源及文件大小见共享目录 `source.json`。GitHub 仓库本身没有权重；不以随机模型替代。

```bash
# 四段作者公开音频的 DSP / 真实哨声 CNN 检查
bash temporal_events/runtime/run.sh volleylitics-smoke \
  --output experiments/<本轮实验目录>

# 原版回合管线；路径相对于 VolleyData 根，输出必须显式指定实验目录
bash temporal_events/runtime/run.sh volleylitics \
  --video /绝对路径/有声比赛视频.mp4 --match-id sample \
  --calibration /绝对路径/calibration.json \
  --output-root /绝对路径/experiments/<本轮实验目录>/pipeline \
  --device gpu --skip-heatmap
```

`volleylitics` 使用原版源码，可通过 `--whistle-model`、`--rally-model`、`--ball-model` 覆盖默认共享权重。需主机 GPU 权限；CPU 可用 `--device cpu`。`--skip-heatmap` 只跳过落点热图，回合辅助球检测仍运行。原版管线仍会在第三方副本下创建忽略的 `output/.cache`。主输出通过 `--output-root` 隔离。

本机系统 FFmpeg 4.2.7 不支持上游自动选用的 NVENC `-preset p1`。隔离环境使用 `imageio-ffmpeg==0.6.0` 自带的 FFmpeg 7.0.2，通过环境 `bin/ffmpeg` 链接置于 PATH 首位；该二进制不提供 NVENC，上游自然选择 `libx264`，不改系统与作者源码。已有检测结果可追加 `--resume-after-review` 恢复切片；此参数名不意味着已完成人工审批，正式决定仍以审阅 `approval.json` 为准。

球场标定需 `img_pts` 四点及 `net_left_x`、`net_right_x`、`net_y_img`；不能将其他机位标定直接用于新视频。官方 GUI 标定需要桌面，本批由助手基于实际帧图手工标定。音频检查为独立一秒片段分类，不等同整场哨声事件评测。

`python3 temporal_events/runtime/volleylitics_report.py --experiment <目录>` 仅用于本批 `match27-smoke` 的冻结结构：需要 `audio-results.json`、`author-reference.json`、`input.mp4` 链接及完整管线输出；报告按共用审阅入口注册，人工结论存入 `review/approval.json`。不是通用评测器。

### VNL 整场验证与官方逐分对照

```bash
CUDA_VISIBLE_DEVICES=0 bash temporal_events/runtime/run.sh volleylitics-vnl \
  --experiment experiments/20261201_temporal_events_volleylitics_vnl --match 16121
CUDA_VISIBLE_DEVICES=1 bash temporal_events/runtime/run.sh volleylitics-vnl \
  --experiment experiments/20261201_temporal_events_volleylitics_vnl --match 18949
external-data/temporal_events/envs/volleylitics/bin/python \
  temporal_events/runtime/volleylitics_vnl_report.py \
  --experiment experiments/20261201_temporal_events_volleylitics_vnl
```

先冻结 `plan.json`（两场路径、时长、首局网高近似、上游 commit、共享模型路径、批量与审阅语义），再执行；本批配置随实验归档，不硬编码在生产入口。检测调用上游原函数，5 fps 顺序解码、ResNet 批量 128、球检测批量 32；原阈值与合并逻辑不变，不向推理传入官方数据，不按官方分局截取。仅调用回合检测，不执行切片转码或落点热图。

输出每场 `whistles.json`、完整 `timeline.npz`、`rallies.json`、`hitl.json`、`summary.json`；相同命令复用完成阶段，配置变更拒绝续跑。视觉扫描中断需重跑该视觉阶段，不能宣称逐批断点恢复。整场帧数按实际视频流时长核验；每 5 分钟记录资源与阶段，日志保存上游进度。全场音频 DSP 沿用上游整段 STFT，内存需求显著高于视频批处理。

报告为该批冻结结构服务，不是统一评测器；复制已验收的官方映射到实验 `reference/`，显示 Rally 起止、Action 发球映射、21 个视觉发球锚点及全量预测。时间重叠仅作浏览关联，不当作正确率。页面仅展示 1 fps 概率曲线，原始 5 fps 概率完整保留。使用原片相对链接与 HTTP Range，不重复转码。

`test_volleylitics_vnl_review.cjs <Playwright模块> <Chrome路径> <隔离报告URL> <证据目录>` 检查两场末段播放、全部列表、锚点筛选、条目草稿、远程保存刷新和窄屏布局，强制 URL 为 `volleylitics-vnl-test`。正式报告注册为 `volleylitics-vnl`，审批留 `pending` 等待用户审阅。

### 原有 spot / analytics 环境

- 两个独立虚拟环境：`external-data/temporal_events/envs/spot`、`external-data/temporal_events/envs/analytics`。
- 当前宿主机只读复用 `${VOLLEY_BASE_PYTHON}` 所属基础环境的 Python 3.10.19、PyTorch 2.7.1+cu118、torchvision 0.22.1+cu118 和基础库；新增依赖写入各自虚拟环境。基础环境删除或升级会影响本入口。
- 本机环境重建：从仓库根执行 `bash temporal_events/runtime/setup_envs.sh`。需要联网及写入项目临时目录；不会升级基础环境。
- 源码副本首次构建：`python3 temporal_events/runtime/prepare_sources.py`。固定版本见脚本。副本已存在时脚本主动停止，以免覆盖调研改动；先将需保留的改动导出成补丁，再移走副本并重建。
- `_upstream/` 为忽略的运行副本；`patches/` 为入库适配。所有临时文件放 `${VOLLEY_TMP_ROOT}/volley-runtime`。
- GPU 运行需要主机设备访问权限；当前 Codex 沙箱默认无法看到 NVIDIA 设备，须在允许访问主机 GPU 的执行环境运行。

## 使用

在仓库根目录运行，`--output` 指向本轮 `experiments/` 内的文件。脚本默认使用单张 GPU 0，尊重调用者指定的 `CUDA_VISIBLE_DEVICES`；默认禁用 W&B 及 Hugging Face 联网。

```bash
# 真实 STES 网络：随机权重、前向/反向传播检查（加 --video 可验证解码）
bash temporal_events/runtime/run.sh spot --smoke \
  --output experiments/20261201_temporal_events_runtime_smoke/spot-smoke.json

# VideoMAE：小型随机模型验证包导入、模型加载、预处理与分类调用
bash temporal_events/runtime/run.sh analytics --smoke \
  --output experiments/20261201_temporal_events_runtime_smoke/analytics-smoke.json

# 作者的状态分类模型：输入为本地视频；本入口默认只处理前 64 帧
bash temporal_events/runtime/run.sh analytics \
  --model-dir "${VOLLEY_DATA_ROOT}/shared_assets/temporal_events/volleyball_analytics/game_state" \
  --video /绝对路径/视频.mp4 --max-frames 64 \
  --output experiments/20261201_temporal_events_runtime_smoke/analytics-video.json
```

可用 `--device cpu` 改用 CPU。输出 JSON 会记录模式、类别、输入、窗口范围、设备和运行耗时；`quality_approved` 始终为 false。`--smoke` 明确使用随机模型，禁止同时指定训练权重。没有真实权重时不能宣称动作识别可用。

VNL-STES 当前尚未取得官方任务 checkpoint。取得后，使用以下入口，必须根据该权重训练配置提供类别顺序和结构；`spot-config.example.json` 只是六类/三层 GRU 的示例，不能据此猜测其他 checkpoint。

```bash
bash temporal_events/runtime/run.sh spot \
  --checkpoint /绝对路径/checkpoint.pt \
  --config /绝对路径/对应训练配置.json \
  --video /绝对路径/视频.mp4 --max-frames 64 \
  --output experiments/20261201_temporal_events_runtime_smoke/spot-video.json
```

## 权重获取

优先复用共享资产台账。仅当模型未准备时，使用 analytics 环境执行：

```bash
external-data/temporal_events/envs/analytics/bin/python \
  temporal_events/runtime/fetch_game_state.py --workers 8 \
  --output "${VOLLEY_DATA_ROOT}/shared_assets/temporal_events/volleyball_analytics/game_state"
```

该脚本从作者 README 中的公开 Drive ZIP 通过 Range 获取模型及两个配置文件，跳过优化器等训练状态，输出 `source.json`。临时稀疏 ZIP 不可作为完整下载包使用；失败时留在专用临时目录，成功后删除。成功下载后，重复运行会通过 source.json 与必要文件的存在性检查复用资产；仍应优先查共享台账。

## 适配与边界

- VNL-STES：固定兼容的 timm；增加是否下载骨干预训练参数的开关，方便离线随机检查或直接加载完整 checkpoint；GSM 填充张量跟随输入设备与 dtype。
- volleyball_analytics：移除包入口对缺失 `training.trainer` 的导入；Python 3.10 通过 StrEnum 回移包兼容；VideoMAE 在 CPU 上用 float32、GPU 上用 float16。没有补造上游缺失的训练器。
- 本模块验证范围是事件网络与比赛状态分类，未启动项目 GUI、数据库服务和全套多模型检测流程。
- STES 最小入口输出逐帧概率与坐标，使用不重叠窗口和尾帧填充，尚未包含官方事件 NMS 或统一评测；VideoMAE 输出固定 16 帧窗口类别，尚未生成稳定回合边界。
- 演示 GIF 含上游标注覆盖，导出的视频只用于验证解码和运行，不能作为准确率测试集。
- 运行日志、失败记录与结果位置见[实施记录](../../.agents/notes/implemented/temporal_events/2026-12-01-runtime-bootstrap.md)。
