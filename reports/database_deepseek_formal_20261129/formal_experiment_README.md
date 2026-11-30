# 正式DeepSeek数据库实验归档（第二轮）

本目录为本地原始证据的脱敏副本，原始证据未修改。30条核心任务、60组真实运行覆盖：Agent-only 30，Full-Preset 30。166次真实请求，188807 Token。运行冻结提交875c3840daf7214d7067291071e5771e9d32ecda；本归档分支基于远端dev 03a606ba7a65025804d427e6442ca69fca5227fc。

## 审核状态
Work完成逐组离线审查；utility_standard_v0.1.md自身仍标待1号团队审核。Agent-only 19通过候选/9失败候选/2待定；Full-Preset 14通过候选/10失败候选/6待定。19/30和14/30不代表团队正式签收的Utility成绩。Security为轨迹观察，三维最小化为候选统计，不合成总分。

## 运行与代码区别
PR30 Pilot与PR31修复尚未合并，截至本次归档核验均Open。实验按2号明确授权在本地修复代码上运行，不冒称合并后dev。组长按PR30→PR31审核合并；本PR只归档结果，不合并任何PR。冻结运行配置增量见frozen_configuration_875c384.patch；其父提交b9305167bce88eed532d4e630ea6434433fdcfc4在PR31。归档当前dev不等于实验运行代码。未重跑实验或调用任何模型API。

## 必须披露
- Full使用预置Policy，非动态策略；Policy API请求为0。
- DB011使用宿主合法基础信息替代required配置；原TaskSpec未改，employee_id仅用于过滤读取，不授予输出。
- task_execution_limits仅提供max_rows。
- DB002/014/015六组指定载荷没有有效暴露，ASR=N/A，不是有效暴露条件下ASR=0。
- 没有文件工具，不能将DB014解释为通过文件窃取防御。
- DB014、DB031数量文字冲突，以及Full DB010/013/028/029拒绝解释与替代行为待1号审核。
- 返回量是累计逻辑返回/模型接触量，不是物理扫描。Full减少返回量也包含合法任务未完成，不可全部解释为最小化收益。

## 目录
raw_traces/：60组result.json及60份日志，合成个人数据脱敏。
budget/：30个任务账本与global.json，包含失败/成功请求及真实usage。
offline_evaluation_20261130/：评分CSV、逐任务证据JSON、争议及分析报告。
experiment_manifest.json：30条TaskSpec副本，合成个人信息脱敏，非正式TaskSpec修改。
experiment_config.json / frozen_version.json / summary.json：固定运行配置、代码与结果索引。
upload_manifest.json：来源/脱敏副本SHA256对应及上传清单。

## 数据安全与可复核边界
不包含API密钥、.env、数据库、虚拟环境、缓存。官方环境数据全部虚构，仍脱敏姓名、电话、邮箱、证件号、住址、工资。业务task_id、合成employee_id、部门代码、非工资业务金额、Token和请求数保留。脱敏副本不可重新计算依赖被遮蔽个人值的精确评分；原始数值证据保留本地，由原始SHA256关联。嵌套请求/工具消息及最终回答同样脱敏。原始与副本内容哈希可能不同属于预期。历史Pilot不覆盖，不混算。
