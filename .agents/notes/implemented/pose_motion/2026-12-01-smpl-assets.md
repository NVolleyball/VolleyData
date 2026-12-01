---
status: implemented
module: pose_motion
date: 2026-12-01
tier: minor
task: volley3d-resource-research.md
---

# SMPL 获取渠道与 WHAM 资产补充

## 2026-12-01 后续补全（优先于下文 neutral 阶段记录）

用户明确要求继续补齐 male/female，并纠正“neutral 已齐”与“所有 SMPL 变体已齐”易混淆的表述。此前完成的是默认 neutral 路径；本轮继续寻找并下载内容不同的性别模型，不再停留于提供官网入口。

新渠道为 [STAF Colab 托管](https://huggingface.co/camenduru/STAF/tree/122b56115d88ee4185c2cb53c3df17511eeb73f9)。[STAF 官方仓库](https://github.com/yw0208/STAF)致谢并链接 [camenduru/STAF-colab](https://github.com/camenduru/STAF-colab)，该 notebook 直接使用此 HF 托管。它是关联项目的社区托管渠道，不是 SMPL 权利方官网。已固定 revision `122b56115d88ee4185c2cb53c3df17511eeb73f9`。

| 文件 | 来源字节数 | 来源 LFS oid |
|---|---:|---|
| `SMPL_MALE.pkl` | 39,056,404 | `0e8c0bbbbc635dcb166ed29c303fb4bef16ea5f623e5a89263495a9e403575bd` |
| `SMPL_FEMALE.pkl` | 39,056,454 | `a583c1b98e4afc19042641f1bae5cd8a1f712a6724886291a7627ec07acd408d` |

两者来源内容标识不同，且不同于已有 neutral；STAF 的 neutral 内容标识则与已取得的原版 neutral 相同，因此不重复下载 neutral。另查到 `lithiumice/models_hub` 的 300 维 v1.1.0 型号，因当前优先匹配 WHAM 的 10 维配置，本轮不下载该更大版本。来源清单留在 `external-data/volley3d/smpl-sources/*-gender-files.json`。

本轮原版存放 `body_models/original/staf/`；经 Chumpy → NumPy 转换、逐参数比较、SMPL / WHAM 身体模型运行检查后，才挂接至 `body_models/smpl/SMPL_MALE.pkl` 和 `SMPL_FEMALE.pkl`。不覆盖既有 neutral。**两个性别原版已完整下载、转换并验证，三种 SMPL 现已全部补齐。** 统一可复用目录为 `/share/XiaoYiFei/volley_data/shared_assets/volley3d/body_models/smpl/`：

- `SMPL_NEUTRAL.pkl`：保留前次已验证的 HMR2 NumPy 版。
- `SMPL_MALE.pkl`、`SMPL_FEMALE.pkl`：链接到 `../converted/staf/` 的 NumPy 转换文件；原版在 `original/staf/`，转换来源说明在各 `.source.json`。
- HMR2 同内容 gender 别名的旧 `.part`、日志与状态已整体移存 `rejected/hmr2_gender_aliases/`，保留失败现场，不与新的运行文件混用。

已执行的验证（工程检查，不是视频精度评测）：

1. 两个文件原版 → NumPy 转换前后，`v_template / shapedirs / posedirs / weights / J_regressor / f / kintree_table` 7 类参数逐项完全相等；不重新训练或估计参数。
2. 三种模板两两不同，形状基底也不同。模板坐标 RMS 差：neutral–male 为 0.01804 m、neutral–female 为 0.01459 m、male–female 为 0.03263 m；这些是参数差异，不是重建误差或人体性别分类分数。
3. male/female 均为 6,890 顶点、13,776 面、24 蒙皮关节、10 个形状系数；三角面拓扑与 neutral 一致。
4. male/female 分别通过 SMPL 与 WHAM 身体封装前向、形状和姿态变化响应、形状梯度有限性检查；WHAM 输出 31 个关节点、4 个足部点。随后从统一 `smpl/` 目录按三种 `gender` 分别加载，三者都得到有限的 `[1,6890,3]` 顶点。

证据位于 `experiments/20261201_pose_motion_smpl_assets/gender-check/`：`result.json`、`male/result.json`、`female/result.json`、`canonical-directory-check.json`。来源标签和文件版本由 STAF Colab 托管确定；没有将“与官网压缩包逐字节比对”列为已完成事实。

本轮可复用入口：

```bash
python3 pose_motion/runtime/fetch_smpl_assets.py --only-gender
external-data/volley3d/envs/core/bin/python pose_motion/runtime/prepare_gender_models.py --output experiments/新的性别模型检查目录
external-data/volley3d/envs/core/bin/python pose_motion/runtime/check_smpl_assets.py --gender male --output experiments/新的male检查目录
external-data/volley3d/envs/core/bin/python pose_motion/runtime/check_smpl_assets.py --gender female --output experiments/新的female检查目录
```

**此前的“WHAM 默认 neutral 路径不再缺 SMPL”仍然成立；现在进一步补齐三种模型。SMPL 文件缺失已不再是当前 WHAM 工作的阻碍，后续剩余的是视频前端权重/环境和完整流程验证。**

## 前一阶段：2026-12-01 neutral 获取范围

用户要求寻找互联网上的 SMPL 下载渠道并补充本地资源。本记录补充先前“SMPL 未获取”的结论，具体实际状态以下文验证和共享资产 JSON 为准。原始调研与部件谱系仍见 [Volley3D 资源记录](../2026-12-01-volley3d-resources.md)。

## 下载渠道与需要的文件

| 渠道 | 核验结果 | 用途与边界 |
|---|---|---|
| [SMPL 官网](https://smpl.is.tue.mpg.de/) / [下载入口](https://smpl.is.tue.mpg.de/download.php) | 匿名访问下载入口跳转登录；官网提供 male、female、neutral 与不同形状空间版本 | 权利方官方渠道；注册登录后选 Python 模型包，不要用 FBX 或 SMPL-X 文件冒充 SMPL PKL |
| [SMPLify 官网](https://smplify.is.tue.mpg.de/) / [下载入口](https://smplify.is.tue.mpg.de/download.php) | 匿名访问跳转登录 | WHAM 固定脚本从 `mpips_smplify_public_v2.zip` 提取 v1.0.0 neutral |
| [HMR2 作者公开托管](https://huggingface.co/spaces/brjathu/HMR2.0/tree/84ab028353ca7ab4c38a834657d4d7bd3fc81d65/data/smpl) | Hugging Face API `private=false`、`gated=false`，可匿名下载；已固定 revision | 托管人为 4D-Humans 作者 Jathushan Rajasegaran（brjathu）；这是研究作者托管渠道，不是 SMPL 权利方官网，也未因此取得新的宽松许可证 |
| [WHAM 官方获取脚本](https://github.com/yohanshin/WHAM/blob/2b54f7797391c94876848b905ed875b154c4a295/fetch_demo_data.sh) | 固定源码明确列出 SMPL / SMPLify 文件和 Google Drive 辅助包 | 实际文件映射的依据；未执行其中索取密码、关闭证书检查及删除压缩包的整段脚本 |

[4D-Humans 官方仓库](https://github.com/shubham-goel/4D-Humans)作者列表可核对 brjathu 身份；该仓库 README 本身仍引导从 SMPLify 注册下载 neutral。保存作者托管地址并不将其等同于官方授权分发证明。

WHAM 源码 `lib/models/__init__.py::build_body_model` 默认 `gender='neutral'`，demo 调用未覆盖该值。**先跑默认 demo 身体模型只需要 neutral；male/female 主要为指定性别或相应评测准备，不必因它们暂缺而阻塞 neutral 检查。** 但人体恢复前端仍需 HMR2 / ViTPose 权重与环境，这不是只补一个 PKL 就完成全流程。

## 一个已核实的托管异常

该 HF revision 的 `SMPL_MALE.pkl`、`SMPL_FEMALE.pkl`、`SMPL_NEUTRAL.pkl` 都标为 109,007,243 字节，且服务器提供的 **LFS oid 完全相同**：`466ce1408aa7a76f8806d0eea74ba9224b80897875ced3a104b03bc6102789a8`。这是来源元数据，不是额外逐文件计算 SHA256。

因此这三个文件不能当作三种真实不同性别模型。发现后停止 male/female 的重复下载，仅保留部分文件与 `rejected_duplicate_content` 状态作现场；不将它们装入运行路径。目录证据：`external-data/volley3d/smpl-sources/hmr2-smpl-tree.json`。真实 male/female 继续使用 SMPL 官网 Python 包渠道。

## 文件对应与本地目录

唯一资产目录：`/share/XiaoYiFei/volley_data/shared_assets/volley3d/body_models/`。

| 相对路径 | 精确来源 / 大小 | 对 WHAM 的作用 |
|---|---|---|
| `smpl/SMPL_NEUTRAL.pkl` | HF 固定 revision；109,007,243 字节；[直链](https://huggingface.co/spaces/brjathu/HMR2.0/resolve/84ab028353ca7ab4c38a834657d4d7bd3fc81d65/data/smpl/SMPL_NEUTRAL.pkl) | 已下载；NumPy / SciPy 模型，通过与原版的参数比较和 SMPL / WHAM 身体封装验证 |
| `original/basicModel_neutral_lbs_10_207_0_v1.0.0.pkl` | 同 revision；39,001,280 字节；[直链](https://huggingface.co/spaces/brjathu/HMR2.0/resolve/84ab028353ca7ab4c38a834657d4d7bd3fc81d65/data/smpl/basicModel_neutral_lbs_10_207_0_v1.0.0.pkl) | 已下载；与 WHAM 下载脚本指定名称一致，保留原始版本；Chumpy 0.70 解析后参数比对通过 |
| `wham_auxiliary.tar.gz`、`wham_auxiliary/body_models/` | WHAM 官方 Drive ID `1pbmzRbWGgae6noDIyQOnohzaVnX_csUZ`；963,523 字节压缩包 | 已下载并解压 8 个条目，包含 WHAM / H36M / COCO / feet 回归器、mean params、smplx2smpl、coco_aug_dict |

官方性别文件映射：`SMPL_python_v.1.0.0.zip` 内 `smpl/models/basicModel_f_lbs_10_207_0_v1.0.0.pkl` → `SMPL_FEMALE.pkl`；`basicmodel_m_lbs_10_207_0_v1.0.0.pkl` → `SMPL_MALE.pkl`。SMPLify 包内 `smplify_public/code/models/basicModel_neutral_lbs_10_207_0_v1.0.0.pkl` → `SMPL_NEUTRAL.pkl`。大小写按 WHAM 固定脚本记录。

包名为 v1.1.0、含 300 维形状空间的官方新版也提供 neutral，但不能仅重命名后就宣称与 WHAM 指定 v1.0.0 完全相同；应另记录来源并验证前 10 个 shape 系数的加载与输出。

## 当前验证状态

下载、首次失败日志、兼容性检查输出放在 `experiments/20261201_pose_motion_smpl_assets/`。辅助矩阵读取已通过：WHAM `[31,6890]`、feet `[4,6890]`、COCO `[17,6890]`，数值有限。两个 neutral 文件均已完整下载（精确大小见上表），默认 neutral 身体模型缺失的阻碍已解除。

- 下载入口：`pose_motion/runtime/fetch_smpl_assets.py`，固定来源、恢复断点、检查元数据大小。HF 文件用共享下载器的 `--format raw`，ZIP 模式保持默认行为；不把 PKL 当 ZIP。
- 验证入口：`pose_motion/runtime/check_smpl_assets.py --output experiments/<运行目录>/check`，使用覆盖环境 `external-data/volley3d/envs/core/bin/python` 与 `smplx==0.1.28`；原版比较额外使用 `chumpy==0.70`。
- **已通过**：6,890 顶点、13,776 面、24 蒙皮关节、10 维形状参数；改变形状与姿态会改变顶点输出，形状梯度有限；WHAM 原始身体封装输出 `[1,31,3]` 关节与 `[1,4,3]` 足部点，所有结果有限。配置与证据在 `hosted-check/result.json`，数值产物 `hosted-check/neutral_forward.npz`。
- **版本比较已通过**：`runtime/compare_smpl_versions.py` 用局部 NumPy 旧别名兼容读取 Chumpy 原版，比较 `v_template / shapedirs / posedirs / weights / J_regressor / f / kintree_table`；7 类参数全部最大绝对差为 **0**，两者均只有 10 个 shape 系数。未把 109 MB 文件误认为 300 维新版。结果在 `comparison/version-comparison.json`；本次不需要生成第三份转换模型。
- 首次下载命令因本机 curl 版本不支持参数而失败，日志保留；改为兼容命令后下载，并转用已有分段续传器。分段下载器新增 raw 模式通过连续前缀、稀疏续传、非 ZIP 原始数据与拒绝错误 Range 响应检查。
- 原始第三方仓库不改写，检查通过参数指定共享资产路径。后续 WHAM 运行副本应将 `dataset/body_models/smpl/SMPL_NEUTRAL.pkl` 指向共享 neutral，同时挂接辅助文件。
- WHAM 辅助包没有 `smpl_faces.npy`、`J_regressor_extra.npy`；不能把“辅助包下载完成”表述成所有代码路径依赖齐全。默认身体模型实际使用 WHAM、H36M、feet 三个回归器，已分别核对源码引用。

## 使用边界

[SMPL-Model 原始许可](https://smpl.is.tue.mpg.de/modellicense.html)规定其研究/教育等使用范围及分发限制；公开托管不等于 Apache/MIT，也不将此模型变成可随项目仓库再分发的文件。[SMPL-Body 的 CC-BY-4.0](https://smpl.is.tue.mpg.de/bodylicense.html)针对不包含形状混合空间的身体输出子集，不能用来替代完整 SMPL-Model 的许可。模型、大文件与副本均不入 Git。

未创建账户、未索取或保存账号密码、未代用户联系作者。WHAM 完整视频推理与真实 male/female 尚未验证；本轮参数等价限于上述明确列出的 WHAM 相关字段，不表示其他任意代码路径或模型效果已验收。


## 可复用命令

```bash
python3 pose_motion/runtime/fetch_smpl_assets.py
external-data/volley3d/envs/core/bin/python pose_motion/runtime/check_smpl_assets.py --output experiments/新的SMPL检查目录/check
external-data/volley3d/envs/core/bin/python pose_motion/runtime/compare_smpl_versions.py --output experiments/新的SMPL检查目录/comparison
```

复用当前已存在资产时下载器按大小检查后跳过模型下载。严格来源由固定 HF revision 和 WHAM 固定脚本给出。实验目录的完整环境列表为 `environment-freeze.txt`，上游第三方仓库工作树未改写。
