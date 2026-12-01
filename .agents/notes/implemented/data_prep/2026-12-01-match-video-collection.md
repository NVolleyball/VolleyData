---
status: implemented
module: data_prep
date: 2026-12-01
tier: minor
task: match-video-collection.md
---

# 第 0 阶段：比赛录像来源调查与首批共享素材

## 2026-12-01 最新归属决定与会话收尾

用户确认：**比赛录像收集属于第 0 阶段 `data_prep`**（覆盖此前附在 `temporal_events` 下的安排）。本文件记录录像来源调查、容量与帧率核验及首批下载结果；相关历史段落从 `temporal_events/2026-12-01-runtime-bootstrap.md` 迁入，按时间倒序保留决策脉络。

- **已完成**：国内来源调查、UP 主目录整理、帧率核验，以及首批五场主视频下载、参数记录与共享登记。任务脉络见[已归档任务](../../../tasks/_archived/match-video-collection.md)。
- **复用入口**：[共享资产台账](/share/XiaoYiFei/volley_data/shared_assets/match_videos/byebyeace_20261201/README.md)、[本地播放页](/share/XiaoYiFei/volley_data/shared_assets/match_videos/byebyeace_20261201/index.html)。逐文件精确参数以共享目录的 `manifest.json / source.json / ffprobe.json` 为准。
- **阶段边界**：采集、源版本识别、无关前缀清理、分 P 整理与既有标注时间轴对齐属于 `data_prep`；自动回合切分、有效片段及事件定位属于 `temporal_events`。模型资料、权重与最小运行准备见[模型运行准备](../temporal_events/2026-12-01-runtime-bootstrap.md)。
- **后续可选**：日本—泰国与日本—巴西完整录像获取、中国—波兰长前缀裁剪、与论文标注对齐。
- **运行状态**：下载日志已归档，无遗留进程或临时运行目录。

## 2026-12-01 首批五场约两小时比赛下载

用户选定先下载五场约两小时的比赛（覆盖下文“暂不下载”决定）。中国—波兰七小时版本据用户反馈前面有长段无关内容（有效比赛约两小时，精确起止尚未定位），本批暂不纳入，均保留原始主视频时间轴。

选片清单：[byebyeace_batch_20261201.json](../../../../data_prep/runtime/byebyeace_batch_20261201.json)。共五场、3 男 2 女，均为 P1：美国—日本（2023 女排 VNL，2:15:47）、日本—加拿大（2024 男排 VNL，1:55:06）、中国—比利时（2024 男排挑战者杯，2:22:37）、意大利—古巴（2023 男排 VNL，1:58:16）、克罗地亚—美国（2023 女排 VNL，2:05:35）。日本—巴西（2:45:42）本批未纳入。

下载入口：[fetch_bilibili.py](../../../../data_prep/runtime/fetch_bilibili.py)，使用 `external-data/data_prep/video-tools/bin/python` 执行，参数 `--manifest data_prep/runtime/byebyeace_batch_20261201.json --directory /share/XiaoYiFei/volley_data/shared_assets/match_videos/byebyeace_20261201 --workers 3`。下载普通 1080p H.264 + AAC，免登录直连、断点续传、仅指定分 P、无转码，完成后通过 `ffprobe` 记录媒体参数。

当前状态：**五场全部下载完成**。共享目录为 `/share/XiaoYiFei/volley_data/shared_assets/match_videos/byebyeace_20261201/`，总计 **10,085,510,570 字节（10.086 GB）**、约 10 小时 37 分钟。已生成批次 `manifest.json`、逐场 `source.json / ffprobe.json / status.json` 和本地浏览 `index.html`，共享根 `README.md` 已登记。

| 比赛 | 实测时长（秒） | 平均编码 fps（约） | 最终字节数 |
|---|---|---|---|
| 美国—日本，2023 女排 VNL | 8146.847 | 29.970 | 2,177,941,458 |
| 日本—加拿大，2024 男排 VNL | 6905.741 | 25.000 | 1,402,267,127 |
| 中国—比利时，2024 男排挑战者杯 | 8556.792 | 30.000 | 2,068,169,325 |
| 意大利—古巴，2023 男排 VNL | 7095.694 | 25.000 | 2,313,938,043 |
| 克罗地亚—美国，2023 女排 VNL | 7533.994 | 25.000 | 2,123,194,617 |

五场均为 1920×1080 H.264 + AAC，精确帧率有理数保留在逐场 `ffprobe.json`。下载日志、资源采样与完成时台账快照归档于 `/share/XiaoYiFei/volley_data/Archived/eval/20261201_data_prep_byebyeace_batch5/`，对应 `experiments/` 运行目录已清理。

筛选时另排除了两个初选：日本—伊朗 `BV1vh4y1G7UN` 为约 6 分钟一段的多 P 录像；泰国—巴西 `BV1hX4y1v7ex` 的 P1 仅 1:35:35（合集总时长含附片）。

## 2026-12-01 用户确认与追加调查：ByebyeAce 录像、实际帧率

用户确认日本—巴西 `BV1Lg4y1N7wR` 版本可用，并说明短附片无内容，后续只取 P1（CID `1173629947`）。本轮未下载整场；为确认实际帧率，仅拉取三种普通 1080p 编码各 2 MiB 前缀（共 6 MiB）进行探测。

### 日本—巴西普通 1080p 的媒体探测

`ffprobe` 对三种前缀均读得 1920×1080、`r_frame_rate = avg_frame_rate = 30000/1001`（**约 29.97 fps**），帧时间戳以 33/34 ms 间隔为主，不是 50/60 fps。

| 编码／格式 ID | 播放器接口 fps | 媒体探测 fps | 前缀读到的视频包数 |
|---|---|---|---|
| H.264 / 30080 | 29.412 | 30000/1001 ≈ 29.97 | 229 |
| HEVC / 30077 | 30.303 | 30000/1001 ≈ 29.97 | 322 |
| AV1 / 100026 | 30.019 | 30000/1001 ≈ 29.97 | 364 |

因此不要把 `yt-dlp` 列表中截断显示的“29”或接口的 29.412 当作实际编码帧率（此处基于约 8–12 秒前缀探测，反映编码帧率而非摄像机原生帧率）。证据：`external-data/data_prep/video-probes/BV1Lg4y1N7wR_fps.json`；前缀位于 `/data1/XiaoYiFei/myTmp/bilibili-frame-probe/`。

### UP 主其他比赛来源

[B 站主页](https://space.bilibili.com/350345501)，UID `350345501`。公开合集列表共 26 个（含综艺等非排球内容），以下为主要排球合集的接口条目数（含非单场或多版本条目）：

| 合集 | 条目数 | series_id |
|---|---|---|
| 2023 男排 VNL | 53 | 3340993 |
| 2023 女排 VNL | 47 | 3330343 |
| 波超联赛 | 103 | 3162687 |
| 日本排球联赛 | 50 | 3162689 |
| 意甲女排／斯坎迪奇合集 | 35／40 | 3199489／3162640 |
| 男排俄超／女排俄超 | 19／21 | 3218670／3218677 |
| 意超男排 | 11 | 3199488 |
| 女排欧冠／男排欧冠 | 17／3 | 3162684／3162682 |
| 女排土超／女排世俱杯 | 10／10 | 3162678／3162713 |

已读取两个 2023 VNL 合集全部 **100 条**目录。男排合集混有 `BV17s4y1y7nc`“多米尼加 vs 波兰”女排条目，以及日本—波兰的不同语言版本，不能按合集标签直接划分性别或按条目数计场次。另有 31 条“邓衍敏 排球教学”合集，可作为动作研究线索。

抽查下列视频，P1 均标为 1920×1080（时长仅指主视频）：

| 比赛链接 | P1 时长 | 备注 |
|---|---|---|
| [美国—日本，2023 女排 VNL 1/4 决赛](https://www.bilibili.com/video/BV1Z94y1q7ZQ/?p=1) | 2:15:47 | 与论文对阵同名，后续如对齐标注需核对具体版本 |
| [波兰—中国，2023 女排 VNL 半决赛](https://www.bilibili.com/video/BV1Gh4y177Nt/?p=1) | 7:50:38 | P1 异常长（后经用户确认含长段无关前缀） |
| [日本—加拿大，2024 男排 VNL 1/4 决赛](https://www.bilibili.com/video/BV1vZ421M7h9/?p=1) | 1:55:06 | 普通 1080p 接口报告 25 fps |
| [中国—比利时，2024 国际男排挑战者杯决赛](https://www.bilibili.com/video/BV1Yz421q7So/?p=1) | 2:22:37 | 其他赛事完整录像候选 |
| [北京—上海，2024-25 女排超级联赛](https://www.bilibili.com/video/BV18kD6YPESq/?p=1) | 2:30:02 | 普通 1080p 接口报告 30 fps |

同一 UP 主不同视频的帧率存在差异（25 / 29.97 / 30 fps），需按单视频实测。本次 VNL 合集未找到波兰—美国男排，也未解决 2022 日本—泰国完整录像来源。

原始清单位于 `external-data/data_prep/video-probes/`：`byebyeace-collections.json`、`byebyeace-vnl2023-{men,women}.json`、`byebyeace-selected-matches.json`、`byebyeace-selected-formats.json`（主页投稿旧接口返回 `-799`，通过合集与单视频接口获取）。

## 2026-12-01 国内录像来源核查

按用户要求查找国内渠道（当时维持暂不下载）：

- **日本—巴西，2023-06-22 男排**：[B 站 ByebyeAce 版本](https://www.bilibili.com/video/BV1Lg4y1N7wR/?p=1)，简介明确比赛日期。公开 `view` 接口返回 P1 时长 **9,942 秒（2:45:42）**、1920×1080；P2 为 3:48，P3 为 4:34（合集总长 2:54:04）。主视频比官方 YouTube 候选长 12:37。
- **同场补充视角**：[球迷底线视角](https://www.bilibili.com/video/BV1Ps4y167Am/)，实际 **44:10、1280×720**，属于不同机位短版本，不适合连续整场时间结构研究。
- **日本—泰国，2022-06-17 女排**：B 站仅找到[8:16 集锦](https://www.bilibili.com/video/BV1uT411G7y2/)；央视、腾讯等渠道亦未检索到完整比赛链接。

本机 `yt-dlp 2026.11.23 --skip-download --no-playlist --list-formats` 可免登录解析普通 720p/1080p 的 H.264、HEVC、AV1 格式（高码率 1080p 需大会员）。网页检索接口偶发 HTTP 412，常规请求及 `yt-dlp` 正常。

以下为 P1 按平台码率与时长估算的十进制容量（含单路 AAC 音频）：

| 格式 | 估计容量（含单路音频） |
|---|---|
| 720p H.264 | 1.64 GB |
| 1080p H.264 | 2.65 GB |
| 1080p HEVC | 2.27 GB |
| 1080p AV1 | 1.83 GB |

格式元数据保存在 `external-data/data_prep/video-probes/BV1Lg4y1N7wR_p1.json`。如后续采用国内版本配合论文标注，需先核对逐局时间轴。

## 2026-12-01 决议：先查录像容量，暂不下载

用户要求先查询两场录像的容量信息、暂不下载。本轮仅读取两条 YouTube 公开页面的播放器元数据：日本—泰国时长 **4,737 秒（1:18:57）**、30 fps，日本—巴西 **9,185 秒（2:33:05）**、25 fps。

以下按视频流与单路音轨 `contentLength` 之和计算（十进制 GB，封装后略有浮动）：

| 格式 | 日本—泰国 | 日本—巴西 | 两场合计 |
|---|---|---|---|
| 720p H.264 + AAC（136+140） | 0.70 GB | 1.24 GB | 1.94 GB |
| 1080p H.264 + AAC（137+140） | 2.37 GB | 4.21 GB | 6.58 GB |
| 1080p VP9 + Opus（248+251） | 1.22 GB | 2.43 GB | 3.66 GB |
| 1080p AV1 + AAC（399+140） | 1.21 GB | 2.25 GB | 3.46 GB |

元数据保存于 `external-data/data_prep/video-probes/{9dtorAWu_hk,oyQWrHuSLmc}.json`。优先兼容性可选 1080p H.264，优先容量可选 VP9；独立下载工具位于 `external-data/data_prep/video-tools/`。

## 初始录像盘点（迁入的历史记录）

### 完整比赛清单与来源线索

论文表 1 列出以下八场源视频：

| 对阵 | 赛事／组别 | 论文时长 |
|---|---|---|
| 巴西—土耳其 | VNL 2022 女排 | 2:11:34 |
| 中国—波兰 | VNL 2023 女排 | 1:37:03 |
| 日本—泰国 | VNL 2022 女排 | 1:18:56 |
| 美国—日本 | VNL 2023 女排 | 1:58:33 |
| 波兰—美国 | VNL 2023 男排 | 1:56:42 |
| 巴西—法国 | VNL 2022 男排 | 1:23:57 |
| 意大利—法国 | VNL 2022 男排 | 1:16:58 |
| 日本—巴西 | VNL 2023 男排 | 2:33:05 |

Volleyball World 官方频道找到的完整录像候选：

- [日本—泰国，2022 女排预赛](https://www.youtube.com/watch?v=9dtorAWu_hk)
- [日本—巴西，2023 男排第二周](https://www.youtube.com/watch?v=oyQWrHuSLmc)
- [中国—波兰，2023 女排半决赛](https://www.youtube.com/watch?v=lJdX5Au7mHU)（同年有多次交手，使用前需确认场次）

后续如需配合论文标注使用，需核对具体场次与时间轴并保留原始时间轴。

