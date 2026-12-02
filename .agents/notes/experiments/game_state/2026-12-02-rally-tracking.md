---
status: implemented
module: game_state
date: 2026-12-02
tier: minor
task: vnl-court-jump-validation.md
---

# 完整一分、场上全员的持续身份与2D轨迹

## 问题与完成边界

用户在上一版自动起落/脚点流程反馈“看起来不错”后，要求扩至整个小分和场上所有队员，展示例子。本批沿用原女排16121_r001和男排18949_r143，不另挑好片；输出双方各6个回合内持续身份、完整视频、同步全场图、短缺口估计与未知状态。运行和交付完成，质量尚待人类验收。

**12个持续身份名额不等于每帧12人均被观测或准确定位。** 身份为L1–L6/R1–R6，不是球衣号码或实名；身份内部仍可能串人。女排场地位置可用短缺口估计覆盖全主镜头，男排仍有位置缺失和被拒绝的自动落地段。未声称零ID切换或高精度全员追踪。

## 冻结配置、输入与复用

- 协议`vnl_rally_tracking_v1`；唯一参数`plan.json`，唯一汇总`results.json`；`clips/<id>/result.json`只是相同结果的分片，不是另一版分数。`source/`保留最初实现，`source/final/`保存实际完成的代码和测试。
- 原片/完整MOT及旧逐帧标定：`${VOLLEY_DATA_ROOT}/Archived/eval/20261201_game_state_court_jump/`。女排330帧、约29.97fps，男排425帧、25fps，共755帧；原视频未截掉前后特写。
- 人体足点和起落结果复用`${VOLLEY_DATA_ROOT}/Archived/eval/20261202_game_state_auto_grounding/inference.json`；对应WHAM及接触资产仍在原归档。不重跑昂贵前端，不使用人工起落/脚点输入，不由agent逐人选取名额或指定轨迹合并。
- 原标定有效区间女排75–240、男排72–312。96×54缩略图相邻帧平均绝对差大于40视为切镜，选择包含既有标定的同一镜头；本批得到64–240及67–320，涵盖发球和得分结束。这里不是独立自动回合事件识别器，未给死球逐帧真值。
- 同一镜头内从原标定边缘向外KLT传播，新增女排11帧、男排13帧，全部获得H；不得跨切镜传播，一步失败后的余段保持缺失。原H与滤波协议不变。原始球场锚点仍来自人工。

## 全员身份、关联与位置状态

1. 将所有MOT轨迹的框底投影到球场，按中位x区分左右；中位位置须落在球场外扩3m内，时长至少占主镜头15%。每侧按覆盖时长选择6名，缺名额则失败，不虚构人物。本批女排原D2–D13选中，单帧D14未入名额；男排D1–D12选中。
2. 未入名额的碎片与持续身份作一对一匹配：同侧、无时间重叠、间隔不超过1.2秒、距离不超过4m及0.5+6×间隔秒、上身HSV直方图Bhattacharyya距离不超过0.6；联合代价差不足0.2拒绝歧义。不是专门训练的ReID模型。
3. 男排自动关联D9→D13为L3：中间缺18帧，端点距离1.503m，外观距离0.413。关联标记为自动候选，未经人工身份认证；不因缺人强行关联。女排单帧D14与已有轨迹重叠，保留为排除碎片。
4. 优先使用既有自动修正足点；缓存以外或无人体结果时明确回退框底。短位置缺口最多0.8秒，端点隐含速度不超过8m/s才线性插值。未通过起落端点检查的区间仍无坐标，不能被通用补洞再次填上。
5. 每帧每身份都输出状态：有框观测、短缺口估计、画外估计、未知、落地拒绝、非主镜头。没有可靠坐标就存null，不把上一位置冻结为实测；不跨特写镜头关联发球员/教练/观众。
6. 沿用原1.3Hz五阶Butterworth处理框底/缺口部分；已有自动脚点与腾空端点保留，不二次滤波污染。没有为本批另标起落帧、鞋底点或逐帧身份。

## 结果：输出覆盖，不是准确率

统计范围是各自完整主镜头，含发球前与死球后少量余量；不是经过逐帧标注的纯活球时段。

| 项目 | 女排16121_r001 | 男排18949_r143 |
|---|---:|---:|
| 主镜头帧范围 | 64–240 | 67–320 |
| 主镜头帧数 | 177 | 254 |
| 持续身份 | 6+6 | 6+6 |
| 有框人帧 / 全部人帧 | 2118 / 2124 | 2950 / 3048 |
| 有框人帧覆盖 | 99.72% | 96.78% |
| 同时有12个框的帧 | 171 | 169 |
| 同时有12个2D位置的帧（含估计） | 177 | 192 |
| 位置缺失或拒绝人帧 | 0 | 65 |
| 跨ID自动关联 | 0 | 1 |
| 沿用自动腾空候选 | 10 | 19 |

女排补6个人帧缺口。男排补49个人帧缺口，另有49个人帧位置未知、16个人帧自动落地拒绝；有框覆盖包括这16帧，因此不能把有框覆盖理解为可靠地面位置覆盖。两片合计12×431=5172人帧，原视频755帧全部交付。

男排主要边界：L4/D10共29帧缺失（摇镜、画外），L5/D11开头3帧和L6/D12开头4帧未出现；R2/D3尾部13帧缺失；R6/D7的77–92帧继承前版端点拒绝，不伪装成完整腾空修正。L3的18帧遮挡关联处用空心点明确标估计。

旧人体缓存之外，女排11帧与男排13帧仅做框底回退，**没有宣称整个原片逐帧均有网格足点**。29个腾空候选不是29个真实跳跃。网口重叠、换脚、卧倒救球、同ID内串人仍是本轮质量风险。

## 交付与验证

- 审阅：[整分全员](http://127.0.0.1:18765/r/vnl-rally-tracking/review/index.html)；可用`?clip=18949_r143`直接打开男排，`&frame=297`定位碎片接续。原视频与俯视图同步，身份高亮、逐帧、慢放、完整覆盖时间线及远程意见保存均已实现。
- `review/<id>-all.mp4`是完整原片加12身份与全场图的独立叠加视频；`review/fragment-association-audit.jpg`保留男排278/288/297/307帧，`review/visual-audit.json`为助手抽查结论，不是人工验收。
- 5项算法契约测试通过：名额不足不伪造、短重复碎片排除、同侧非重叠且无歧义关联、长缺口/超速拒绝、切镜不跨越和落地拒绝不能被插值恢复。
- `validation.json`：原片与叠加视频4个文件完整解码，帧数330/425一致；24条状态长度正确、各名额不共用同一MOT身份、非主镜头无位置和框、拒绝段保持未知。
- `browser-test/validation.json`：真实Chrome检查2片播放/逐帧/末帧、24个身份选择、切镜空图、保存重读、版本冲突/断线保留输入、移动端无横向溢出通过；页面异常为空。测试审批在隔离副本，正式`review/approval.json`仍pending。
- HTTP资源/视频Range与直达链接验证见`http-validation.json`及`browser-test/direct-link-validation.json`。服务端验证不等于用户本机体验或算法质量验收。
- 开发中null数组转换、NumPy整数JSON序列化及基础环境缺视频编码后端的问题已修复，现场日志与说明保留在运行目录；最终报告使用已有WHAM环境，无新安装。

## 数据路径与复现

归档：`${VOLLEY_DATA_ROOT}/Archived/eval/20261202_game_state_rally_tracking/`；审阅注册表指向归档。代码入口`game_state/runtime/rally_tracking.py`，解释器沿用WHAM环境，不需要GPU。

```bash
source ./paths.local.sh
external-data/volley3d/envs/wham/bin/python game_state/runtime/rally_tracking.py \
  --experiment experiments/20261202_game_state_rally_tracking_rerun \
  --source "${VOLLEY_DATA_ROOT}/Archived/eval/20261201_game_state_court_jump" \
  --grounding "${VOLLEY_DATA_ROOT}/Archived/eval/20261202_game_state_auto_grounding" prepare
external-data/volley3d/envs/wham/bin/python game_state/runtime/rally_tracking.py --experiment experiments/20261202_game_state_rally_tracking_rerun run
external-data/volley3d/envs/wham/bin/python game_state/runtime/rally_tracking.py --experiment experiments/20261202_game_state_rally_tracking_rerun report
```

这是在给定回合、MOT/人体缓存及标定前提下的自动批处理扩展，不是任意整场原视频的一键精确全员重建。新镜头、名单筛选、长遮挡、多次ID切换和新视频泛化仍须另外验证。
