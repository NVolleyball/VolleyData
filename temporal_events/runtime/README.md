# 候选项目最小运行入口

本目录为 `temporal_events` 提供 VNL-STES 与 volleyball_analytics 的模型运行准备。原始克隆仓库不修改；运行副本来自固定 Git 版本，并应用本目录内可审阅补丁。运行检查与效果验收分开记录。

## 环境与源码

- 两个独立虚拟环境：`external-data/temporal_events/envs/spot`、`external-data/temporal_events/envs/analytics`。
- 当前宿主机只读复用 `/data1/XiaoYiFei/miniconda3/envs/hair-gs` 的 Python 3.10.19、PyTorch 2.7.1+cu118、torchvision 0.22.1+cu118 和基础库；新增依赖写入各自虚拟环境。基础环境删除或升级会影响本入口。
- 本机环境重建：从仓库根执行 `bash temporal_events/runtime/setup_envs.sh`。需要联网及写入项目临时目录；不会升级基础环境。
- 源码副本首次构建：`python3 temporal_events/runtime/prepare_sources.py`。固定版本见脚本。副本已存在时脚本主动停止，以免覆盖调研改动；先将需保留的改动导出成补丁，再移走副本并重建。
- `_upstream/` 为忽略的运行副本；`patches/` 为入库适配。所有临时文件放 `/data1/XiaoYiFei/myTmp/volley-runtime`。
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
  --model-dir /share/XiaoYiFei/volley_data/shared_assets/temporal_events/volleyball_analytics/game_state \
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
  --output /share/XiaoYiFei/volley_data/shared_assets/temporal_events/volleyball_analytics/game_state
```

该脚本从作者 README 中的公开 Drive ZIP 通过 Range 获取模型及两个配置文件，跳过优化器等训练状态，输出 `source.json`。临时稀疏 ZIP 不可作为完整下载包使用；失败时留在专用临时目录，成功后删除。成功下载后，重复运行会通过 source.json 与必要文件的存在性检查复用资产；仍应优先查共享台账。

## 适配与边界

- VNL-STES：固定兼容的 timm；增加是否下载骨干预训练参数的开关，方便离线随机检查或直接加载完整 checkpoint；GSM 填充张量跟随输入设备与 dtype。
- volleyball_analytics：移除包入口对缺失 `training.trainer` 的导入；Python 3.10 通过 StrEnum 回移包兼容；VideoMAE 在 CPU 上用 float32、GPU 上用 float16。没有补造上游缺失的训练器。
- 本模块验证范围是事件网络与比赛状态分类，未启动项目 GUI、数据库服务和全套多模型检测流程。
- STES 最小入口输出逐帧概率与坐标，使用不重叠窗口和尾帧填充，尚未包含官方事件 NMS 或统一评测；VideoMAE 输出固定 16 帧窗口类别，尚未生成稳定回合边界。
- 演示 GIF 含上游标注覆盖，导出的视频只用于验证解码和运行，不能作为准确率测试集。
- 运行日志、失败记录与结果位置见[实施记录](../../.agents/notes/implemented/temporal_events/2026-12-01-runtime-bootstrap.md)。
