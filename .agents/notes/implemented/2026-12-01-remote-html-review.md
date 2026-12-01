---
status: implemented
module: project
date: 2026-12-01
tier: minor
task: remote-html-review.md
---

# 项目共用 SSH HTML 审阅流程

> **2026-12-01 23:55 人类验收记录**：用户确认本机 SSH 隧道访问、视频跳转与远程保存体验满意，框架基本无问题；关联任务已标记 `done` 并移入 `.agents/tasks/_archived/remote-html-review.md`。

## 2026-12-01 范围决定

用户要求适配整个项目以后产生的 HTML 多媒体展示，不能只修一次 temporal_events 报告；先跑通供用户试用。规则由根 AGENTS.md 约束，具体入口由 `review_tools/AGENTS.md` 维护，不额外复制一套 skill 指令。后续只有跨项目复用有实际需求时再考虑 skill。

## 实现与职责

- 共用工具位于 [review_tools](../../../review_tools/AGENTS.md)，由 Python 标准库提供回环 HTTP 服务、多个报告挂载、单段 HTTP Range/HEAD 和固定路径 JSON 审批保存。
- 服务注册表热读取，新增报告无需重新启动或重复构建服务；每次 agent 的新增工作是生成相对路径资源、登记报告并验证入口。业务模块保留自己的图表、模型与审批文档结构。
- `client.js` 提供 load/save；使用版本检查防止多个旧页面静默覆盖，同源写入，文件原子替换。人工状态由用户操作，服务不自动设置 approved。
- 本机通过 SSH 本地转发访问普通浏览器。Codex App 是否自动转发/支持特定文件预览不作为依赖。
- 完整操作约定唯一来源：[review_tools/README.md](../../../review_tools/README.md)。

## 已接入报告

`/share/XiaoYiFei/volley_data/Archived/eval/20261201_temporal_events_broadcast_status/`

- 更新 `review/index.html` 并加入 `review/review-client.js`，同样改动生成模板与生成器，后续报告可复用。
- 保留原 DATA、模型输出、图片和共享原片链接；未重跑模型或修改实验协议。
- 远程模式隐藏本地文件选择器，显示连接状态、“保存到远程”与错误反馈；载入原审批、未保存离开提醒、保留本地导出备用。
- 审批权威位置仍是此报告 `review/approval.json`，适配完成时其状态仍为 pending。页面呈现变更不代表模型质量通过。

## 验证与证据

联调现场：`experiments/20261201_review_tools_ssh/`（仍用于运行服务，未归档）。

1. `python3 review_tools/test_serve.py`：4 组集成测试通过，覆盖视频范围/HEAD/无效范围、路由/多报告动态注册、保存重读/版本冲突/跨源拒绝。
2. `node --check`：模板填充后内联脚本与共用客户端语法通过。
3. 复用已有 Playwright 和 Chrome 158，在独立 `browser-fixture` 上完成真实浏览器验证：女排 37 图、男排 36 图全部加载；两场 1080p H.264 录像跳至 3600 秒后实际推进超过 0.5 秒；审批、备注与样本标签保存后刷新恢复；页面脚本错误 0。证据为 `browser-results.json` 与 `browser-check.png`。
4. 正式报告服务健康检查与 1024 字节 Range 检查通过（206，正确 Content-Range/Content-Length）。测试副本已从入口列表注销，保留证据，不把自动测试结果写入真实人工审批。
5. 初次测试受沙箱套接字限制，提升执行权限后通过；8765 已被其他服务占用，实际服务改为 18765。一次 urllib 健康检查受环境代理影响，显式绕过代理的 curl 与浏览器均正常；失败日志保留在 server.log。

## 成本与尚未验收的边界

- 运行不调用模型或外部 API，不占用 GPU；视频从已有共享资产按需读取。73 张图片约 5.14 MB、HTML 约 4.72 MB，原片平均码率女排 2.14 Mbps、男排 1.62 Mbps。
- 本轮没有测用户本机到服务器的带宽，也没有在用户本机建立隧道。**服务端与远程浏览器验证已完成，用户客户端体验待验收。**
- 不自动启动系统服务，不处理公网托管；断线或服务退出需要恢复。视频索引和浏览器预缓冲仍会产生首屏流量，不能把按需播放解释为零预读。
- 当前报告可以离线导出 JSON，但直接点远程 HTML 文件不是正式访问入口。
- 联调运行目录暂不能按普通已结项实验删除：其中注册表仍被服务使用，需在终止服务或迁移注册表后再整理。
