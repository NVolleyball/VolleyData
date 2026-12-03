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
- 通用 VNL 纯程序化对齐：`runtime/programmatic_vis_align.py --video <原片> --raw <单场 XML 目录> --output <实验子目录> [--camera]`，默认版式在 `runtime/layouts/`。输出比分读数与 PTS、三时间轴、双时钟留出指标、动作粗窗、单帧动画降噪后的复核队列；加 `--camera` 启用纯 CPU 主广角镜头切入小分起点精修（`recommended_clip`）。
- 通用管线评测、审阅页、哨声诊断与自动验收：`runtime/evaluate_programmatic_vis.py`、`evaluate_rally_starts.py`、`diagnose_narrow_whistles.py`、`build_programmatic_review.py`、`validate_programmatic_vis.py`（各入口参数见 `--help`）。
- 历史先导对齐复现：依次运行 `runtime/scoreboard_probe.py`、`read_scoreboard.py`、`align_vis_scoreboard.py`、`sample_alignment_windows.py`、`complete_vis_mapping.py` 与 `validate_vis_mapping.py`。

## 关键目录与文件

- `runtime/fetch_volley3d.py` / `extract_volliq_prefix.py` / `test_fetch_volley3d.py`：断点续传下载、ZIP 前缀样本提取与本机 Range 测试。
- `runtime/fetch_bilibili.py`、`runtime/byebyeace_batch_20261201.json`：B 站五场约两小时比赛冻结清单与免登录直连下载（依赖 `yt-dlp 2026.11.23` 与 `ffmpeg/ffprobe`）。
- `runtime/fetch_vis.py`、`runtime/inspect_vis.py`：VIS 公开接口获取与字段/统计一致性解析。
- `runtime/programmatic_vis_align.py`、`vis_sampling.py`、`vis_reader.py`、`vis_sequence.py`、`vis_clocks.py`、`vis_products.py`、`vis_camera.py`、`layouts/vnl_2023_2024_bottom.json`：通用纯程序化 VNL 对齐、瞬态动画复核降噪与主广角镜头切入起点精修。
- `runtime/build_programmatic_review.py`、`programmatic_review.html`、`rally_start_review.js`、`validate_programmatic_vis.py`、`test_programmatic_vis_align.py`、`test_programmatic_review.cjs`：SSH 审阅页生成、11 项单测、正式 HTTP/Range 与隔离 Chrome 端到端校验。
- 共享高成本外部资产统一登记于 `${VOLLEY_DATA_ROOT}/shared_assets/`。

## 当前已知限制与约束

- 探索期不强制为下游锁定统一数据格式，优先围绕实际调研与原型需求整理可用素材。
- 官方 `Rally` 与 `Action` 两条时钟必须分开映射；中间非发球动作官方录入普遍晚于真实触球约 2–3 秒，小分结束点按“画面跳分 + 1 秒”兜底，**均仅作粗窗与弱标签索引，不能当作逐帧触球或死球真值**，帧级精修留待下游人球联动。
- 主广角镜头切入起点精修已在 4 场 VNL 录像（2 回归 + 2 盲测）上通过人类验收，21 个视觉发球真值点覆盖 `21/21`；但受导播回放/特写晚切影响，偶有切回全景时球已发出，且女排两场约 38%–43% 回合回退至安全非对称窗口（`-5.5 s`）。窄窗哨声已验证不适合作为全自动发球消偏信号。
- 当前版式覆盖 VNL 底部横向比分牌，跨赛事（如挑战者杯）需新增版式 JSON。
- `.part` 可能是稀疏文件，进度只看 `.status.json` / `.ranges.json`；同一包不能同时启动两个下载器。

## 关联权威文档

- 整体框架与方向职责：[2026-12-01-project-framework.md](../.agents/notes/implemented/2026-12-01-project-framework.md)
- 纯程序化对齐规格与验证：[已实施规格](../.agents/notes/implemented/data_prep/2026-12-01-programmatic-vis-alignment.md)、[四场基础验证](../.agents/notes/experiments/data_prep/2026-12-03-programmatic-vis-alignment.md)、[起点精修与降噪验证](../.agents/notes/experiments/data_prep/2026-12-03-rally-start-refinement.md)
- 比赛录像首批采集已结项：[任务归档](../.agents/tasks/_archived/match-video-collection.md)；素材复用见[录像记录](../.agents/notes/implemented/data_prep/2026-12-01-match-video-collection.md)
- 共用审阅服务入口：[review_tools/AGENTS.md](../review_tools/AGENTS.md)
