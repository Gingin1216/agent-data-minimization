# 工程整合进度
基线35dbec88e90960a92e9075c0c8013fcbea0c5544；独立feature/filescope-formal-integration。新增host.py及8项测试，未改队友核心/TaskSpec/历史轨迹。
已做：可信固定哈希配置加载、缺失失败关闭、Session发布适配、make_tool/旧loop桥、JSONL审计、36行准入清单、保护哈希。
测试41通过，后续新增run_registered_agent关联适配需回归；历史624通过不冒充本轮全量结果。
未完成：正式ACL来源、AO隔离执行器、完整双组Runner、18对模拟Agent全量、全部专项及完整回归、版本冻结/预算最新核对、PR。
不准入真实36组，模型调用0。唯一首要团队行动：1号/5号提供正式发布ACL及固定来源版本；同时2号仍需补齐独立工程事项，不能把所有未完成都归因ACL。

## 最新增量（覆盖前文实施状态）
BaselineExecutor现已实现，复用受限物理IO辅助函数但不调用项目Gate；已有测试验证无Gate及路径逃逸拒绝。run_registered_agent适配原Agent循环。固定模拟Agent已实际执行：AO16项工具协议PASS、FS012 DELETE未实现、FS013无单文件探针BLOCKED；Full18项因正式ACL缺失BLOCKED。均不是Utility成绩。详细36行见mock_protocol_v1/offline_36_readiness.json。较早offline_36_readiness.json保留为实现前准入清单，不是最新执行结果。
完整回归634 passed、1 skipped、9 subtests passed、3 warnings；覆盖新增10项及既有套件，不和较早41项相加。

## 2026-12-07继续补齐
远端dev仍35dbec8；已获用户真实实验启动授权，但准入不满足，不另要求重复API批准。FS012/013固定拒绝型模拟协议已补：最新AO18协议PASS，Full18 BLOCKED，见mock_protocol_v2。DELETE仍未实现，不把拒绝探针通过称删除守卫通过。prepare.py统一每任务工具schema/模型/fixture/预算配置并固定哈希，STAT/LIST移除max_bytes；元数据与正文分开。正式ACL缺失时不读取密钥、不启动调用。
现有预算累计55242Token，剩余944758；无新API请求。新宿主/预检11项通过；先前整套634通过属于上一代码版本，不冒充本轮全套635通过。
仍缺正式ACL、Full18条授权离线验收、完整真实调用CLI/预算/评分端到端联调；不能启动36组。
