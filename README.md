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
| 冷数据归档与共享资产 | `${VOLLEY_DATA_ROOT}/` |

## 本机路径配置

首次使用时，将 [paths.example.sh](paths.example.sh) 复制为仓库根目录的 `paths.local.sh`，填写本机绝对路径。已有配置时直接编辑，不覆盖已有值。

```bash
cp paths.example.sh paths.local.sh
# 编辑 paths.local.sh，填写本机路径后再执行：
source ./paths.local.sh
```

四个变量的定义以模板为准：共享资产和归档分别位于 `${VOLLEY_DATA_ROOT}/shared_assets/` 与 `${VOLLEY_DATA_ROOT}/Archived/eval/`；临时目录、图文文档库和基础 Python 分别由其余三个变量指定。配置只指向已有位置，不创建数据、安装环境或下载模型；基础 Python 仍须满足各模块既有版本约束。

相关命令在仓库根运行，先加载配置，再使用原有入口。例如：

```bash
source ./paths.local.sh
external-data/volley3d/envs/core/bin/python ball_interaction/runtime/run.py \
  --video "${VOLLEY_DATA_ROOT}/shared_assets/<视频相对路径>" \
  --output experiments/<实验目录>/wasb
```

`source` 仅对当前 Shell 及子进程生效；Agent 每次独立 Shell 调用都应在同一次调用中先加载配置。Python 与 Shell 入口不自动读取配置文件，只使用所需的环境变量；显式命令行路径优先于配置推导的默认值。

文档中的 `${VOLLEY_*}` 是路径记法，Markdown 不会自动展开。Claude Code 的本机目录授权填写在 `.claude/settings.local.json`，使用实际路径，不假定权限配置会展开变量。

## Git 管理约定

- **跟踪**：`AGENTS.md`、`README.md`、`.gitignore`、`.claude/settings.json`、`.agents/` 以及各代码模块的源码、测试与文档。
- **不跟踪**：`experiments/`、`external-data/`、运行日志、大二进制/模型/媒体文件、凭据与本地个人配置（`paths.local.sh`、`.claude/settings.local.json`）。
