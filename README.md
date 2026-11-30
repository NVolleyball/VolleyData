# VolleyData

**项目结构、核心原则、人机协作规范与实验生命周期见 [AGENTS.md](AGENTS.md)。**

## 快速入口

| 需求 | 入口 |
|---|---|
| 全局规范与项目地图 | [AGENTS.md](AGENTS.md) |
| 整体框架与六个探索方向 | [整体框架与六个探索方向](.agents/notes/implemented/2026-12-01-project-framework.md) |
| 当前活跃任务与推进脉络 | [.agents/tasks/](.agents/tasks/README.md) |
| 设计提案、落地规格与实验档案 | [.agents/notes/](.agents/notes/README.md) |
| 文档标准模板 | [.agents/notes/templates/](.agents/notes/templates/) |
| 冷数据归档与共享资产 | `/share/XiaoYiFei/volley_data/` |

## Git 管理约定

- **跟踪**：`AGENTS.md`、`README.md`、`.gitignore`、`.claude/settings.json`、`.agents/` 以及各代码模块的源码、测试与文档。
- **不跟踪**：`experiments/`、`external-data/`、运行日志、大二进制/模型/媒体文件、凭据与本地个人配置（`.claude/settings.local.json`）。
