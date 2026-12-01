# data_prep 模块（现态快照）

> 本文件只描述当前生效状态，严格控制在 80 行以内。详细设计、演进与实验证据均放在 `.agents/notes/` 中，这里只放链接。

## 职责与边界

- **负责**：比赛与训练视频、已有比赛记录和外部数据集的获取、整理与预处理；来源、比赛身份、录像版本与已有标注的关联、清洗、格式转换及既有数据间的对齐（对应方向 0，服务 A/B 两条功能主线）。
- **不负责**：从视频画面中自动识别时间区间、事件、球员状态、球路或人体姿态（由对应视觉分析模块负责）。

## 当前唯一有效入口

公开文件使用 `runtime/fetch_volley3d.py`：支持 `--directory <共享目录> --workers 12`，其他公开文件可传 `--name / --url / --expected-bytes`，非 ZIP 用 `--format raw`，分段大小可用 `--chunk-mib` 调整。B 站比赛使用 `runtime/fetch_bilibili.py --manifest <清单JSON> --directory <共享目录> --workers 3`，由 `external-data/data_prep/video-tools/bin/python` 执行。

官方 VIS 使用 `runtime/fetch_vis.py --plan <配置JSON> --directory <原始目录>`；`runtime/inspect_vis.py --raw <原始目录> --output <派生目录>` 解析与诊断。配置及两场数据见[官方数据先导](../.agents/notes/experiments/data_prep/2026-12-01-official-match-alignment.md)。

## 关键目录与文件

- `runtime/fetch_volley3d.py`：按有效区间记录进度，完成后检查总大小及 ZIP 中央目录并自动更新状态。
- `runtime/extract_volliq_prefix.py`：从连续 ZIP 前缀提取 M1/AN01 样本，验证条目 CRC；不能将样本当作完整包。
- `runtime/test_fetch_volley3d.py`：本机 Range 服务验证连续/稀疏断点恢复、拒绝错误响应。
- `runtime/fetch_bilibili.py`：免登录直连下载指定分 P，默认普通 1080p H.264+AAC；下载前按 `--min-duration`（默认 1800 秒，可设 0 关闭）过滤短附片，支持断点续传、`ffprobe` 记录媒体参数，并生成状态、来源与本地浏览页。
- B 站入口依赖已准备的 `yt-dlp 2026.11.23` 与系统 `ffmpeg/ffprobe`；已有 `match.mp4` 会直接跳过下载并刷新参数记录。
- `runtime/byebyeace_batch_20261201.json`：五场约两小时比赛的冻结清单；第 0 阶段来源调查、共享素材与验证状态见[录像记录](../.agents/notes/implemented/data_prep/2026-12-01-match-video-collection.md)。
- 共享高成本外部资产统一登记于 `/share/XiaoYiFei/volley_data/shared_assets/`。
- `runtime/sample_vis_video.py` 按冻结清单抽帧（Pillow、ffmpeg）；`runtime/build_vis_review.py --experiment <目录>` 和 `vis_review.html` 生成离线检索/锚点审阅页，候选偏移不是精确对齐结果。

## 当前已知限制与约束

- 探索期不强制为下游各模块锁定统一的数据格式，优先围绕实际调研与原型需求整理可用素材。
- VIS 回合/动作时钟不可直接混用；两场已查同场身份与局间保留，精确对齐和人类验收待完成，见[关联任务](../.agents/tasks/official-match-alignment.md)。
- `.part` 可能是稀疏文件，进度只看对应 `.status.json` / `.ranges.json`；同一包不能同时启动两个下载器。
- 当前 VolliQ 与 Volleyball 全量包仍在后台下载；样本原生帧率未核定，不能用于物理速度评价。
- 下载与样本来源：[资源记录](../.agents/notes/implemented/2026-12-01-volley3d-resources.md)；实现验证：[运行记录](../.agents/notes/implemented/2026-12-01-volley3d-runtime.md)。

## 关联权威文档

- 整体框架与方向职责：[2026-12-01-project-framework.md](../.agents/notes/implemented/2026-12-01-project-framework.md)
- 比赛录像首批采集已结项：[任务归档](../.agents/tasks/_archived/match-video-collection.md)；素材复用入口见上方录像记录。
