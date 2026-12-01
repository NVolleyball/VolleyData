# 项目共用 SSH 审阅入口

本机浏览器 → 本机回环端口 → SSH 隧道 → 远程回环服务 → 报告和共享媒体。

服务只传输实际请求的媒体，不需要预先下载整场，不调用模型，不统一业务数据结构。

## 当前试用

服务注册表与日志：`experiments/20261201_review_tools_ssh/{reports.json,server.log,server.pid}`。

在**用户本机终端**执行，保持窗口开启：

```bash
ssh -N -T -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -L 127.0.0.1:18765:127.0.0.1:18765 a6000_8_v1_xyf
```

打开 <http://127.0.0.1:18765/>。无终端输出通常表示隧道已建立；Ctrl+C 关闭隧道。已有 Codex SSH 会话不代表这个转发已经建立。

当前报告为 `broadcast-status`，审批写回原报告的 `review/approval.json`。自动测试在隔离副本上进行，不为用户写入认可决定。

Volley3D 冒烟报告也已注册：[Deep-EIoU 球员追踪](http://127.0.0.1:18765/r/deep-eiou-smoke/review/index.html)、[WASB 排球检测](http://127.0.0.1:18765/r/wasb-smoke/review/index.html)。使用同一 SSH 隧道，人工决定分别写回各报告的 `review/approval.json`。

## Agent 每次交付的工作

1. 在自己的 `experiments/<id>/review/` 生成 HTML；资源采用相对路径，媒体可链接共享资产。
2. 用下面命令注册；已有服务读取注册表的新内容，无须新开一个服务。
3. 检查实际 HTTP 下的图片、视频范围读取；涉及审批时检查隔离副本的保存和重读。
4. 交付 **HTTP 地址** 和必要的本机隧道命令，明确服务端验证与用户客户端体验的边界。

```bash
python3 review_tools/serve.py --registry experiments/20261201_review_tools_ssh/reports.json register report-id --root /绝对路径/实验目录 --title '报告标题' --approval review/approval.json
```

只展示内容时省略 `--approval`。HTML 不必重写，现有相对链接可以直接使用。服务支持多个报告；归档后用相同 id 和新根目录再次 register。

## HTML 与保存契约

- 挂载入口 `/r/<id>/review/index.html`。相对图片、视频及 `../results.json` 均相对于报告目录解析。
- 优先 `<video controls preload="metadata">`、图片懒加载；低带宽再按需增加短片或压缩预览，不默认整场转码。
- 必须展示断线、加载失败、保存失败，不能显示虚假的保存成功。
- 远程模式使用预先登记的媒体，不用浏览器文件选择器充当远程文件浏览器。
- 将 `review_tools/client.js` **复制**到报告的 `review/review-client.js`，并引入 `<script src="review-client.js"></script>`，归档时一并保留。
- 页面先 `await VolleyReview.load()` 获取审批对象，再 `await VolleyReview.save(document)`。`VolleyReview.enabled` 区分服务/离线模式。接口透传 JSON，各模块继续维护自己的审批字段。
- 只有 save 成功后才提示远程保存完成。网络失败保留页面修改，提供本地导出作为备份；新打开的页面读取远程记录。注意提示未保存修改。
- 审批路径由注册表指定，服务不接受客户端自选写入路径。版本冲突返回 409，页面不能静默重试覆盖。
- 审批 JSON 是人工决定的唯一权威来源；浏览器 localStorage 和本地下载均不是远程持久化证明。

最小接入示例：

```javascript
const approval = await VolleyReview.load();
// 将 approval 渲染到表单；用户编辑后显式点击保存。
await VolleyReview.save(readForm());
// 成功后显示“已保存到远程”；异常时保留表单并显示错误。
```

## 双视频短片控制器

现有短片页可复制 `video-review.js` 到 `review/`，在 `review-client.js` 后加载。页面提供以下元素 ID：视频 `src/out`、按钮 `play/previous/next`、帧滑条 `seek`（`max` 为末帧，`data-fps` 为播放帧率）、帧号 `frame`、媒体提示 `media-status`；审批表单 `decision`（pending/approved/rejected）、`reason`、`remote-save/export`，提示 `approval-state/save-status`。表单初始禁用，加载远程记录后启用。

控制器保留已有审批字段，显式更新 `status/quality_approved/reviewer/reviewed_at/note`；只有人工选择 approved 并保存才记录质量通过。失败保留输入、版本冲突不覆盖、未保存离开提醒，导出仅作备份。各模块仍自行决定报告内容、输入来源及帧率限制；不要把播放帧率当作原生采样率。

跨报告复用输入时，在自己的报告根目录显式建立媒体符号链接，页面用 `../input.mp4` 等相对 URL；不要使用跨出 `/r/<id>/` 挂载范围的相对地址。

## 启动与维护

远程仓库根目录执行；需要保持运行时可由 agent 使用 nohup 或独立进程启动，日志与 PID 写到自己的运行目录：

```bash
python3 -u review_tools/serve.py --registry experiments/20261201_review_tools_ssh/reports.json serve --port 18765
```

- 健康检查：`curl http://127.0.0.1:18765/health`。先检查再启动，避免端口冲突。
- 沙箱若禁止监听套接字，需要工具执行权限提升；这不意味着需要开放公网端口。
- 停止后台实例前，核对 `server.pid` 的进程命令确为本服务再终止，不能盲杀端口。
- 端口占用时可换服务端口，并同步修改 SSH 命令与 URL。
- 仅注册需要展示的实验目录，不挂载整个工作区或用户家目录；共享视频通过报告内显式符号链接复用。
- 当前服务为单用户会话使用，不含公网部署、账号系统或系统开机自启。

## 验证

```bash
python3 review_tools/test_serve.py
```

测试覆盖视频前段/后缀/跳转 Range、HEAD、无效范围、图片/页面路由、多报告动态注册、审批保存重读、版本冲突与跨源写入拒绝。临时测试数据位于自己的 `experiments/20261201_review_tools_ssh/tests/`。

`test_browser.cjs` 可复用已有 Playwright 与支持 H.264 的 Chrome，对**隔离报告副本**检查两场视频播放与跳转、所有样本图片、保存后刷新恢复。参数依次为 Playwright 模块路径、Chrome 路径、测试报告 URL、输出目录；不为生产报告写测试审批。

`test_video_review.cjs` 对包含 `deep-eiou-smoke/wasb-smoke` 的隔离注册表检查双视频播放、逐帧定位、审批保存重读与版本冲突保留输入；参数依次为 Playwright 模块路径、Chrome 路径、隔离服务 URL、证据目录。Chrome 临时文件用 `/data1/XiaoYiFei/myTmp/` 下短路径，避免 Unix socket 路径超长。
