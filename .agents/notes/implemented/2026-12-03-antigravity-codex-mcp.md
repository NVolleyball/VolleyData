---
status: implemented
module: project
date: 2026-12-03
tier: minor
task: _archived/antigravity-codex-mcp.md
---

# Antigravity 通过 MCP 调度本机 Codex

> 2026-12-03 09:17 客户端验收补记：用户明确确认“都生效了”。已将机器 approval.json 标记 approved，记录依据为用户确认；安装任务已结项归档。下文保留安装交付时的验证范围与历史状态。

## 交付与范围

用户批准在数据盘创建独立 Conda 环境部署 antigravity-codex-mcp，替换旧执行调度技能；保留 read-codex-sessions 只读检索讨论背景。Antigravity 组织任务、验收和反馈，Codex 通过 MCP 新建执行会话。同一 MCP 任务返工复用 thread_id，不接管桌面端已有执行会话，也不开发跨重启后台任务恢复。

服务端安装与验证完成；客户端最终验收尚未通过，任务标记 needs_human。

## 实现

- 上游：https://github.com/poliucode/antigravity-codex-mcp ，版本 2.2.0，commit `b080c670d9df74fcbe4de746d812e2972b46d68b`。
- 本机补丁分支 `codex/local-runtime`，commit `5bfc22a`：执行工具默认 danger-full-access、approvalPolicy=never；每轮显式设置权限，使只读咨询不会沿用上一执行轮的完整权限。
- 独立 Conda 环境使用 Python 3.13.18；服务为 stdio，由 Antigravity 启动，复用现有 Codex CLI 0.166.0 与 ChatGPT 登录。
- 启动包装器显式配置本机路径、HTTPS provider 与代理；不改变现有 Codex 全局配置，不关闭插件和技能。
- Antigravity 仅增加 `mcp(codex/*)` 自动批准规则；保留其他权限预设。
- 旧 dispatch-codex 移出技能扫描目录，新 codex-orchestration 与规则正文放数据盘，通过符号链接接入；历史检索技能保留并增加向新执行会话交接的说明。

## 机器记录与验证证据

机器部署目录位于 `${VOLLEY_TMP_ROOT}` 同级的 `tools/`：

- 源码：`${VOLLEY_TMP_ROOT}/../tools/antigravity-codex-mcp/`。
- 本机安装记录、回滚说明与入口：`${VOLLEY_TMP_ROOT}/../tools/antigravity-codex-local/README.md`、`installation.json`、`runtime.env`；这些是机器配置，不入本项目 Git。
- 客户端步骤：同目录 `CLIENT_TEST.md`；结果填写 `state/verification/approval.json`，当前 pending。
- 单元测试 21 项通过；包含上游测试及本机权限切换回归。修复了上游 Windows 路径测试在 Linux/Python 3.13 上的模拟问题。
- 常规与最小环境的 doctor 检查均通过；无需依赖交互式 Conda 或终端代理变量。
- 真实 stdio 验证通过：15 个工具、两份监控页面资源、AGENTS/技能标记、异步工作区内外写入、同会话返工、取消与遥测。测试模型 gpt-6-astra / high。
- VolleyData 的 skills/list 发现 47 个技能，加载错误为空。
- 详细证据保存在本机安装记录目录 `state/logs/` 与 `state/verification/`，不入库。

## 验收边界

服务端成功不能证明 Antigravity 客户端完成重载、自动批准规则生效、技能路由正确或监控面板正常渲染。用户需在 SSH 客户端刷新 MCP 并新建对话，按 CLIENT_TEST.md 测试，再记录人工结论。本次未向 Antigravity 会话发送消息，也未改写研究模块代码。
