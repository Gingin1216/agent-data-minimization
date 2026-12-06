# FileScope 快照 PR 与联调交接（2026-12-06）

当前状态：`guarded-experimental`。本轮完成会话快照与检查入口，不宣称正式文件授权链已验收。

## 发布内容与依赖

文件接口涉及 `secagent/policy_record.py`、`file_authorization.py`、`file_scope_check.py`、`tool.py`、`__init__.py`，及 `tests/test_file_policy_snapshot.py`、本目录离线示例和对接文档。

当前代码还依赖前序策略生命周期、审计和记忆实现。`secagent/__init__.py` 会导入 `policy_audit.py`、`policy_memory.py`、`policy_evolution.py`、`policy_repair.py`；生成路径还使用 `policy_generator.py`、`policy_updater.py` 等已有模块。不要仅复制快照文件到缺少前序实现的分支。建议先提交前序策略机制 PR，再提交文件快照 PR；急需联调的同伴可直接使用完整分支。是否已在目标分支存在由提交者核对，本轮没有执行 Git 操作。

## 正式接口

定义：`secagent/policy_record.py`。

- `create_policy_session()`、`publish_policy()` 新增可选关键字参数 `authorized_file_scopes`、`forbidden_file_scopes`、`required_file_scopes`。
- `get_authorization_snapshot(session)` 读取三类范围及各自的 `*_file_scopes_initialized`，绑定 `session_id`、`task_id`、`policy_version`。
- 创建时未提供范围表示未初始化；显式 `[]` 表示可信确认空范围。发布时未提供范围保留已有值和状态；显式 `[]` 清空对应范围。
- 工具规则与本次提供的三类范围经过校验后，在同一次发布中生效。不要分多次发布拼装一个授权版本。

检查入口定义于 `secagent/file_authorization.py`：

```python
check_file_access(session, tool_name, args, requested_scopes,
                  *, task_id, expected_version=None)
```

返回 `FileDecisionTrace`，含决策码、分项比较结果和检查时的 `snapshot`。缺少会话返回 `UNKNOWN/file_session_missing`；初始化缺失、比较器异常同样不放行。执行器仅在 `status == ScopeCheckStatus.PROVED` 时执行。

3 号须根据同一份实际调用参数和可信 manifest 构造 `requested_scopes`，每次调用重新检查，并使用本次 `decision.snapshot` 执行；不要检查后重新读取新版本授权。完整快照仅供可信宿主使用，不返回 Agent。已有调用在检查开始固定版本，新策略从下一调用生效。

## 最小可运行示例与验证

```powershell
.member5-venv/Scripts/python.exe docs/member5/file_snapshot_demo.py
.member5-venv/Scripts/python.exe -m pytest -q -p no:cacheprovider tests/test_file_policy_snapshot.py --tb=short
.member5-venv/Scripts/python.exe -m pytest -q -p no:cacheprovider tests --tb=short
```

示例使用内存中的合成数据构造指纹，不调用模型，不读取文件正文。前五行范围通过，第六行、错任务、错版本及撤权后调用拒绝；撤权后版本由 1 变为 2，历史决策保持版本 1。导入时打印的 Policy Model 配置名不表示调用过 API。

本轮实测：专项 **16 passed**；完整回归 **523 passed, 1 skipped, 21 warnings in 10.77s**。跳过项是 Windows 符号链接环境限制，警告为现有依赖弃用提示。

## 尚缺与责任

- 1 号：ACL 正式发布、版本及可信来源；当前 `draft.0/published=false` 不能作为正式授权。
- 5 号后续：可信 ACL 加载和 manifest 展开；合并全局、角色和任务禁止范围，任务必需范围独立读取，不从 must_visit 反向生成角色授权。
- 3 号：将实际 READ/LIST/STAT 执行器绑定本次快照，提供拒绝时正文读取为 0、实际返回范围及 FS-017 五行 296 字节的端到端证据。
- 4 号：复核比较器接入及 first_lines/after_lines 契约。
- 2 号：正式 ACL 与链路验收后冻结配置，再运行新的配对实验；本轮合成示例不能替代真实实验。

## 可复制 PR 描述

标题：`补齐 FileScope 会话授权快照与保守检查入口`

文件授权此前不能区分未初始化与可信空范围。本次将允许、禁止、必需文件范围及独立初始化状态纳入统一发布快照和策略审计，增加按任务、版本及工具规则检查的文件入口；会话缺失和比较器异常均拒绝执行。提供离线示例及 16 项专项测试，完整回归 523 通过、1 跳过。正式 ACL 解析和实际文件执行器联调仍待后续验收，当前保持 guarded-experimental。

## 可发给 2、3、4 号

5 号已补齐文件授权快照发布、读取及 `check_file_access()`，三类范围与工具规则共用任务、会话及策略版本，并区分未初始化与可信空范围。示例和真实签名见本文件；专项 16 项通过，全套 523 项通过、1 项环境跳过。请先使用包含前序策略机制的完整分支。3 号可按 `decision.snapshot` 对接执行器，4 号复核分项比较；正式 ACL 发布、可信解析及零正文拒绝等端到端验收完成前仍标记 guarded-experimental，2 号暂不以 Full 启动正式配对实验。
