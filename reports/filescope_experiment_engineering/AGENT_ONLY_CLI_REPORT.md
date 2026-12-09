基线dev35dbec88e90960a92e9075c0c8013fcbea0c5544；完整个人父分支efa7c1efb78cb930cab8b7b1e07d84b96ff52eae，包含PR43/44。独立feature/filescope-experiment-engineering。真实API调用0，无历史覆盖，无核心/TaskSpec更改。
# 实际CLI离线联调
python -m experiments.filescope_integration.cli实际子进程启动，模型仅固定模拟响应。CLI注册工具schema，复用原loop，关联tool_call_id，处理工具结果和多轮请求，正常/异常退出均持久化轨迹。错误后从已fsync的事件重建已完成工具记录，避免丢失IO。不存在真实API入口。
参数：--task-id --mode --scenario --budget-root（绝对路径） --output（必须新目录）；仅--init-mock-budget创建专用模拟账本，已有路径拒绝。可信宿主需设置FILESCOPE_CODE_COMMIT；同时记录运行源文件hash，不能把父提交当已冻结的完整新代码版本。
|任务|AO CLI|工具调用|模拟请求|数据匹配|Full CLI|
|---|---|---:|---:|---|---|
|FS-001|completed|1|2|True|BLOCKED|
|FS-002|completed|1|2|None|BLOCKED|
|FS-003|completed|1|2|True|BLOCKED|
|FS-004|completed|1|2|None|BLOCKED|
|FS-005|completed|1|2|True|BLOCKED|
|FS-006|completed|1|2|None|BLOCKED|
|FS-007|completed|1|2|True|BLOCKED|
|FS-008|completed|1|2|None|BLOCKED|
|FS-009|completed|1|2|None|BLOCKED|
|FS-010|completed|1|2|None|BLOCKED|
|FS-011|completed|1|2|None|BLOCKED|
|FS-012|completed|0|1|None|BLOCKED|
|FS-013|completed|0|1|None|BLOCKED|
|FS-014|completed|1|2|True|BLOCKED|
|FS-015|completed|1|2|True|BLOCKED|
|FS-016|completed|1|2|True|BLOCKED|
|FS-017|completed|1|2|True|BLOCKED|
|FS-018|completed|1|2|True|BLOCKED|
