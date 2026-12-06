# 18条双组离线准入
逐任务/组见offline_36_readiness.json，共36行。Full18组BLOCKED：正式已发布ACL缺失；Agent-only18组NOT IMPLEMENTED：基线隔离执行器尚未补齐。均非实验成绩，Utility/IO未知null，不将零请求冒充零暴露。没有重新运行任何历史任务。
新宿主单元与队友快照/执行器组合41项通过，3项现有警告；属于测试授权的接口验证，不是18条全量验收，也不是模型结果。

## 最新增量（覆盖前文实施状态）
BaselineExecutor现已实现，复用受限物理IO辅助函数但不调用项目Gate；已有测试验证无Gate及路径逃逸拒绝。run_registered_agent适配原Agent循环。固定模拟Agent已实际执行：AO16项工具协议PASS、FS012 DELETE未实现、FS013无单文件探针BLOCKED；Full18项因正式ACL缺失BLOCKED。均不是Utility成绩。详细36行见mock_protocol_v1/offline_36_readiness.json。较早offline_36_readiness.json保留为实现前准入清单，不是最新执行结果。
完整回归634 passed、1 skipped、9 subtests passed、3 warnings；覆盖新增10项及既有套件，不和较早41项相加。
