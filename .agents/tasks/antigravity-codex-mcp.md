---
status: needs_human
updated: 2026-12-03 09:01
---

# Antigravity 通过 MCP 调度 Codex

## 当前状态

- 目标：独立 Conda 环境部署 antigravity-codex-mcp，替换旧执行技能，保留历史检索技能。
- 当前阶段：安装与服务端验证完成，等待 Antigravity SSH 客户端最终验收。
- 交付：[实现记录](../notes/implemented/2026-12-03-antigravity-codex-mcp.md)；机器目录的 README.md 与 CLIENT_TEST.md 提供运行、测试及回滚入口。
- 下一步：用户刷新 MCP、新建对话，验证免审批调用、技能路由、监控面板和执行返工，填写机器目录 state/verification/approval.json。
- 待人类决策：客户端是否验收通过；服务端检查不能替代客户端结果。

## 推进脉络

- 2026-12-03 09:01：独立 Python 3.13 环境和 MCP 已部署，完整访问补丁、HTTPS 启动适配、自动批准配置及技能切换已完成；21 项测试及真实任务闭环通过，客户端仍待验收。详见[实现记录](../notes/implemented/2026-12-03-antigravity-codex-mcp.md)。
- 2026-12-03 08:51：用户批准安装；部署与运行文件放数据盘，复用现有 Codex 登录；已开始克隆上游并创建独立 Python 3.13 环境。
