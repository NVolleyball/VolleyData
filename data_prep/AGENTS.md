# data_prep 模块（现态快照）

> 本文件只描述当前生效状态，严格控制在 80 行以内。详细设计、演进与实验证据均放在 `.agents/notes/` 中，这里只放链接。

## 职责与边界

- **负责**：比赛与训练视频、已有比赛记录和外部数据集的获取、整理与预处理；来源、比赛身份、录像版本与已有标注的关联、清洗、格式转换及既有数据间的对齐（对应方向 0，服务 A/B 两条功能主线）。
- **不负责**：从视频画面中自动识别时间区间、事件、球员状态、球路或人体姿态（由对应视觉分析模块负责）。

## 当前唯一有效入口

当前入口为 `runtime/fetch_volley3d.py`：VolliQ 默认公开数据包的并发续传，支持 `--directory <共享目录> --workers 12`；其他公开 ZIP 可传 `--name / --url / --expected-bytes`。

## 关键目录与文件

- `runtime/fetch_volley3d.py`：按有效区间记录进度，完成后检查总大小及 ZIP 中央目录并自动更新状态。
- `runtime/extract_volliq_prefix.py`：从连续 ZIP 前缀提取 M1/AN01 样本，验证条目 CRC；不能将样本当作完整包。
- `runtime/test_fetch_volley3d.py`：本机 Range 服务验证连续/稀疏断点恢复、拒绝错误响应。
- 共享高成本外部资产统一登记于 `/share/XiaoYiFei/volley_data/shared_assets/`。

## 当前已知限制与约束

- 探索期不强制为下游各模块锁定统一的数据格式，优先围绕实际调研与原型需求整理可用素材。
- `.part` 可能是稀疏文件，进度只看对应 `.status.json` / `.ranges.json`；同一包不能同时启动两个下载器。
- 当前 VolliQ 与 Volleyball 全量包仍在后台下载；样本原生帧率未核定，不能用于物理速度评价。
- 下载与样本来源：[资源记录](../.agents/notes/implemented/2026-12-01-volley3d-resources.md)；实现验证：[运行记录](../.agents/notes/implemented/2026-12-01-volley3d-runtime.md)。

## 关联权威文档

- 整体框架与方向职责：[2026-12-01-project-framework.md](../.agents/notes/implemented/2026-12-01-project-framework.md)
