---
status: partial
module: project
date: 2026-12-01
tier: minor
task: volley3d-resource-research.md
---

# Volley3D：方法依赖、数据来源与本地资源

## 2026-12-01 最新授权（优先于下文原资料准备范围）

用户要求检查并恢复后台下载、完成后更新记录，并配置已下载仓库环境、尝试跑通。本轮新增运行准备与短片推理验证；运行成功与质量验收继续分开记录。下载状态以共享资产台账与 JSON 为准；运行适配与结果另记对应模块的实施记录。

## 2026-12-01 SMPL 三种模型现已补齐

在前次 neutral 基础上，已从 STAF Colab 托管取得内容不同的 male/female，保留原版并完成无损转换、模型差异和三种身体模型前向检查。统一入口为共享资产 `volley3d/body_models/smpl/`；SMPL 文件缺失已不再构成当前阻碍。最新渠道、结果与边界见 [SMPL 资产记录](pose_motion/2026-12-01-smpl-assets.md) 顶部，优先于下文各先前阶段记录。

## 2026-12-01 SMPL 下载补充

已从 HMR2 作者公开托管获取 WHAM 所需的原版 neutral 与 NumPy 版，同时补齐 WHAM 官方身体辅助包；两版关键参数完全一致，身体模型前向通过。male/female 托管文件与 neutral 内容标识相同，未作为真实不同性别模型使用。渠道、许可与实测边界以 [SMPL 资产记录](pose_motion/2026-12-01-smpl-assets.md) 为准，优先于下文初次资料准备时“SMPL 未获取”的历史描述。

## 当前结论与交付边界

用户于 2026-12-01 指定研究 *Volley3D: Unified 3D Full-Sequence Reconstruction from Monocular Broadcasts*，服务 `game_state` 与 `ball_interaction`。已读取来源聊天 [梳理排球项目功能需求](thread://01a22d21-a9dd-75c0-b19a-e1417c02ae9b?hostId=local)，并以论文原始 TeX、正文/补充材料及官方仓库重新核验。本文为资料盘点与下载记录，**不是已复现方案，也未确定模块最终技术路线**。

- **已完成**：Volley3D v1 原始 TeX、PDF 和文本；直接上游及重点对照仓库；Perez 球位置标注；球员追踪扩展标注；公开性、数据谱系及复现缺口梳理。
- **进行中**：VolliQ 与 Volleyball 完整数据下载；4 个公开权重已全部下载完成。运行态以共享资产目录中的状态 JSON 为准，不能以文件存在或 curl 退出码代替完整性检查。
- **外部阻碍**：Volleyball 原配额限制本轮重试已恢复，现已继续下载；Volley3D / PoseConvSpot 核心代码与新增标注尚未发布；SportsJumpMotion、SportsMOT 完整数据及 SMPL / BEDLAM 有申请或注册流程。
- 本轮已配置环境，Deep-EIoU 与 WASB 完成真实权重短片推理；TrackNetV3 / InpaintNet、PVTv2、TinyViT 通过随机权重结构检查。具体适配、产物和质量边界见 [运行记录](2026-12-01-volley3d-runtime.md)。论文分数仍非 VolleyData 实测，未开展正式精度对比。

## 1. 论文与源码

- 作者：Noâm Boussouf、Adrien Maglo、Mohamed Chaouch、Hideo Saito。
- [arXiv 2610.38358v1](https://arxiv.org/abs/2610.38358v1)，2026-10-28；[官方项目页](https://noambsf.github.io/Volley3D/)。本地 PDF 实际为 **20 页**，不以摘要页的页数说明替代文件检查。
- [原始源码下载](https://arxiv.org/src/2610.38358v1) → `external-data/volley3d/papers/volley3d/2610.38358v1.tar`，已成功解包；解包内容保留作者原样。
- 阅读入口：`external-data/volley3d/papers/volley3d/tex/main.tex`；方法在 `sec/3_pipeline.tex`、`sec/4_jump_handling.tex`、`sec/5_ball_lifting.tex`；评测在 `sec/6_experiments.tex`；完整补充材料在 `supp/supp.tex`；引文库在 `main.bib`。
- 同目录 `2610.38358v1.pdf` 为官方 PDF（53,955,364 字节），`.txt` 为 `pdftotext -layout` 导出的检索文本。原始 TeX 已核实存在主文、补充材料、BibTeX、样式和图件；未在本机编译，不能宣称已验证可重编译。
- [Volley3D 官方仓库](https://github.com/Noambsf/Volley3D) 已克隆，但当前工作树为 `index.html` 和 `static/` 展示资料；页面明确写有 **Code (Coming Soon)**、**Dataset & Annotations (Coming Soon)**。这是“公开展示仓库”，不是完整算法开源。

以下本地路径若未写绝对路径，均相对 `/data1/XiaoYiFei/VolleyData/`。

## 2. 实际流水线与模块映射

```mermaid
flowchart TD
 V[排球回合视频] --> D[YOLOX + Deep-EIoU：球员框和轨迹]
 V --> C[球场关键点网络：单应性]
 D --> P[ViTPose + WHAM：人体姿态与网格]
 P --> J[PoseConvSpot：起跳/落地]
 D --> G[球员脚点映射到场地]
 C --> G
 G --> W[平滑 + 跳跃物理插值：世界坐标球员]
 J --> W
 P --> W
 V --> B[TrackNetV3：二维球轨迹]
 B --> T[作者 TCN：触球/折返点]
 T --> H[手腕距离/速度：触球人及手部关联]
 P --> H
 H --> F[3D 接触边界 + 重力/阻力求解]
 W --> F
 W --> R[Blender 场景回放]
 F --> R
```

`game_state` 可研究检测追踪、球场几何、脚点定位和跳跃造成的平面投影漂移；`ball_interaction` 可研究二维球跟踪、触球分段、接触者匹配和物理三维球路；ViTPose/WHAM/SMPL 的细粒度人体恢复属于 `pose_motion` 上游。这里的关联是研究依赖，未规定跨模块统一接口。

## 3. 直接采用的方法与可复用部件

| 部件 / 工作 | Volley3D 中的实际角色 | 公开资源与本地入口 | 适配及缺口 |
|---|---|---|---|
| [YOLOX](https://github.com/Megvii-BaseDetection/YOLOX) | 球员检测；论文直接使用 SportsMOT 预训练模型 | `repos/YOLOX/`；与实际追踪组合相关的检测权重来自 Deep-EIoU 官方 Drive | 通用 COCO 权重不等于论文的 SportsMOT 检测器 |
| [Deep-EIoU](https://github.com/hsiangwei0903/Deep-EIoU) | 体育场景多目标关联，采用运动扩展 IoU 和外观特征 | `repos/Deep-EIoU/Readme.md`、`Deep-EIoU/tools/demo.py`；含 OSNet / Torchreid 派生代码 | 轨迹 ID 不代表真实球员姓名；论文没有建立整场实名身份系统 |
| [Maglo 等：Individual Locating of Soccer Players from a Single Moving View](https://doi.org/10.3390/s23187938) | 球场关键点热图 → RANSAC 单应性 | 论文/补充材料 B.3；[PVTv2 官方](https://github.com/whai362/PVT)在 `repos/PVT/` | Volley3D 明言原实现不公开，因此自行重写；PVTv2 仅是主干，不是现成排球场标定器 |
| [ViTPose](https://github.com/ViTAE-Transformer/ViTPose) | WHAM 前端二维关节；论文写 ViTPose-Base | `repos/WHAM/third-party/ViTPose/`，按 WHAM 固定提交检出 | 当前 WHAM 下载脚本提供 ViTPose-H；不能无记录地替代论文 Base 设定 |
| [WHAM](https://github.com/yohanshin/WHAM) | 相机空间人体运动/网格，再经作者的场地与跳跃模块安放 | `repos/WHAM/`、`demo.py`、`docs/`；BEDLAM checkpoint 入口在 `fetch_demo_data.sh` | 不应将 WHAM 默认全局位移直接当作 Volley3D 最终场地坐标；SMPL 模型需单独获取 |
| SMPL / SMPLify | 人体参数网格、网格平滑及脚/手顶点约束 | WHAM `lib/` 中实现与下载脚本；[SMPL](https://smpl.is.tue.mpg.de/)、[SMPLify](https://smplify.is.tue.mpg.de/) | 需要注册并按各自条款获取模型；本次未下载注册资产，未执行索取密码的脚本 |
| [PoseConvSpot](https://github.com/Noambsf/PoseConvSpot) | 以姿态识别起跳/落地；论文称采用 SportsJumpMotion checkpoint | `repos/PoseConvSpot/`，已下载展示页与补充 PDF | 当前仅 README、LICENSE、网页与演示素材；代码与数据写 Coming Soon，未找到可下载官方 checkpoint |
| [TrackNetV3](https://github.com/qaz812345/TrackNetV3) | TrackNet 检测 + InpaintNet 轨迹修复 | `repos/TrackNetV3/`，`train.py`、`predict.py`、`dataset.py`、`model.py` | 论文用 Perez 排球标注重新训练，关闭原羽毛球静态背景处理；原作者羽毛球 checkpoint 不等于排球权重；本次主要复用源码 |
| Butterworth / 牛顿跳跃插值 | 平滑场地轨迹，替换腾空期间错误的脚点投影 | 论文 §4、补充 B.3/B.8 | 给定起跳与落地，水平线性插值、垂直抛物线；不等于精确恢复身体质心或完整关节运动 |
| 作者 TCN + Soft-Focal/Soft-Gamma | 从 `(x,y,dx,dy)` 预测折返点，形成自由飞行子轨迹 | 论文 §5.1、补充 B.5；TCN 引用 Lea 等的基础工作 | 代码、训练权重和折返点标注未发布；损失名称在正文与补充材料不完全一致，复现需明确以何者为准 |
| 作者碰撞匹配启发式 | 结合球到手腕距离、手腕速度选择球员/左手/右手/双手；脚腕近邻辅助判地面 | 论文 §5.2、补充 B.6 | 无训练参数拟合不代表无需标注验证；双手接触简化绑定右手；主流程忽略触网 |
| 重力 + 二次阻力 + Nelder–Mead | 用两个三维接触端点和飞行时间求初速度，以半隐式 Euler 积分得到球路 | 论文 §5.3、补充 B.7 | 忽略 Magnus 效应；强依赖接触点与时刻；不是从二维轨迹单独恢复全部深度 |
| Blender / EEVEE | 导入逐帧 OBJ、设置球场、相机及材质，生成新视角回放 | 补充 B.8/B.9 | Blender 公开可用，但作者导出与场景编排脚本尚未发布；本次未安装渲染软件 |

WHAM 子模块还包括 DPVO、Pangolin 及其依赖，已按父仓库提交递归获取；这些属于 WHAM 工程依赖，不能因此宣称 Volley3D 直接采用 DPVO 的全局相机输出。模型权重的精确本地状态见第 6 节共享台账。

## 4. 比较方法、间接依赖与相关工作

| 工作 | 与论文的关系 | 本地获取 / 使用边界 |
|---|---|---|
| [MonoTrack / HitNet](https://github.com/jhwang7628/monotrack) | 3D 物理球路及触球分段比较基线 | `repos/monotrack/`；羽毛球交替击球假设不适合直接搬到排球。Volley3D 的 HitNet 对照移除了击球者姿态，仅用球路和球场角点，不是原封不动的官方配置 |
| [TT3D](https://github.com/cogsys-tuebingen/tt3d) | 分段多项式与 PCA 模糊方向版本，用于分段对照 | `repos/tt3d/` 已完成检出；乒乓球几何和反弹假设需重新验证 |
| [BlurBall](https://github.com/cogsys-tuebingen/blurball) | TT3D 关联检测器；Volley3D 因无排球模糊标注而未直接使用 | `repos/blurball/`；保存作方法参考，不列作 Volley3D 主流程依赖 |
| [WASB-SBDT](https://github.com/nttcom/WASB-SBDT) | 二维球检测对照、复用的数据与评测实现 | `repos/WASB-SBDT/`；`GET_STARTED.md`、`MODEL_ZOO.md`、`src/datasets/volleyball.py`。有排球专用权重，可作为先行基线；论文的部分比较分数转录自 WASB 文献，不是全部重新运行 |
| [TinyViT](https://github.com/microsoft/Cream/tree/main/TinyViT) | 球场关键点主干消融（文中称 ViT-Tiny） | `repos/Cream-TinyViT/TinyViT/`；引用指向 TinyViT，但作者最终具体配置未发布 |
| [Grad 等 ball3d](https://github.com/lukaszgrad/ball3d) | 相关工作中讨论的物理轨迹求解与重投影基准 | `repos/ball3d/`；不是 Volley3D 数值表的主比较基线；足球数据不等于排球测试集 |
| [Jump-Aware](https://github.com/yinmayoo185/SportsJumpMotion) | SportsJumpMotion 数据来源及跳跃定位相关工作 | 数据说明仓库与论文已保存；不能把其 JES 模型当作 PoseConvSpot |
| [Perez / GIRN](https://arxiv.org/abs/2011.05653) | 提供 Volleyball 球位置扩展标注 | 已下载论文和标注；Volley3D 复用的是标注，不是 GIRN 群体动作识别网络 |
| [Sports Field Registration via Keypoints-aware Label Condition](https://doi.org/10.1109/CVPRW56347.2022.00396) | 球场注册评测口径参考（Chu 等） | 详见原始 BibTeX `chu2022`；未将其网络误作本方案实现 |

论文还讨论 Soccer on Your Tabletop、NLF/美式足球重建、LiveSplats、多视角重建及早期单目球路方法等背景工作。完整引文与正文引用位置保存在原始 TeX 中；它们不是该流水线必须下载或安装的依赖，本次未扩展为全领域文献镜像。

## 5. 数据谱系与开放边界

| 数据 / 衍生物 | 论文实际使用方式 | 本次获取与限制 |
|---|---|---|
| [Volleyball Dataset，Ibrahim 等 / mostafa-saad](https://github.com/mostafa-saad/deep-activity-rec) | 转播图像基础数据；按比赛划分；球场标定及球路训练底座 | 官方说明仓库已克隆；原始 Drive 完整包 **62,023,292,223 字节**，本轮重试恢复正常 Range 响应，8 线程续传中；此前 Quota exceeded HTML 保留 |
| [Perez 球位置标注](https://drive.google.com/file/d/1urZpZiiepC85JD1u3VeURgUpztRgI0yl/view) | TrackNetV3 / InpaintNet 的排球训练与评测标签 | **已下载并解压**；原始包 1,656,122 字节；README 明确 4,830 段 × 41 帧；每行为 `x y`，`0 0` 表示不可见。部分遮挡位置由上下帧估计，因此标签不全是逐帧直接可见的观测 |
| [球员追踪扩展标注](https://drive.google.com/file/d/1Ng_NfJpOREolyzVCQ8Sz-GAQne_rA8bv/view) | 原始 Volleyball 官方入口提供的额外可复用球员轨迹；不是 Volley3D 自制真值 | 已下载并检查压缩包；用于 `game_state` 候选资产，不擅自声称论文直接用此扩展 |
| [SportsMOT](https://github.com/MCG-NJU/SportsMOT) | YOLOX / Deep-EIoU 预训练数据，另外取部分排球回合扩展球路训练 | 官方仓库及评测/转换代码已下载；完整图像不在仓库。README 要求在 Codalab 注册并参与后获取全量链接；本次未创建账户/参加竞赛 |
| [SportsJumpMotion](https://github.com/yinmayoo185/SportsJumpMotion) | PoseConvSpot 的跳跃事件预训练数据 | 说明仓库已下载；README 要求邮件申请 OneDrive 访问，完整数据未获取；未代用户发邮件 |
| [VolliQ](https://www.kaggle.com/datasets/nhwanigasingha/volliq-multiangle-volleyball-dataset) | 四个角落静态机位；用于检验物理球路恢复 | 官方 API 公布文件总大小 **55,791,917,380 字节**（文件总量，ZIP 大小另见响应）；整包支持匿名下载与 Range，已启动共享目录下载 |
| [BEDLAM](https://bedlam.is.tue.mpg.de/) | WHAM 官方 checkpoint 的训练来源，属于间接数据依赖 | 使用现成 checkpoint 无需重下整套训练图像；未下载 BEDLAM。官方完整数据需注册/许可，不能称匿名开放数据 |
| Volley3D 新增场地/跳跃标注 | 场地关键点、50 次腾空及人工估计的地面投影 | **尚未公开**；原始 Volleyball 无这些 GT；正文约 1,500 帧与补充表 923/350/164 帧（合计 1,437）不一致，后续以实际发布标注核定 |
| Volley3D 合并回合、触球与参与者标注 | 将重叠 41 帧片段合并；补充 SportsMOT 球点；人工折返点/碰撞来源 | **尚未公开**；补充表：377 段、1,621 子轨迹、654 碰撞；合并索引与新增标签无法仅靠原数据下载复现 |
| Volley3D 的 VolliQ 3D benchmark | 手动重同步、标定、精修四视角球点、三角化球与接触手部、标注分段 | **尚未公开**；10 回合、每视角 3,066 帧、101 子轨迹。下载 Kaggle 原始包不会获得作者三维真值与全部处理结果 |

**公开性与许可要分开看。** YOLOX/PVT 为 Apache-2.0；WHAM、TrackNetV3、WASB 为 MIT（TrackNetV3 当前许可证明确涵盖公开 checkpoint）；MonoTrack 为 Adobe 非商业研究许可；ball3d 为 CC-BY-NC-SA-4.0。SportsMOT 标示 CC-BY-NC-4.0，且 README 另有不得未经书面同意分发数据的要求；VolliQ 为 CC-BY-NC-SA-4.0。Deep-EIoU 根目录未找到覆盖整个工程的独立许可（其 vendored Torchreid 有自己的许可），后续集成应核对。PoseConvSpot 的 MIT 文件不意味着未发布代码已经可取得。Perez 扩展包 README 要求引用，未发现明确独立许可声明。以上为本地文件及官方页面记录，不将所有可下载文件统称为宽松开源。

## 6. 本地目录、固定版本与共享资产

- 论文、第三方代码、来源快照：`external-data/volley3d/`，已被根 `.gitignore` 排除。
- 第三方精确提交与子模块：`external-data/volley3d/repositories.json`；下表为入库的关键版本快照。
- 附加论文已保存 WHAM、SportsMOT、Perez/GIRN、MonoTrack、WASB、Jump-Aware、Deep-EIoU、TT3D、Grad ball3d 的 PDF/文本；获取结果见 `papers/related/manifest.json`、`additional-papers.json`。TrackNetV3、PoseConvSpot 的 ACM PDF 及 Maglo 的 MDPI PDF 返回 403；Maglo 的 PMC PDF 地址另返回 HTML，亦未冒充 PDF；不能标为已下载，PoseConvSpot 仅补充 PDF 随展示仓库取得。
- 数据/权重唯一存放处：`/share/XiaoYiFei/volley_data/shared_assets/volley3d/`；根 `shared_assets/README.md` 登记来源，详细资产状态见该目录 `README.md` 和各 `*.status.json` / `*.download.json`。
- 大包下载写 `.part`；现采用并发分段续传，每 15 秒保存有效区间和状态；旧五分钟监测进程已停用。完成后核对 ZIP 中央目录与可得的官方字节数，再去掉 `.part`。没有通过模型效果验收。
- WHAM 目前仅获取公开预训练 checkpoint，不获取注册的 SMPL 人体模型；当前下载脚本中的 `wham_vit_bedlam_w_3dpw` 含 3DPW 训练标记，论文没有给出完整文件名，需在复现时确认这是否是作者具体使用版本。

| 仓库 | 固定提交 |
|---|---|
| Cream-TinyViT | `4a13c4091e78f9abd2160e7e01c02e48c1cf8fb9` |
| Deep-EIoU | `2fc7d270eec8290fda075b976b5e06683c788e1e` |
| PVT | `57e2dfaa5a46f9050d76f306a4fcd9a7c061f520` |
| PoseConvSpot | `e8f5a91cb6036671bae70b9b7aeb06a122929239` |
| SportsJumpMotion | `597c8a9fe97b4c777d5c9fda9d29dbb9154de2b2` |
| SportsMOT | `b06cfb4aacb0bb16c5778ac4ddb0d70ec6835444` |
| TrackNetV3 | `6eda442ada1740573f200f836d93edc9a541ee86` |
| Volley3D | `bbefe9b197ad7d92cf346255065f871178fcb942` |
| WASB-SBDT | `923462cacdeb3353b84ddebdedb3f4b7a8553b0f` |
| WHAM | `2b54f7797391c94876848b905ed875b154c4a295` |
| YOLOX | `6ddff4824372906469a7fae2dc3206c7aa4bbaee` |
| ball3d | `bba36a2cc8415701134b1f25a9c31602dde8d953` |
| blurball | `2f0f5496f7ba4b5b1a36790749935121b2ce972d` |
| deep-activity-rec | `1fb59ba08a27a34c4cade20d066537ac6edf16ee` |
| monotrack | `39e9227bd44fa2a579731b1cc97c7f529f391cd6` |
| tt3d | `f079b7918f94db42956367c806b2f1ae25b7150e` |

## 7. 对后续探索的具体价值与风险

1. **先验证二维基础**：Deep-EIoU + SportsMOT 检测/ReID；球场可先人工标定；球检测先用公开 WASB 排球权重作为可运行候选，再以相同数据口径训练 TrackNetV3。后者不能用羽毛球权重宣称完成排球复现。
2. **把跳跃修正作为独立问题**：可先人工标注起跳/落地验证物理插值，再等 PoseConvSpot 发布或选择替代模型；不要因为该组件未公开而阻塞场地轨迹研究。
3. **球路分段、触球人和三维求解分开验证**：人工分段/接触点可帮助隔离下游物理模型误差，但必须标记为 oracle；预测链路和 oracle 结果不得混写。
4. **最需要补的不是更多模型，而是作者新增标注与明确协议**：目前关键缺口是球场标签、合并映射、折返点、触球人/手部与三维真值；优先复用公开原始数据，后续决定自标还是申请作者资源。
5. **论文 0.27 m 不是端到端广播精度**：正文 §6.3 与附录 A.3 说明物理消融使用多视角三角化的手部边界；VolliQ 静态机位不能验证整个移动转播前端。跳跃漂移真值也含单目人工估计；项目不可直接拿论文数值作效果承诺。
6. “无需显式 3D 相机标定”针对球路求解器；全局尺度、平面单应性和世界坐标手部来源仍不可缺。接触点偏差会传播给整个飞行段；触网、遮挡、近同时多次触球和旋转球是需要保留的失败边界。
7. 主文损失称 Soft-Gamma，补充称 Soft-Focal；网络“17 帧感受野”与列出的多层膨胀卷积配置还需实现级核对。原始源码保留不改，避免无声修订论文。

第一项的工程运行检查已执行，详见运行记录；其余为后续建议。正式实验开始前另建冻结配置与唯一评测结果页，遵循根 AGENTS 的协议、失败样本及审阅要求。
