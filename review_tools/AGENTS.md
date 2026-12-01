# review_tools（项目共用审阅工具）

## 职责与边界

- 为各模块的 HTML 审阅提供 SSH 可达的图片、视频和 JSON 保存服务；这是项目基础工具，不是第七个研究方向。
- 不统一模型、推理或评测格式，不自动转码，不代替人工判断；各模块自行生成报告。
- Python 3.8+ 标准库，无常驻 GPU 与外部 API 依赖。

## 唯一当前入口

- `python3 review_tools/serve.py --registry review_tools/.runtime/reports.json register <id> --root <报告根目录> --title <标题> [--entry review/index.html] [--approval review/approval.json]`
- `python3 review_tools/serve.py --registry review_tools/.runtime/reports.json serve --port 18765`
- 常驻运行态（`reports.json`、`server.log`、`server.pid`）统一存放于不入库的 `review_tools/.runtime/`；本机 SSH 转发后访问 `http://127.0.0.1:18765/`，注册新报告不必重启服务。
- 完整命令、HTML 约定、验证与维护见 [README.md](README.md)。

## 当前契约与限制

- 报告所有资源使用相对 URL；服务以报告根目录挂载，支持父级结果文件与明确建立的共享媒体符号链接。
- 视频支持单段 HTTP Range、HEAD 与按需读取；仅监听远程 `127.0.0.1`。
- 审批只写入注册时指定的 JSON；页面复制并调用 `client.js`，显式保存、加载远程记录并展示成功/失败。
- 双视频短片报告可复制 `video-review.js`，提供同步播放、逐帧定位、远程审批及导出备份；页面元素约定见 README。
- 帧号换算容忍浏览器 seek 的微秒量化，已覆盖 30 / 29.97 fps 的逐帧回退边界。
- 不提供任意服务器文件选择；不把本地下载当作远程落盘。
- 保存检查版本避免多个页面静默覆盖；由各模块定义审批文档结构。
- 普通浏览器＋SSH 转发为基线；Codex App 内部浏览器能否自动转发不作保证。
- 断线后需恢复隧道/服务；当前没有系统开机自启或跨机器网络速度保证。
- [已结项适配任务](../.agents/tasks/_archived/remote-html-review.md)；[实现与验证边界](../.agents/notes/implemented/2026-12-01-remote-html-review.md)。
