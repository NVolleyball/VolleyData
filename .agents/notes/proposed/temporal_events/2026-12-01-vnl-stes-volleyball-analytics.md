---
status: proposed
module: temporal_events
date: 2026-12-01
tier: minor
task: temporal-events-research.md
---

# VNL-STES 与 volleyball_analytics：研究候选及本地资料

## 2026-12-01 analytics 现成模型的取舍（优先于下文探索安排）

作者固定视角示例与目标转播对照支持适用域不匹配。按用户“固定视角正常、目标转播差则不投入”的标准，停止将当前 analytics 预训练状态模型作为一般比赛转播候选；不新增训练/适配任务。证据见[作者示例对照](../../experiments/temporal_events/2026-12-01-author-examples.md)。本提案同时包含 STES，故保留整体提案，不将这一局部取舍冒充两条路线全部结项。

## 2026-12-01 会话收尾与阶段归属

用户确认比赛录像收集属于第 0 阶段 `data_prep`；来源调查、首批下载与媒体核验统一见[录像收集记录](../../implemented/data_prep/2026-12-01-match-video-collection.md)。本提案继续只负责两个模型的研究问题。运行准备已收尾，STES 任务权重和 TeX 源码未取得，模型效果尚未验收；本提案不因代码可运行或素材已下载而变为已验证技术路线。

## 2026-12-01 最新范围（优先于下文原始范围）

用户进一步要求为后续研究尝试运行两个项目，已授权环境准备与最小运行验证。具体适配、实测结果和余项统一维护在[运行准备记录](../../implemented/temporal_events/2026-12-01-runtime-bootstrap.md)。下文“仅资料准备、尚未安装环境”保留为最初阶段事实；研究候选本身仍未完成效果验证，不据此迁移为已验证技术路线。

## 背景与本次范围

2026-12-01，用户选定这两个项目作为 temporal_events 的研究候选，要求做好记录、克隆开源项目，并获取论文 TeX 源码以便研究。来源聊天：[梳理排球项目功能需求](thread://01a22d21-a9dd-75c0-b19a-e1417c02ae9b?hostId=local)，已通过 read_thread 读取相关内容，并另外核对官方来源。

本次为资料准备，研究路线仍为 proposed。两个仓库及实际挂载的子模块已下载，VNL-STES 论文 PDF 和可检索文本已保存；**TeX 原始源码未获取到**。尚未安装环境、运行模型或验证效果；官方论文结果不作为本项目实测分数。

## 候选与研究问题

### VNL-STES：帧级事件定位

- 论文：Hoang Nguyen 等，*VNL-STES: A Benchmark Dataset and Model for Spatiotemporal Event Spotting in Volleyball Analytics*，CVPR Workshops / CVSPORTS 2025。
- [官方项目页](https://hoangqnguyen.github.io/stes/) · [作者代码](https://github.com/hoangqnguyen/spot) · [CVF 论文页](https://openaccess.thecvf.com/content/CVPR2025W/CVSPORTS/html/Nguyen_VNL-STES_A_Benchmark_Dataset_and_Model_for_Spatiotemporal_Event_Spotting_CVPRW_2025_paper.html)。
- 官方设计针对 serve、receive、set、spike、block、score 六类事件预测时间与画面位置，采用 RegNet-Y/GSM、时序 GRU 和空间预测分支；数据以回合片段组织。
- 待研究：事件标注含义、相邻事件处理、推理后处理、时间容差与空间坐标定义，以及完整比赛中的非比赛画面与回放如何处理。
- 边界：回合片段上的事件定位不直接等于完整比赛回合切分；事件位置不等于连续球轨迹或触球人身份。

### volleyball_analytics：比赛状态与有效区间

- [作者仓库](https://github.com/masouduut94/volleyball_analytics)。README 描述 VideoMAE 的 SERVICE / PLAY / NO-PLAY 状态识别，并包含动作、球、球场相关能力及独立子模块。
- 待研究：采样窗口、时间分辨率、状态平滑与边界生成；发球失误、暂停、镜头切换和回放对回合切分的影响。
- 边界：窗口状态分类仍需转换为完整回合边界。本模块先研究时间结构相关能力，其他能力仅作为跨模块线索。
- 当前未从该仓库 README 确认到专门对应本工程的论文；本次论文资料对象为上面的 VNL-STES。

## 本地资料与固定版本

路径均相对 `/data1/XiaoYiFei/VolleyData/`，全部位于已被 Git 忽略的 `external-data/temporal_events/`。第三方仓库保留原始内容及 Git 历史，不作为本项目子模块入库。

| 资料 | 本地路径 | 下载版本／状态 |
|---|---|---|
| VNL-STES 作者代码 | `external-data/temporal_events/repos/spot/` | `main`，`bbaa249c285c6bc133b091e50e6da2bf4ed42a39` |
| volleyball_analytics | `external-data/temporal_events/repos/volleyball_analytics/` | `main`，`05195cf35d8944541cca16439bccc86d9efc551e` |
| ML 子模块 | 上述仓库 `src/ml_manager/` | `18f7bc9b0670cb0bf89484d2be351bd1a9c8538c` |
| 后端子模块 | 上述仓库 `src/vb_backend/` | `204f55e4cfa087b7f35069a490aeacff8ce7a984` |
| 标注子模块 | 上述仓库 `src/vb_gui/vb_annotator/` | `12d5b7a918d2f6b11eafa76dd3318c3871cc3d09` |
| 论文 PDF | `external-data/temporal_events/papers/vnl-stes/Nguyen_2025_VNL-STES.pdf` | CVF 官方下载，10 页，3,301,790 字节 |
| 论文检索文本 | 同目录 `Nguyen_2025_VNL-STES.txt` | 从 PDF 用 `pdftotext -layout` 提取，**不是 TeX 源码** |
| arXiv 查询证据 | 同目录 `arxiv-search.xml`、`arxiv-search.html` | 精确名称查询返回 0 条 |

子模块来源分别为 `masouduut94/volleyball-ml-models`、`masouduut94/volleyball-backend`、`masouduut94/volleyball-annotation-tool`。`git submodule status --recursive` 确认三个实际挂载的子模块均检出在父仓库指定版本。

### 已确认的代码阅读入口

- `spot/README.md`、`train_e2e_spatial.py`、`inference_on_mp4.py`、`eval.py`、`util/score.py`：依次核对数据契约、训练、推理及评测。
- `volleyball_analytics/README.md`、`src/demo.py`、`src/ml_manager/ml_manager.py`、`src/ml_manager/models/GameStatusClassifierModule.py`、`src/ml_manager/settings/videomae_config.py`：核对状态分类及调用方式。
- VNL-STES 仓库 LICENSE 为 BSD 三条款；volleyball_analytics 主仓库为 GPL-2.0，实际集成前按使用部分核对子模块许可。
- VNL-STES 当前 README 未给出明确预训练权重下载链接；volleyball_analytics README 提供权重链接和自动下载入口，但本次未下载或验证这些权重。完整数据集亦未下载；后续下载高成本资产需使用共享资产目录与台账。

### TeX 获取结果与限制

截至 2026-12-01，未找到 VNL-STES 的公开 TeX 源码，不能将这项标为已交付。已检查：

1. CVF 论文页、项目页和[作者论文介绍页](https://hoangqnguyen.github.io/posts/vnl_stes/)：只找到论文 PDF，未见源码入口。
2. 克隆的 `spot` 工作树以及 `git log --all -- '*.tex' '*.bib'`：未找到 TeX / BibTeX 文件历史。
3. [arXiv 名称搜索](https://arxiv.org/search/?query=VNL-STES&searchtype=all)及 API `search_query=all:"VNL-STES"`：均返回 0 条，原始响应已保存；网页补充检索也未定位到对应 arXiv 条目。
4. 尝试 GitHub API 列出作者其他仓库时返回 HTTP 403，因此未完成作者全部仓库枚举，不能断言源码从未公开。

继续获取 TeX 需要发现新的公开来源或由作者提供原始工程；本次未联系作者。保留官方 PDF 与提取文本用于后续研究，不用转换生成的 `.tex` 冒充原始源码。

## 后续验证计划

1. 静态核查论文、模型、推理与评测代码，确认权重、标注、依赖和输入输出契约。
2. 先以人工确认的少量回合检验事件定位，再以完整比赛检验区间切分和回放误计，保留失败样本。
3. 正式实验前冻结配置、源码版本和测试集，建立机器可读评测协议；分别衡量事件时间定位与回合边界。
4. 实验产物写入 `experiments/<日期>_temporal_events_<主题>/`，视觉审阅页面放 `review/`。本次仅检查资料可读、Git 版本与子模块状态，没有产生模型验收结论。
