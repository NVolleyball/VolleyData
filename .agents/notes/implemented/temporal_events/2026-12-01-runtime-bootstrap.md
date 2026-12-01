---
status: partial
module: temporal_events
date: 2026-12-01
tier: minor
task: temporal-events-research.md
---

# VNL-STES 与 volleyball_analytics 运行准备

## 2026-12-01 最新授权：下载五场约两小时的比赛

本节优先于下文“先不下载”限制：用户明确授权抽取五场约两小时的比赛下载。用户另确认中国—波兰七小时版本的前面有很长无关内容，有效比赛约两小时；本记录将原因归于用户观察，尚未测定精确起止时间。本批选择无需处理该长前缀的其他录像，保留原始主视频时间轴。

冻结清单：[byebyeace_batch_20261201.json](../../../../data_prep/runtime/byebyeace_batch_20261201.json)。共五场、3 男 2 女，均为 P1：美国—日本（2023 女排 VNL，2:15:47）、日本—加拿大（2024 男排 VNL，1:55:06）、中国—比利时（2024 男排挑战者杯，2:22:37）、意大利—古巴（2023 男排 VNL，1:58:16）、克罗地亚—美国（2023 女排 VNL，2:05:35）。日本—巴西 2:45:42 本轮未纳入约两小时的五场清单；来源确认继续保留。

下载入口：[fetch_bilibili.py](../../../../data_prep/runtime/fetch_bilibili.py)，使用 `external-data/data_prep/video-tools/bin/python` 执行，参数 `--manifest data_prep/runtime/byebyeace_batch_20261201.json --directory /share/XiaoYiFei/volley_data/shared_assets/match_videos/byebyeace_20261201 --workers 3`。固定普通 1080p H.264 + AAC，免登录直连、断点续传、仅指定分 P、无转码；下载前核对分 P 时长，完成后探测分辨率／时长／帧率及头中尾各 2 秒解码。

当前状态：**五场全部下载完成并通过媒体检查**，下载进程退出码 0。共享目录为 `/share/XiaoYiFei/volley_data/shared_assets/match_videos/byebyeace_20261201/`，总计 **10,085,510,570 字节（10.086 GB）**、约 10 小时 37 分钟。已生成批次 `manifest.json`、逐场 `source.json / ffprobe.json / status.json` 和本地浏览 `index.html`，共享根 `README.md` 已登记。目录中恰有五个最终 MP4，没有遗留 `.part` 或合并临时文件。

| 比赛 | 实测时长（秒） | 平均编码 fps（约） | 最终字节数 |
|---|---|---|---|
| 美国—日本，2023 女排 VNL | 8146.847 | 29.970 | 2,177,941,458 |
| 日本—加拿大，2024 男排 VNL | 6905.741 | 25.000 | 1,402,267,127 |
| 中国—比利时，2024 男排挑战者杯 | 8556.792 | 30.000 | 2,068,169,325 |
| 意大利—古巴，2023 男排 VNL | 7095.694 | 25.000 | 2,313,938,043 |
| 克罗地亚—美国，2023 女排 VNL | 7533.994 | 25.000 | 2,123,194,617 |

五场均验证为 1920×1080 H.264 + AAC，时长与冻结分 P 时长相差不超过 3 秒，头、中、尾各 2 秒解码通过。精确帧率有理数保留在逐场 `ffprobe.json`，不能用表中四舍五入值替代时间戳。**媒体可读性检查不代表整场内容完整性、原生摄像机帧率、标注对齐或模型效果验收。** 本地浏览入口为 `/share/XiaoYiFei/volley_data/shared_assets/match_videos/byebyeace_20261201/index.html`，无需另行下载即可复用。

下载日志、资源采样与完成时台账快照归档于 `/share/XiaoYiFei/volley_data/Archived/eval/20261201_data_prep_byebyeace_batch5/`；对应 `experiments/` 运行目录已清理。本次是资产获取与媒体核查，不是正式算法实验，因此不另建实验结论页。普通直连传输成功；共享盘无损封装比网络传输耗时更长。下载入口语法／CLI 检查通过，五场实际下载与媒体检查作为集成验证。

筛选时另外发现：日本—伊朗 `BV1vh4y1G7UN` 是约 6 分钟一段的多 P 录像，不能把 P1 当作全场；泰国—巴西 `BV1hX4y1v7ex` 的 P1 只有 1:35:35，合集总时长含附片。本批已排除这两个初选，不擅自拼接或裁剪。

## 2026-12-01 用户确认与追加调查：ByebyeAce 录像、实际帧率

**最新决定优先于下文候选状态**：用户确认日本—巴西 `BV1Lg4y1N7wR` 版本没问题，并说明短附片没有内容，后续只取 P1（CID `1173629947`）。这是用户对来源的确认，不代表已经下载或完成论文时间轴对齐。本轮继续不下载整场；为回答实际帧率，仅读取三种普通 1080p 编码各 2 MiB 前缀，共 6 MiB，未使用登录凭据。

### 日本—巴西普通 1080p 的媒体探测

`ffprobe` 对三种前缀均读得 1920×1080、`r_frame_rate = avg_frame_rate = 30000/1001`，即 **约 29.97003 fps**。帧时间戳以 33/34 ms 间隔为主，支持约 29.97 fps 的编码时间基准；不是 50/60 fps。部分前缀的末端可能缺少重排序帧，不能据此宣称整片存在掉帧。

| 编码／格式 ID | 播放器接口 fps | 媒体探测 fps | 前缀读到的视频包数 |
|---|---|---|---|
| H.264 / 30080 | 29.412 | 30000/1001 ≈ 29.97 | 229 |
| HEVC / 30077 | 30.303 | 30000/1001 ≈ 29.97 | 322 |
| AV1 / 100026 | 30.019 | 30000/1001 ≈ 29.97 | 364 |

因此不要把 yt-dlp 列表中截断显示的“29”，或接口的 29.412 当作实际编码帧率。探测只覆盖容器信息与约 7.6–12.1 秒前缀的包时间戳，**未验证整场是否有重复帧、补帧或转帧，也不能认定源摄像机原生帧率**。证据：`external-data/data_prep/video-probes/BV1Lg4y1N7wR_fps.json`；前缀留在 `/data1/XiaoYiFei/myTmp/bilibili-frame-probe/`。

### UP 主其他比赛来源

[B 站主页](https://space.bilibili.com/350345501)，UID `350345501`。读取公开合集列表共 26 个，包含综艺等非排球内容。下列数字是接口返回的投稿条目数，不是去重后的完整比赛数，也不代表 UP 主全部存量：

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

已读取两个 2023 VNL 合集全部 **100 条**目录。男排合集含 `BV17s4y1y7nc`“多米尼加 vs 波兰”女排条目，以及日本—波兰的不同语言版本；不能按合集标签直接划分性别或当作 100 场独立比赛。另有 31 条“邓衍敏 排球教学”合集，可作为动作研究线索，但未做动作标签或教学质量评估。

抽查下列视频，公开 `view` 接口均确认发布者 UID 一致，P1 均标为 1920×1080；时间只指主视频：

| 比赛链接 | P1 时长 | 本轮确认与用途边界 |
|---|---|---|
| [美国—日本，2023 女排 VNL 1/4 决赛](https://www.bilibili.com/video/BV1Z94y1q7ZQ/?p=1) | 2:15:47 | 与论文对阵同名的候选；接口 1080p 帧率与日巴相同，但未另做媒体探测；不能直接认定论文版本 |
| [波兰—中国，2023 女排 VNL 半决赛](https://www.bilibili.com/video/BV1Gh4y177Nt/?p=1) | 7:50:38 | **P1 本身异常长**，不是附片总时长导致；未观看，不推断空白、重复或其他内容原因，暂不作为干净整场样本 |
| [日本—加拿大，2024 男排 VNL 1/4 决赛](https://www.bilibili.com/video/BV1vZ421M7h9/?p=1) | 1:55:06 | 普通 1080p 接口报告 25 fps，仅元数据核验 |
| [中国—比利时，2024 国际男排挑战者杯决赛](https://www.bilibili.com/video/BV1Yz421q7So/?p=1) | 2:22:37 | 其他赛事的完整录像候选，未核验帧率／内容完整性 |
| [北京—上海，2024-25 女排超级联赛](https://www.bilibili.com/video/BV18kD6YPESq/?p=1) | 2:30:02 | 普通 1080p 接口报告 30 fps，仅元数据核验 |

这些条目适合扩展不同赛事、转播画面和比赛时长的候选池，但不能把同一 UP 主视频统一设成 30 fps；后续每条媒体单独探测。美国—日本与中国—波兰仍需核对赛事阶段及作者源视频；本次 VNL 合集未找到波兰—美国男排条目，也未解决 2022 日本—泰国完整录像来源。

原始清单与证据位于 `external-data/data_prep/video-probes/`：`byebyeace-collections.json`、`byebyeace-vnl2023-{men,women}.json`、`byebyeace-selected-matches.json`、`byebyeace-selected-formats.json`。主页资料／投稿旧接口返回 `-799`，合集目录和单视频接口成功；这是有范围的来源调查，不是全账号穷尽爬取。未把候选登记为已下载共享资产。

## 2026-12-01 国内录像来源核查：仍不下载

用户追加要求寻找国内渠道，继续遵守下节“先别下载”的决定。本轮仅读取公开网页、检索接口与播放器格式元数据，未下载媒体、未使用登录凭据。

- **日本—巴西，2023-06-22 男排**：[B 站 ByebyeAce 版本](https://www.bilibili.com/video/BV1Lg4y1N7wR/?p=1)，页面简介明确比赛日期。公开 `view` 接口返回主视频 P1 时长 **9,942 秒（2:45:42）**、1920×1080；P2 为 3:48，P3 为 4:34，合计 2:54:04，不能把合集总长当作主录像长度。主视频比官方 YouTube 候选长 12:37；尚未观看核验完整性、额外内容或标注对齐。
- **同场补充视角**：[球迷底线视角](https://www.bilibili.com/video/BV1Ps4y167Am/)，标题称全五局，实际 **44:10、1280×720**。属于不同机位的短版本，不能替代连续完整转播来研究暂停、回放和整场时间结构。
- **日本—泰国，2022-06-17 女排**：B 站公开搜索仅确认[8:16 集锦](https://www.bilibili.com/video/BV1uT411G7y2/)，未找到可确认的完整录像。也检索央视、腾讯等国内渠道，未取得可验证的完整比赛链接；不据此断言国内不存在。

本机 `yt-dlp 2026.11.23 --skip-download --no-playlist --list-formats` 成功解析男排 P1。**无需登录即可列出普通 720p/1080p 的 H.264、HEVC、AV1 格式**；高码率 1080p 提示需要会员。这里仅证明元数据解析可行，未验证媒体传输速度或下载成功。网页检索工具曾遇到 HTTP 412，本机常规 HTTP 请求及 yt-dlp 则成功，不需要据此引入额外破解或第三方解析站。

以下为 P1 按平台码率与时长估算、加最高所列 AAC 音轨的十进制容量，**不是 contentLength 或下载实测值**：

| 格式 | 估计容量（含单路音频） |
|---|---|
| 720p H.264 | 1.64 GB |
| 1080p H.264 | 2.65 GB |
| 1080p HEVC | 2.27 GB |
| 1080p AV1 | 1.83 GB |

格式元数据已保存为 `external-data/data_prep/video-probes/BV1Lg4y1N7wR_p1.json`，不含媒体直链，明确 `media_downloaded: false`、`authenticated: false`。若后续采用国内版本，需先核验完整性、帧率与逐局时间轴，不能直接套用作者标注；本轮未登记为已拥有的共享视频资产。

## 2026-12-01 最新决议：先查询录像容量，暂不下载

用户先提出将两场完整录像下载到共享资产，随后明确纠正为“先别下载，先告诉我大小之类的信息”。本节优先于任何下载安排：**本轮仅查询元数据，没有请求或保存比赛音视频流；需用户后续明确继续后再下载。**

直接读取两条 YouTube 公开页面中的播放器元数据，得到日本—泰国时长 **4,737 秒（1:18:57）**，日本—巴西 **9,185 秒（2:33:05）**；720p/1080p 视频流分别为 **30 fps / 25 fps**。前者与论文时长相差 1 秒，仍不能据此认为已完成标注时间对齐。

以下以视频流 `contentLength` 加一条所列音轨的 `contentLength` 计算，单位为十进制 GB（10^9 字节）；多语言音轨、重新封装会带来小幅变化，尚不是下载后文件实测值：

| 格式 | 日本—泰国 | 日本—巴西 | 两场合计 |
|---|---|---|---|
| 720p H.264 + AAC（136+140） | 0.70 GB | 1.24 GB | 1.94 GB |
| 1080p H.264 + AAC（137+140） | 2.37 GB | 4.21 GB | 6.58 GB |
| 1080p VP9 + Opus（248+251） | 1.22 GB | 2.43 GB | 3.66 GB |
| 1080p AV1 + AAC（399+140） | 1.21 GB | 2.25 GB | 3.46 GB |

元数据保存于 `external-data/data_prep/video-probes/{9dtorAWu_hk,oyQWrHuSLmc}.json`，不含流下载地址，标记 `media_downloaded: false`。优先处理兼容性可选 1080p H.264，优先容量可选 VP9；尚未替用户确定格式。国内渠道是否更快要实际核验；来源切换本身不保证更小，还需核对是否剪辑、添加水印或改变时间轴。独立下载工具已准备在 `external-data/data_prep/video-tools/`，未启动媒体下载。

## 2026-12-01 后续决议：权重检索收束与完整录像状态

用户要求再查作者是否提供预训练权重，“没有就算了”；随后询问是否保存完整比赛录像。本节优先于下文继续查找 checkpoint 的安排：本轮公开权重检索已收束，结论为**未找到作者公开的 STES 任务权重**，不是断言作者没有训练过模型。完整比赛录像当前**没有下载**。

核查证据：

- [作者仓库](https://github.com/hoangqnguyen/spot) README 提供训练命令和自行指定 checkpoint 的推理示例，没有任务权重下载入口；[Releases](https://github.com/hoangqnguyen/spot/releases) 页面明确没有发布。已克隆的所有分支历史未检出 `.pt/.pth/.ckpt/.safetensors/.onnx` 等模型文件。
- [项目页](https://hoangqnguyen.github.io/stes/)与作者个人论文页未给出权重入口；Hugging Face API 按 `VNL-STES` 搜索以及按 `hoangqnguyen` 作者名查询均返回空数组（只覆盖该名称，不据此排除作者其他账号）。GitHub API 请求限流，Releases 结论来自公开网页。
- 本轮直接读取[官方数据链接](https://bit.ly/vnlvolley1)对应 ZIP 的完整中央目录，而非仅查看网页描述：ZIP 名为 `vnl_1.0.zip`，大小 13,024,307,624 字节，内部根目录却为 `vnl_1.5/`。共 253,885 个目录项，文件类型为 251,803 个 JPG、1,028 个 CSV、4 个 JSON、2 个 TXT；**没有视频或权重文件**。获取约 37 MB 目录元数据，没有下载整个数据包。实物计数应与论文统计分开，后续评测需核对版本。
- 原始机器可读检查结果：`external-data/temporal_events/papers/vnl-stes/data-manifest-check.json`。

### 完整比赛清单与来源线索

论文表 1 列出以下八场源视频；时长按论文保留，不能当作已下载文件的探测结果：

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

已找到 Volleyball World 官方频道的完整录像候选：

- [日本—泰国，2022 女排预赛](https://www.youtube.com/watch?v=9dtorAWu_hk)。
- [日本—巴西，2023 男排第二周](https://www.youtube.com/watch?v=oyQWrHuSLmc)。
- [中国—波兰，2023 女排半决赛](https://www.youtube.com/watch?v=lJdX5Au7mHU)：同年还有其他交手，此链接不能仅凭对阵名称认定为论文所用录像。

上述链接仅确认官方发布的赛事／对阵与完整录像标题，尚未下载、核验帧率时长或对齐论文标注。当前本地演示片段仍仅为另一个项目 GIF 导出的 64 帧片段，不能冒充上述比赛素材。完整录像适合后续研究回合间隔、暂停、回放与整场时间结构；获取后应登记共享资产，并保留原始时间轴。

## 范围与当前结论

用户于 2026-12-01 要求做好记录并尝试让两个候选项目运行，为后续研究准备。本记录负责环境、适配与可运行边界；研究动机与最初资料来源见[候选调研记录](../../proposed/temporal_events/2026-12-01-vnl-stes-volleyball-analytics.md)。

当前为工程运行准备，不是正式方法对比或质量验收。两个环境与最小入口已可使用：VNL-STES 已通过 CPU/GPU 前向与反向传播；volleyball_analytics 的作者 VideoMAE 权重已下载，CPU/GPU 视频推理通过。记录标为 `partial`，因为 STES 尚无任务 checkpoint、完整训练与正式效果验证均未完成。

## 唯一运行入口

- [runtime/README.md](../../../../temporal_events/runtime/README.md)：环境重建、运行命令和已知边界。
- [run.sh](../../../../temporal_events/runtime/run.sh)：调用相应环境，默认单张 GPU，关闭 W&B 与 Hugging Face 联网。
- [prepare_sources.py](../../../../temporal_events/runtime/prepare_sources.py)：从固定 Git 版本重建模块内运行副本，应用可审阅补丁。原始 `external-data` 仓库保留原样。
- [fetch_game_state.py](../../../../temporal_events/runtime/fetch_game_state.py)：从作者公开权重 ZIP 分段获取推理文件。

## 环境与改动

两个环境分别在 `external-data/temporal_events/envs/{spot,analytics}/`，只读继承 `/data1/XiaoYiFei/miniconda3/envs/hair-gs` 中的 Python 3.10.19、PyTorch 2.7.1+cu118 与 torchvision 0.22.1+cu118；新增依赖写入各自环境。本轮未修改基础环境。宿主机驱动为 550.67，使用一张 RTX A6000；沙箱看不到 GPU 不代表宿主机 GPU 故障。

运行副本在 `temporal_events/runtime/_upstream/`，仅补丁与适配脚本入库。具体版本沿用来源记录：spot `bbaa249c285c6bc133b091e50e6da2bf4ed42a39`，ML 子模块 `18f7bc9b0670cb0bf89484d2be351bd1a9c8538c`。

1. STES 上游使用 `timm.layers`，尝试 timm 0.6.13 后实际失败，固定为 1.0.22。添加骨干预训练开关，使随机 smoke 和完整 checkpoint 加载可以离线运行；GSM 填充改为跟随输入的设备及 dtype。
2. analytics 包入口引用缺失的 `training.trainer`，运行副本移除此导入；不伪造训练器。代码还使用了 Python 3.11 的 `StrEnum`，在 Python 3.10 下通过 StrEnum 0.4.15 回移包适配。VideoMAE 的 CPU 路径改用 float32，CUDA 保留 float16，预处理 dtype 跟随模型。
3. analytics 上游 `classify()` 会将内部异常转成 UNKNOWN；验证入口直接调用会抛异常的预处理和推理步骤，避免用退出码 0 掩盖运行失败。
4. 作者 STES 推理脚本默认九类，且默认单层 GRU；论文候选为六类、三层。真实 checkpoint 入口要求显式提供类别顺序及结构配置，示例不能代替权重本身的训练配置。

## 已完成的检查

- GPU STES：16 帧演示视频输入，RegNetY-008/GSM + 三层 GRU + 空间头，随机初始化；输出有限、分类概率归一、坐标在归一化范围内，285 组参数得到有限梯度。
- CPU STES：同一结构、16 帧合成输入，前向及反向检查通过。
- VideoMAE 随机小模型：GPU 上完成保存、加载、预处理和 16 帧分类调用检查。
- VideoMAE 作者权重：GPU 完成 64 帧、4 个窗口的离线视频推理；CPU 完成前 16 帧推理。模型加载无缺失权重报错。GPU 四个窗口输出依次为 NO_PLAY、SERVICE、SERVICE、SERVICE，置信度均为 1.0；这只是实际运行输出，饱和置信度不代表准确，尚无人工真值。
- 原始失败日志保留，补丁可以反向检查通过，入口脚本语法检查通过；两个环境均通过 `pip check`。新增依赖的精确版本记录为 `runtime/{spot,analytics}-overlay.freeze.txt`，重建脚本将其作为约束使用。

## 资产与运行现场

- 原始运行现场：`experiments/20261201_temporal_events_runtime_smoke/`；完成后归档至 `/share/XiaoYiFei/volley_data/Archived/eval/20261201_temporal_events_runtime_smoke/`，本地运行目录清理。输入为仓库演示 GIF 导出的 64 帧 MP4（25 FPS，720×480），带上游覆盖图层，仅用于检查运行。JSON 中保留最初调用路径，归档内的对应相对文件可直接查看。
- [离线审阅页](/share/XiaoYiFei/volley_data/Archived/eval/20261201_temporal_events_runtime_smoke/review/index.html)包含输入视频、模式、设备与状态分类输出。没有人类质量批准，本次不请求效果验收，也不创建虚假的 approval。
- 作者状态模型来源：README 的公开 Drive 文件 `18vtJSLIpaRHOlvXNmwvSd9stYYAEsMcK`；ZIP 为 956,873,398 字节，其中优化器状态占大部分，推理文件压缩后约 320 MB。
- 共享资产：`/share/XiaoYiFei/volley_data/shared_assets/temporal_events/volleyball_analytics/game_state/`，已包含模型、预处理配置、类别配置和来源 JSON；ZIP 解压的 CRC 检查通过。已登记共享根台账及 `temporal_events/README.md`，再次执行下载脚本会复用现有完整资产。
- 最初完整下载的中断片段保留在 `/data1/XiaoYiFei/myTmp/volley-runtime/game-state-full-download.part`；它不是完整 ZIP。依赖安装尝试日志和 StrEnum/timm 首次失败日志随运行现场归档。

## 未完成与后续边界

- VNL-STES 尚未找到公开任务 checkpoint；本轮复核与停止继续追索的决定见顶部。随机网络可运行不等于已具备排球事件识别能力；未来若继续推进该方法，仍需另行取得权重或准备数据训练。
- 当前未复现完整训练、统一评测、GUI/数据库及全套检测系统，也未建立从窗口类别到回合边界的可靠规则。
- 状态分类模型可直接本地推理；下一步应换用干净比赛视频与人工真值，核查帧采样、覆盖图层影响和窗口边界，建立回放过滤与回合切分方案。
- TeX 原始源码获取仍待新的公开来源或作者提供。
