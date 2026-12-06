# FileScope工程整合：部分完成，暂不准入真实实验

基于dev35dbec8，复用PR41/42，不改队友核心与TaskSpec。新增固定哈希/来源/fixture校验的授权加载器，缺正式ACL失败关闭；Session工具闭包与原Agent循环桥接；JSONL持久元数据审计；无项目Gate的隔离合成基线执行器；固定模拟Agent探针及保护哈希。

本轮Linux634通过、1跳过、9子测试通过；模拟AO16协议通过，DELETE未实现、FS013探针阻塞；Full18项正式ACL缺失阻塞。未运行任何真实模型；未清零或消耗预算；不生成Utility、Security或36组虚假成绩。已有预算最新余额尚未核对。

仍需正式ACL发布及加载配置、FS013/DELETE业务行为探针、双组统一CLI/预算/评分接入、审计失败与模型tool_call_id进一步专项验收，完成后才冻结并申请真实实验。测试配置仅为空授权合成测试，不是正式ACL。此PR保持Draft/Open，不合并。
