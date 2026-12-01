---
status: implemented
module: pose_motion
date: 2026-12-01
tier: minor
task: wham-video-runtime.md
---

# WHAM 视频运行环境与入口

## 范围

用户要求实际跑通 WHAM + SMPL，并优先使用官方示例；没有官方示例时才抽取 VNL 5–10 段。官方包已取得，因此本轮固定 README 指定的 `IMG_9732.mov` 和带标定的 `drone_video.mp4`，不将普通人物示例的表现外推为排球比赛效果。

本记录维护环境、来源与入口；运行数值由[官方示例实验记录](../../experiments/pose_motion/2026-12-01-wham-official.md)维护，人工判断以各报告 `approval.json` 为准。两个官方视频的相机坐标与世界坐标全流程均已跑通，包括真实 DPVO 和完整网格视频；工程交付完成，质量尚未人工验收。

## 代码、资产与环境

- 上游 WHAM：`2b54f7797391c94876848b905ed875b154c4a295`；ViTPose：`d5216452796c90c6bc29f5c5ec0bdba94366768a`。只读来源为 `external-data/volley3d/repos/WHAM/`，运行副本为 `external-data/volley3d/runtime/WHAM/`。
- 主权重复用共享 `volley3d/models/wham_vit_bedlam_w_3dpw.pth.tar`；SMPL 复用 `volley3d/body_models/smpl/` 和辅助回归器；默认 neutral。
- 视频前端使用官方脚本指定的 YOLOv8x、ViTPose-H multi-coco、HMR2a，另有 DPVO 权重和 `examples.tar.gz`；共享目录 `volley3d/wham_video/`。每项 `.source.json` 保存来源与大小，失败日志和断点保留。
- Drive 单连接很慢，三个前端模型在核对已下载有效区间后转用固定 `lithiumice/wham_data@29fe646d48fd966b2b6bf3f764f1f99ef7e3bee0` 镜像。为避免跨来源拼接错误，切源完成后验证镜像 LFS 内容标识；这是此次切源所需的一次校验，不引入通用逐文件哈希制度。
- 环境：`external-data/volley3d/envs/wham/bin/python`，基于现有 `hair-gs` Python 3.10 / PyTorch 2.7.1+cu118 / torchvision 0.22.1+cu118 的独立覆盖 venv；不改基础环境或其他模块 core 环境。
- `setup_wham.sh` 固定基础 Python 依赖；MMCV 1.3.9、timm 0.6.13、ultralytics 8.3.40、NumPy 1.26.4、OpenCV 4.10.0.84、smplx 0.1.28。仅使用 ViTPose 所需纯 Python MMCV 路径，不依赖 mmcv-full 的额外算子。
- PyTorch3D 0.7.9 从官方 tag 的必要 Python/CUDA 源码重新编译，解决机器既有二进制与 PyTorch ABI 不一致；源码树清单在运行目录 `pytorch3d-tree.json`。实际 CUDA 渲染检查已通过。
- torch-scatter 2.1.2 官方 wheel 不适配本机 glibc，已改为源码编译。原生扩展使用 CUDA 11.8、A6000 `TORCH_CUDA_ARCH_LIST=8.6`，DPVO 使用其固定子模块及 Eigen 3.4.0。
- 安装临时文件与缓存放 `/data1/XiaoYiFei/myTmp/wham-runtime/`。完整安装/失败现场保存在本次实验目录。

## 运行入口与缓存

已有环境可直接运行。首次重建先执行 `bash pose_motion/runtime/setup_wham.sh`；该脚本只安装基础 Python 依赖，原生扩展按下述已验证配置编译：

- 准备官方 [Eigen 3.4.0](https://gitlab.com/libeigen/eigen/-/archive/3.4.0/eigen-3.4.0.tar.gz) 到 `external-data/volley3d/runtime/eigen-3.4.0/`，再执行 `prepare_wham.py`。不要以系统 Eigen 3.3.7 替代：其编译可成功，但本机实际 Lie 群 CUDA 运算会阻塞。
- 编译环境使用 `CUDA_HOME=/usr/local/cuda-11.8`、`TORCH_CUDA_ARCH_LIST=8.6`、`MAX_JOBS=6`、`TMPDIR=/data1/XiaoYiFei/myTmp/wham-runtime`。以下 pip 均使用 `external-data/volley3d/envs/wham/bin/python -m pip`，避免写入基础环境。
- 源码安装 `pip install --no-deps --no-build-isolation --no-binary=torch-scatter torch-scatter==2.1.2`；随后 `pip install --no-deps --no-build-isolation external-data/volley3d/runtime/WHAM/third-party/DPVO`，使用运行副本中已适配的固定子模块。
- 从 [PyTorch3D v0.7.9](https://github.com/facebookresearch/pytorch3d/tree/v0.7.9) 源码安装，额外设置 `FORCE_CUDA=1 CUB_HOME=/usr/local/cuda-11.8/include`。本次构建目录为 `external-data/volley3d/runtime/pytorch3d-build-source/`，保存全部 `pytorch3d/` 包源码和构建必需文件；可选 trainer 资料未完整获取，不将其视为完整上游仓库或验证范围。
- 实测验证包括 PyTorch3D CUDA 渲染、DPVO Lie 群 exp/inv/act 和两段完整视频。基础覆盖依赖清单在实验目录 `environment-overlay.txt`；安装日志保留用于解释与基础环境的组合。

```bash
python3 pose_motion/runtime/fetch_wham_assets.py --mirror
python3 pose_motion/runtime/prepare_wham.py
CUDA_VISIBLE_DEVICES=4 external-data/volley3d/envs/wham/bin/python pose_motion/runtime/run_wham.py \
  --video /share/XiaoYiFei/volley_data/shared_assets/volley3d/wham_video/examples/IMG_9732.mov \
  --output experiments/新的实验目录/img9732-local --mode local
```

`run_wham.py` 调用官方 `demo.py`，保存原始 `wham_output.pkl`、预处理缓存和官方网格视频；检查非空人物、有限值、帧号范围、6,890 顶点、完整解码帧数，并额外保存相机坐标 31 关节以及 COCO 顺序手腕/脚踝 NPZ。`--mode global` 强制检查 SLAM 可导入，不允许官方 demo 的宽泛 except 静默降级。

`wham_slam.py --video … --output … [--calib …]` 可独立计算官方 DPVO 轨迹；与同视频已完成运行的 tracking 缓存一起传给 `run_wham.py --mode global --tracking-cache … --slam-cache …`，避免重复人体前端计算。复用时核对输入视频和缓存完成状态；local 与 global 使用不同输出目录。

`build_wham_review.py --experiment experiments/<id>` 为完成的各次运行生成原视频/输出同步审阅页，复制共用保存客户端，注册到现有 SSH 审阅服务；人工判断留在每次运行的 `review/approval.json`。

## 显式适配与边界

- 运行副本补丁由 `prepare_wham.py` 生成，完整差异在 `compatibility.patch`：旧 checkpoint 的显式 pickle 加载、学习参数缺失检查、PyTorch C++ 类型与 Cholesky API、NumPy 旧别名。原始仓库保持不变。
- 修复 `CustomDataset` 对中途入镜轨迹误取视频开头相机角速度的问题：改为按该轨迹实际 `frame_id` 索引。第 500 帧开始的短轨迹通过专门对齐检查，保留 `camera-frame-alignment-check.json`。
- 依赖补齐 `imageio-ffmpeg` 后完成输出视频；官方渲染器改变进程 locale 后，包装器统一显式 UTF-8 写中文运行记录。首次失败记录与渲染前输出保留，修复后复用前端缓存，未删失败样本。
- `--validate-only` 只复核已有产物，其 `elapsed_seconds` 为验证耗时，不能用于报告模型推理速度。
- 共用审阅客户端为逐帧定位加入亚帧浮点容忍，解决 30 / 29.97 fps 视频的浏览器时间量化导致前进按钮偶尔停在原帧；四份隔离审阅副本通过播放、定位、前后逐帧及审批保存/刷新检查。
- WHAM 默认忽略 `smpl.betas/global_orient/body_pose/J_regressor_eval` 等状态，检查学习参数时保留该官方规则；不将其当成缺失网络权重。
- 默认 flip evaluation 开启，Temporal SMPLify 关闭；不更换为其他检测/姿态模型。
- local 输出只能解释为相机坐标恢复。global 输出依赖单目 DPVO 与 WHAM，不是球场标定或真实尺度精度验证。即使为 SLAM 提供标定，官方人体投影仍沿用自身 CLIFF 焦距估计。
- 工程成功、帧覆盖、有限值均不等于姿态质量通过；无真值，不生成正式精度分数。
