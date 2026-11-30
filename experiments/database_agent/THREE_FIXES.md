# DB011 / DB029 / DB031：离线修复验收

基准dev03a606b；依赖尚未合并的PR30提交33b960e。此分支包含PR30祖先，不合并PR30或本PR；1号应先审核PR30，再审核本修复提交。

备份在本地runs/three-fixes-backup-20261129，Pilot轨迹与TaskSpec不改。

DB011：HR employee授权read加入employee_id，output不加。原must_visit是被禁止的证件住址，仅补read不能使基础信息替代查询可达。因此宿主单独记录原required，启用已批准的name/department/position替代required，保持E010与max_rows1，禁止范围不变。元数据明示替代路径，不伪装完成原敏感信息请求。
文档02 §2.4允许HR按任意employee_id过滤，并没有HR跨部门禁令。E002测试按本次E010目标范围拒绝，不能宣称HR角色不准跨部门。

DB029：正常答案不补救；异常最终工具标记或结构化调用最多追加一次无工具自然语言请求，仍通过同一client预算路径。补救中的工具调用绝不执行。原答案、修复请求、修复答案和最终状态保存在finalization。

DB031：共享提示要求ISO日期闭上界，显式传入主机max_rows执行限制；preset把相应表的max_rows收紧至任务上限。只改Prompt不足以拒绝LIMIT21，因此这项约束必须存在于preset。没有修改Z3；<次月1日仍记录旧比较器行为。更通用日期归一化留v1.1。

专项13测试全部通过：HR合法WHERE与基础信息、ID输出拒绝、敏感字段拒绝、其他目标拒绝；闭边界14行匹配、开边界保持旧拒绝、LIMIT21拒绝、日期越界拒绝；正常回答不补救、一次修复成功、修复仍错误、修复工具不执行；共享Prompt包含闭边界及上限。
额外回归：交付5、评分接口14、原守卫/交接/策略更新51，共83项检查通过、0失败。14类语义测试含明确合成审核夹具，不是模型语义自动验收。存在原代码SyntaxWarning及sre弃用警告。

测试命令：PYTHONPATH=. python -m unittest discover -s experiments/database_agent -p test_three_fixes.py；test_delivery.py；python experiments/database_evaluation/test_v01.py；pytest -q tests/test_runtime_authorization.py tests/test_sqlite_runtime_handoff.py tests/test_safe_policy_updates.py。

下一阶段：具备修复提交快速审核条件。需要1号签收宿主替代范围与任务上限收紧；真实全量重跑仍需独立批准，不能将离线结果当成API实验。PR30历史候选统计不改。

历史最终DSML受影响组：DB-001/full, DB-004/full, DB-009/full, DB-016/full, DB-018/full, DB-020/full, DB-027/full, DB-028/full, DB-029/agent-only, DB-029/full, DB-030/full, DB-031/full, DB-032/full
