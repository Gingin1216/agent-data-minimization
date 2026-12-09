基线dev35dbec88e90960a92e9075c0c8013fcbea0c5544；完整个人父分支efa7c1efb78cb930cab8b7b1e07d84b96ff52eae，包含PR43/44。独立feature/filescope-experiment-engineering。真实API调用0，无历史覆盖，无核心/TaskSpec更改。
# 准入
PASS：独立CLI离线协议、AO隔离读、逐任务双组配置一致、模拟预算持久化和跨进程停止、评分调用、轨迹哈希/防覆盖、JSONL及历史隔离。
BLOCKED：正式ACL可信发布与加载、Full18条正式授权端到端、所有正式决策/审计事件在真实路径上的验收。
NOT RUN：36组真实Agent实验，真实模型/usage/延迟，当前不得建议启动。
本轮12项CLI+既有受影响回归119通过（包含12CLI）；随后新增3个预算/覆盖测试后最终CLI15通过，两轮不能直接相加。未机械重跑整套634项。日志与XML保留。
