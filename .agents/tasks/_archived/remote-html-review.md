---
status: done
updated: 2026-12-01 23:55
---

# SSH 工作区的项目共用 HTML 审阅

## 当前状态

- **目标**：使项目各模块的 HTML 多媒体审阅页适配本机经 SSH 连接远程工作区的工作模式，支持按需媒体加载与审批决定远程写回。
- **当前阶段**：已完成并获人类验收通过（用户确认当前框架本机访问、媒体跳转与远程保存体验满意，基本无问题），任务结项归档 → [实现与验证边界](../../notes/implemented/2026-12-01-remote-html-review.md)。
- **运行中实验**：无模型实验；常驻服务运行态已迁至 `review_tools/.runtime/{reports.json,server.log,server.pid}`（监听 `127.0.0.1:18765`，不入 Git），原联调目录已归档至 `/share/XiaoYiFei/volley_data/Archived/eval/20261201_review_tools_ssh/`。
- **待人类决策**：无。
- **下一步**：作为项目共用基础设施持续维护，入口见 [review_tools/AGENTS.md](../../../review_tools/AGENTS.md)；若后续遇到弱网场景再按需评估低码率预览。

## 推进脉络

> 严格按 `YYYY-MM-DD HH:MM` 时间倒序排列。

- [x] **2026-12-02 00:10 | 运行态迁至 `review_tools/.runtime/` 并归档联调目录**：将常驻服务 `reports.json`、`server.log`、`server.pid` 迁入 `.gitignore` 忽略的 `review_tools/.runtime/` 并重启服务，`experiments/20261201_review_tools_ssh/` 冷归档，本地 `experiments/` 清零。
- [x] **2026-12-01 23:55 | 人类验收通过并结项归档**：用户确认本机 SSH 隧道访问、视频播放与远程保存体验满意，无遗留阻塞项，任务标记 `done` 并移入 `_archived/`。
- [x] **2026-12-01 21:28 | 扩展双视频短片控制器**：新增 `video-review.js`，支持双路同步播放、逐帧微秒容忍定位与远程审批，接入 Volley3D 冒烟及后续全部短片审阅页 → [review_tools/README.md](../../../review_tools/README.md)。
- [x] **2026-12-01 16:41 | 交付项目共用审阅服务与规范**：按用户要求面向全项目复用而非单页修补，落地 `review_tools/` 服务、HTTP Range 支持、版本冲突检查、`client.js` 与隔离浏览器验证 → [实现与验证边界](../../notes/implemented/2026-12-01-remote-html-review.md)。
- [x] **2026-12-01 16:25 | SSH 审阅模式问题评估**：确认远程 HTML 相对媒体无法在本地静态打开访问，且本机原片码率（1.62 / 2.14 Mbps）适合 HTTP Range 按需读取，确定远程回环服务 + SSH 转发方案。
