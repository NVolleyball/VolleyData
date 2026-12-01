---
status: implemented
module: project
date: 2026-12-01
tier: minor
task: volley3d-resource-research.md
---

# VNL 真实回合：Deep-EIoU 与 WASB 双模型诊断

> **2026-12-01 23:55 人类审阅与归档记录**：用户确认整体效果不错（WASB 定位到的基本都是真实球，结合 Volley3D 物理方法值得继续推进；Deep-EIoU 可用并引出给定名单的实名球员关联需求）。`review/approval.json` 已标记 `approved`，实验目录已冷归档至 `/share/XiaoYiFei/volley_data/Archived/eval/20261201_game_state_vnl_dual_baseline/`，`reports.json` 已同步指向归档路径。

## 问题与范围

用户要求从本地 VNL 录像选 5–10 段，检验现有球员追踪与球检测权重是否能够处理真实比赛回合。冻结 8 段，男女排各 4 段，总计约 149 秒。属于无逐帧真值的诊断实验，不能计算或声称检测准确率、召回率、IDF1、HOTA 或 ID 切换次数。

运行目录：`experiments/20261201_game_state_vnl_dual_baseline/`。机器配置与选片以 `plan.json` 为准，唯一诊断汇总为 `results.json`；不和此前 VolliQ 120 帧冒烟结果混合计分。

## 输入、选择依据与冻结设置

- 复用已通过人类验收的[两场官方数据对齐](data_prep/2026-12-01-vis-mapping-alignment.md)，按发球视觉锚点与官方结束映射定位选窗。原映射只用于片段检索，不输入模型；官方结束时间不是逐帧死球真值。
- 原视频在 `/share/XiaoYiFei/volley_data/shared_assets/match_videos/byebyeace_20261201/`：女排 `BV1Z94y1q7ZQ_p1/match.mp4`（2023 美国—日本，16121）；男排 `BV1vZ421M7h9_p1/match.mp4`（2024 日本—加拿大，18949）。保留共享原文件，局部片段写入本次实验。
- 在看到预测前选定：女排全场回合 #1/#49/#116/#159，覆盖全部 4 局；男排 #1/#35/#72/#143，覆盖全部 3 局。既含短回合，也含多次攻防、网口交叠、倒地救球与回合后特写转场。不得因预测较差更换片段。
- 保留 1920×1080，按源流标称帧率输出女排 `30000/1001`、男排 `25/1` CFR；女排原流平均帧率略有差异，**这是按标称帧率归一化的局部转码，并非逐 PTS 无损复制**。输入 H.264 CRF 18，无音频。
- Deep-EIoU、YOLOX、OSNet 和 WASB 直接复用[已配置入口与权重](../implemented/2026-12-01-volley3d-runtime.md)。上游提交、代码快照与对齐片段证据见 `plan.json`、`source/`。不调阈值、不重训；WASB 0.5 热图阈值、3 入 3 出、步长 3；各段独立重置追踪器。
- 每段显式传入 `--frames <实际输入帧数>`，覆盖旧入口默认 120 帧上限；两个模型使用完全相同的输入。
- 物理 GPU 0 执行追踪，GPU 1 执行 WASB；资源与完成进度每 5 分钟写 `resources.jsonl`。运行耗时包括解码、绘图和写视频，不作吞吐基准。

## 运行结果与交付

**8 段两模型完整推理、报告与服务端验证完成，人工质量验收 pending。** 两模型分别处理全部 4,170 帧；WASB 有候选 1,916 帧，整片候选覆盖约 45.9%，仅是输出描述。每片帧数、轨迹条数、ID 数、候选比例与最长无候选段全部见唯一 `results.json` 和审阅页，不另设精度分数。

- 审阅入口：[VNL 八回合双模型对照](http://127.0.0.1:18765/r/vnl-dual-baseline/review/index.html)。使用已有 18765 SSH 隧道；未建立时按 [review_tools 说明](../../../review_tools/README.md) 在本机转发。
- 原片、Deep-EIoU、WASB 三路按需加载；同步播放、速度选择、逐帧前后、发球定位、候选时间线定位、原始结果链接、明确漏检帧跳转与截图齐全。
- `validation.json`：8 段输入与两模型结果帧数全部相等，候选帧索引连续，16 份 H.264 叠加视频的完整解码帧数和时长与输入一致。
- `http-validation.json`：78 项通过，24 个视频（8 原片＋16 叠加）首/中/尾 Range 都返回 206 和 1024 字节。
- `validation/browser-validation.json`：隔离真实 Chrome 检查全部 8 段的三路播放、暂停后帧同步、末段跳转、逐片保存后重读、保存失败保留编辑、移动端无横向溢出通过，页面异常为空。测试截图是隔离测试意见，不是人类验收证据。
- 正式 `review/approval.json` 保持 `pending` / `human_approved: false`；整体和逐片人工意见通过页面保存回远程。**用户本机 SSH/浏览器体验与算法质量仍需用户审阅**。
- 完整运行目录保留供审阅；待人类决定后再归档，不用程序通过代替质量验收。

## 已观察到的质量边界

- 主镜头抽帧中，Deep-EIoU 对多数可见球员产生框；网口多人重叠、倒地和转场后的身份连续性尚需连续审阅，ID 总数不等于 ID 切换次数。
- WASB 存在明确有效球漏检：`16121_r049` 第 210 帧（进攻球在红衣攻手上方）、`16121_r116` 第 599 帧（传球在二传上方、绿色广告板前）均清楚可见球，但候选数为 0。`16121_r116` 第 450 帧救球后的空中球被正确圈出。截图与跳转线索保存在 `review/visual-audit.json`。
- 上述是助手抽查证据，不是人类验收，也不构成随机样本精度统计。全片候选覆盖包含发球前、死球后与特写，不能解释为召回率；本次男女比赛也不足以外推泛化差异。

## 运行问题与保留现场

- 首次裁片与推理提前重叠，WASB 完成前三片后读取尚未生成的第四片 `input_probe.json` 失败。确认其进程退出，等全部裁片完成后通过 `--model wasb` 续跑；已经完成的结果不覆盖。原 `run.log`、`wasb-resume.log` 均保留。编排入口现已在启动 GPU 工作前检查全部输入就绪。
- `source/` 保存最终编排修复及审阅源码；两条模型 `run.py` 本轮未修改。首次总编排退出码为 1，原因是上述输入竞态；追踪分支全量完成，WASB 续跑成功，最终完整性验证覆盖所有片段，不以首次总退出码描述最终质量。
- 原对齐归档的 `videos/` 相对软链解析到 `/share/share/`，不可读；本实验使用共享台账中的原视频绝对路径，不改动前序归档。
- 所有原始 MPEG-4 叠加视频、原始追踪/球候选、日志和浏览器 H.264 副本均保留。人类验收前不清理实验目录。

## 复现入口

从仓库根目录依次运行，下一阶段须待前一阶段完整结束：

```bash
python3 game_state/runtime/vnl_batch.py --experiment experiments/20261201_game_state_vnl_dual_baseline prepare
python3 game_state/runtime/vnl_batch.py --experiment experiments/20261201_game_state_vnl_dual_baseline run
python3 game_state/runtime/vnl_batch.py --experiment experiments/20261201_game_state_vnl_dual_baseline report
```

运行目录中存在已完成结果时跳过；只续跑某模型可加 `--model wasb` 或 `--model deep-eiou`。替换输入、源码或参数时应建立新实验及协议版本，不能复用完成结果混算。
