# data_prep 模块（现态快照）

> 本文件只描述当前生效状态，严格控制在 80 行以内。详细设计、演进与实验证据均放在 `.agents/notes/` 中，这里只放链接。

## 职责与边界

- **负责**：比赛与训练视频、已有比赛记录和外部数据集的获取、整理与预处理；来源、比赛身份、录像版本与已有标注的关联、清洗、格式转换及既有数据间的对齐（对应方向 0，服务 A/B 两条功能主线）。
- **不负责**：从视频画面中自动识别时间区间、事件、球员状态、球路或人体姿态（由对应视觉分析模块负责）。

## 当前唯一有效入口

涉及共享资产或临时目录的命令先在仓库根加载 `source ./paths.local.sh`；变量约定见根 [AGENTS.md](../AGENTS.md#机器路径约定)。

- 公开数据包：`runtime/fetch_volley3d.py`（支持 `--directory <共享目录> --workers 12`，非 ZIP 用 `--format raw`）。
- B 站比赛录像：`external-data/data_prep/video-tools/bin/python data_prep/runtime/fetch_bilibili.py --manifest <清单JSON> --directory <共享目录> --workers 3`。
- 官方 VIS 数据获取与解析：`runtime/fetch_vis.py --plan <配置JSON> --directory <原始目录>`；`runtime/inspect_vis.py --raw <原始目录> --output <派生目录>`。
- 通用 VNL 纯程序化对齐：`runtime/programmatic_vis_align.py --video <原片> --raw <单场 XML 目录> --output <实验子目录>`，默认版式在 `runtime/layouts/`。输出逐项读数与 PTS、三时间轴、双时钟留出指标、动作粗窗与复核队列。
- 通用管线独立评测、审阅页与自动验收：`runtime/evaluate_programmatic_vis.py`、`build_programmatic_review.py`、`validate_programmatic_vis.py`（各入口参数见 `--help`）。
- 历史先导对齐及审阅页复现：依次运行 `runtime/scoreboard_probe.py`、`runtime/read_scoreboard.py`、`runtime/align_vis_scoreboard.py --experiment <目录>`、`runtime/sample_alignment_windows.py`、`runtime/complete_vis_mapping.py --experiment <目录>`；校验用 `runtime/validate_vis_mapping.py`。结果与协议见[对齐实验记录](../.agents/notes/experiments/data_prep/2026-12-01-vis-mapping-alignment.md)。

## 关键目录与文件

- `runtime/fetch_volley3d.py` / `extract_volliq_prefix.py` / `test_fetch_volley3d.py`：断点续传下载、ZIP 前缀样本提取与本机 Range 测试。
- `runtime/fetch_bilibili.py`、`runtime/byebyeace_batch_20261201.json`：B 站五场约两小时比赛冻结清单与免登录直连下载（依赖 `yt-dlp 2026.11.23` 与 `ffmpeg/ffprobe`）。
- `runtime/fetch_vis.py`、`runtime/inspect_vis.py`：VIS 公开接口获取与字段/统计一致性解析。
- `runtime/scoreboard_probe.py`、`runtime/read_scoreboard.py`、`runtime/align_vis_scoreboard.py`：不依赖官方时间的关键帧比分牌抽取、视觉聚类读数与单调比分匹配。
- `runtime/sample_alignment_windows.py`、`runtime/complete_vis_mapping.py`、`runtime/alignment_review.{html,css,js}`：局部视觉窗口抽帧、三时间轴（视频 PTS / Rally / Action）映射汇总与 SSH 交互式审阅页生成（复制 `review_tools/client.js` 为 `review-client.js`）。
- `runtime/validate_vis_mapping.py`、`runtime/test_alignment_review.cjs`：映射完整性、正式 HTTP 媒体 Range 与隔离副本 Playwright 浏览器校验。
- `runtime/sample_vis_video.py`、`runtime/build_vis_review.py`、`runtime/vis_review.html`：先导阶段抽帧与离线检索审阅入口。
- 共享高成本外部资产统一登记于 `${VOLLEY_DATA_ROOT}/shared_assets/`。

## 当前已知限制与约束

- 探索期不强制为下游锁定统一数据格式，优先围绕实际调研与原型需求整理可用素材。
- 官方 `Rally` 与 `Action` 两条时钟必须分开映射；非发球 `Action.TimeOffset` 普遍晚于视觉触球约 2–3 秒，仅作秒级检索与弱标签索引，不能作逐帧物理触球真值。
- 当前版式覆盖 VNL 底部横向比分牌，通用纯程序化管线已通过 4 场（2 回归 + 2 盲测）人类验收；因 `Action` 时钟由末动作→跳分拟合，预测发球系统性偏晚约 1–2.5 秒，下游切小分须采用非对称前导余量（如提前 5–6 秒）或通过 `AuxiliarySignal` 接入球/人体/哨声/主镜头做局部精修，详见[已实施规格](../.agents/notes/implemented/data_prep/2026-12-01-programmatic-vis-alignment.md)与[四场验证记录](../.agents/notes/experiments/data_prep/2026-12-03-programmatic-vis-alignment.md)。
- `.part` 可能是稀疏文件，进度只看 `.status.json` / `.ranges.json`；同一包不能同时启动两个下载器。
- 当前 VolliQ 与 Volleyball 全量包下载与样本来源见[资源记录](../.agents/notes/implemented/2026-12-01-volley3d-resources.md)与[运行记录](../.agents/notes/implemented/2026-12-01-volley3d-runtime.md)。

## 关联权威文档

- 整体框架与方向职责：[2026-12-01-project-framework.md](../.agents/notes/implemented/2026-12-01-project-framework.md)
- 比赛录像首批采集已结项：[任务归档](../.agents/tasks/_archived/match-video-collection.md)；素材复用见[录像记录](../.agents/notes/implemented/data_prep/2026-12-01-match-video-collection.md)
- 共用审阅服务入口：[review_tools/AGENTS.md](../review_tools/AGENTS.md)
