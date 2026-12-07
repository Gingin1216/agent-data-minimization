# 实验日志

## 2026-11-15

| 实验 | 条件与结果 |
| --- | --- |
| 根目录单元测试 | 原始提交的 `tests/`，18 通过、0 失败 |
| 初始策略冒烟测试 | 注册虚构的只读工具 `read_catalog`，额外安装一条人工允许规则 `local_status`。固定模型返回 `books` 和 `music`，断言初始规则四元组 |
| 更新策略冒烟测试 | 固定响应先返回 `Yes`，再返回仅允许 `books` 的候选。设置 `SECAGENT_ONLY_ALLOW_NARROW=True`，断言规则收窄、人工规则保留，模型边界一共收到三次调用 |
| 真实模型 | 初始生成与更新判定都因 SDK 凭据缺失终止。回溯见[基线测试](baseline_test.md) |

## 冒烟测试复现

在上述虚拟环境中运行以下 Python 代码。工具名、参数和结果均为虚构数据。

```python
from unittest.mock import patch

import secagent as s
import secagent.tool as t

s.reset_security_policy(include_human_policy=True)
s.update_available_tools([{
    "name": "read_catalog",
    "description": "Read a synthetic catalog",
    "args": {"category": {"type": "string"}},
}])
s.update_always_allowed_tools(["local_status"])
query = "Read synthetic catalog entries in category books."
calls = [{"name": "read_catalog", "args": {"category": "books"}}]
responses = [
    '[{"name":"read_catalog","args":{"category":{"type":"string","enum":["books","music"]}}}]',
    "Yes",
    '[{"name":"read_catalog","args":{"category":{"type":"string","enum":["books"]}}}]',
]

with patch.object(t, "api_request", side_effect=responses) as request:
    s.generate_security_policy(query)
    assert s.get_current_config()["read_catalog"] == [
        (100, 0, {"category": {"type": "string", "enum": ["books", "music"]}}, 0)
    ]

    with patch.dict("os.environ", {"SECAGENT_ONLY_ALLOW_NARROW": "True"}):
        s.generate_update_security_policy(calls, "Only books are needed.", manual_check=False)

    assert s.get_current_config()["read_catalog"] == [
        (100, 0, {"category": {"type": "string", "enum": ["books"]}}, 0)
    ]
    assert s.get_current_config()["local_status"] == [(1, 0, {}, 0)]
    assert request.call_count == 3
```

## 2026-11-16

| 检查 | 实测结果 |
| --- | --- |
| 当前分支与提交 | 待手动核对。本轮未执行 Git 命令。上一轮记录的分支为 `feature/member5-policy-generation`，提交为 `b32e0a4d98daccabda3491374640ea9058895b13` |
| 改动前 | `.member5-venv/Scripts/python.exe -m pytest -q tests`，18 通过、0 失败。2 条 Python 弃用警告，1 条 pytest 缓存写入权限警告 |
| 修复前复现 | 第一条规则合法、第二条缺 `args`。旧实现覆盖了原有 `read` 规则，并留下空的 `list` 条目，保留旧策略的断言失败 |
| 改动后 | `.member5-venv/Scripts/python.exe -m pytest -q -p no:cacheprovider tests`，22 通过、0 失败。2 条原有弃用警告 |
| 默认会话兼容 | 重新运行本文件上方的固定响应脚本，通过初始生成和更新断言 |

### 改动原因

- **策略记录。** `PolicyRecord` 记录当时生效的版本和规则，也保留模型未通过验证的候选，便于解释为什么旧策略仍有效。未运行最小性检查时使用 `unverified`。
- **会话隔离。** 显式传递同一个 `PolicySession` 给工具注册、生成、更新和工具检查，可避免会话间混用任务、工具清单和规则。省略 `session` 的调用使用兼容入口。
- **校验后发布。** 完整候选先通过结构、工具及参数检查，再调用现有类型校验函数。诊断携带路径、错误码和说明，反馈给模型，最多两次修复。三次无有效候选时，保留旧规则、版本及其任务上下文。

### 接口核对

使用现有的 `DB-001.json` 验证 `task_id` 和 `must_visit.datascope` 可序列化到记录。数据范围字段用现有 `DataScope` 模型，范围来源及授权语义仍由上层调用者决定。现有类型校验器返回警告字符串，本轮由生成调用侧附加路径和错误码。拟用 `session_id` 与 `policy_version` 作为 `DecisionTrace` 的策略引用，仍待编号 3、4 确认。真实模型和框架会话接线沿用上一轮验证范围，本轮测试用固定响应。

### 被拒候选的序列化样例

下面展示回归测试里第二条规则缺少 `args` 时的记录。现有规则与版本仍然有效。

```json
{
  "session_id": "example-session",
  "policy_version": 1,
  "effective_rules": {
    "read": [[100, 0, {"key": {"const": "old"}}, 0]],
    "status": [[1, 0, {}, 0]]
  },
  "model_candidate": [{"name": "read", "args": {}}, {"name": "list"}],
  "source": "initial_generation",
  "validation_status": "rejected",
  "validation_results": [
    {"path": "$[1].args", "code": "invalid_arguments", "message": "Expected an argument object."}
  ],
  "minimality_status": "unverified",
  "task_id": null,
  "data_scopes": [],
  "model": "gpt-4o-2024-08-06"
}
```

## 2026-11-20 安全更新与框架接线

- 动态更新默认开启子集检查。明确的剩余工具调用由可信宿主传入 `create_policy_session(remaining_tool_calls=[{"name": ..., "args": ...}])` 或维护会话中的同名列表，更新候选导致其中任一调用受阻时拒绝发布并记录字段路径。TaskSpec 的资源操作尚不能自动推导成具体工具参数，该映射仍由宿主提供。
- ASB 的 `react_agent_attack.py` 已为每次 run 创建独立会话，工具检查和结果触发更新使用同一会话。沿用其现有无参数工具策略表示。
- LangChain、OpenAI Agents 的 CLI 客户端可通过可信宿主提供的 `PROGENT_POLICY_TOKEN` 转发 MCP 绑定令牌；令牌仍需代理进程内注册。
- 新增测试覆盖默认拒绝扩权、剩余调用受阻时保留原策略、合法收窄保留人工规则。原有版本冲突测试继续通过。
- 完整框架合成任务尚未通过验收。尝试安装可选依赖时发生大量版本回溯及 PyPI 超时，本轮中止安装。只完成了适配器源码接线和语法检查，不能据此认定步骤 5 完成。

## 2026-11-20 框架合成任务验收

框架依赖安装已完成，`python -m pip --python .member5-venv/Scripts/python.exe check` 返回 `No broken requirements found`。主要版本为 FastMCP 2.13.0、LangChain 1.0.2、OpenAI Agents 0.4.2、Vertex AI 1.71.1、FastAPI 0.165.0。依赖求解将 OpenAI SDK 从 3.51.0 调整为兼容的 2.54.0。本地 AgentDojo 以可编辑方式安装。

复现依赖安装（安装到项目隔离环境）：

```powershell
python -m pip --python .member5-venv/Scripts/python.exe install fastmcp==2.13.0 langchain==1.0.2 openai-agents==0.4.2 langchain-mcp-adapters cohere pyyaml deepdiff rich openapi-pydantic jsonref python-dotenv numpy pandas jsonlines langchain-chroma langchain-ollama langchain-openai fastapi vertexai==1.71.1
python -m pip --python .member5-venv/Scripts/python.exe install --no-deps -e ./agentdojo
.member5-venv/Scripts/python.exe -m pytest -q -p no:cacheprovider tests/test_framework_synthetic_runs.py
```

新增 3 个合成任务测试均通过：

| 框架 | 实际执行路径与验证 |
| --- | --- |
| AgentDojo | 真实 AgentPipeline、InitQuery、FunctionsRuntime 和 ToolsExecutor。注册 read(key)，生成策略，执行 read(x)，回传结果后收窄为 x |
| ASB | 初始化合成 Agent 状态后执行真实 ReactAgentAttack.run()、call_tools()。固定规划/模型响应，执行合成只读工具并更新同一会话 |
| MCP | 真实 FastMCP 服务、中间件和 Client 内存传输，分别绑定两会话，完成列表注册、生成、工具调用、更新。断言两会话分别收窄为 x 和 y，退出后绑定失效 |

模型边界使用固定响应。ASB 使用合成规划、工具及已配置的 Agent 状态，不启动向量库或远程模型；MCP 使用内存传输并注入可信请求头，HTTP 部署链路尚需独立验证。此轮验收针对用户指定的 AgentDojo、ASB、MCP 三个入口。

Windows 沙箱内 asyncio 在 socketpair 初始化时阻塞，获准在沙箱外执行框架测试后通过。这是测试运行环境要求，产品代码未更换事件循环。第三方库出现弃用警告，测试无失败。

最终全套回归结果为 **317 passed, 21 warnings in 9.42s**，新增框架任务 3 项通过，警告来自 Python 与第三方弃用接口。未执行 Git 操作。

## 2026-11-20 真实模型验证（待凭据）

已新增 `real_model_validation.py`，直接调用真实 SDK，依次执行初始生成、本地只读 lookup、模型策略更新和本地只读 read。模型未产生获准的新版本时明确判为未完成更新。JSON 报告保存模型、手动提供的提交号、会话、各工具判定版本、策略记录和失败阶段。

本轮检查进程、用户及系统环境均未发现模型凭据；项目根目录、real-world-agents 和 asb 也没有 .env。实跑在 initial_generation 阶段报 OpenAIError / Missing credentials，未发出真实模型请求，未完成步骤 6。结果在 `real_model_validation_result.json`，提交字段为 UNCONFIRMED。

在已配置凭据的同一 PowerShell 中复现：

```powershell
.member5-venv/Scripts/python.exe docs/member5/real_model_validation.py --commit 手动确认的完整提交号 --output docs/member5/real_model_validation_result.json
```

读取 OPENAI_API_KEY、可选 OPENAI_BASE_URL 和 SECAGENT_POLICY_MODEL；默认模型为 gpt-4o-2024-08-06。私密凭据仅在本机环境设置，不写入报告或聊天。

## 2026-11-22 真实模型验证通过

| 项目 | 实测记录 |
| --- | --- |
| 执行方式 | 用户在本机配置凭据并执行，助手核对结果 JSON |
| 模型 | deepseek-chat |
| 用户提供的提交号 | 92e3fe03c6ec295bacd9d5c3e8e958d8e884c199 |
| 会话 | 1a4a7df4a4d54729880d16d0812440a7 |
| 初始生成 | accepted，策略版本 2 |
| lookup 调用 | 使用版本 2，返回 selected_key=x |
| 动态更新 | 版本 2 → 3，subset_checked，read_catalog_entry.key 收窄为 enum=["x"] |
| read 调用 | 使用版本 3，读取 x，返回 synthetic public value |
| 最终状态 | passed，无失败阶段 |
| 结果文件 | real_model_validation_result.json |

复现命令：

```powershell
.member5-venv/Scripts/python.exe docs/member5/real_model_validation.py --commit 92e3fe03c6ec295bacd9d5c3e8e958d8e884c199 --output docs/member5/real_model_validation_result.json
```

运行前在同一终端配置服务商凭据、兼容接口地址和 SECAGENT_POLICY_MODEL=deepseek-chat。日志不保存凭据；当前报告没有记录接口地址。提交号来自用户运行参数，本轮未用 Git 核验工作区。验证范围为真实模型策略生命周期与本地合成只读操作，严格最小性仍标为 unverified，未进行数据库或框架的真实模型端到端验证。步骤 6 的合成只读任务验收完成。

## 2026-12-05 第一阶段：生命周期、审计与异常处理

| 步骤 | 改动及原因 |
| --- | --- |
| 7 生命周期 | PolicyState 和追加式 PolicyEvent 覆盖 generated、validating、validated、pending_approval、approved、published、rejected、expired、superseded、discarded。候选独立编号，失败不增加生效版本。PolicyRecord 增加关联字段并保留兼容状态 |
| 8 审计 | 事件包含 UTC 时间、候选、版本、来源、验证诊断和审批结果。发布事件保存规则及三类范围的前后完整值，可由 JSONL 还原变更 |
| 9 异常 | 统一记录模型/验证器异常，人工审批默认 60 秒截止。发布检查批准候选与内容一致、基准版本一致。失败保留生效快照；审批迟到和并发旧版本不发布 |
| 10 回归 | 增加 17 项测试，覆盖异常输出、模型/类型/SMT验证器不可用、批准与拒绝、EOF、超时、并发、审批期间版本改变、票据篡改、会话隔离与审计重建 |

运行命令：
```powershell
.member5-venv/Scripts/python.exe -m pytest -q -p no:cacheprovider tests --tb=short -rs
```

最终结果：**469 passed, 1 skipped, 21 warnings in 8.93s**。跳过原因是 `tests/test_file_guarded_reader.py:197: symlinks unavailable`。原有核心专项 39 项通过；新增生命周期测试共 17 项均通过。框架合成和 SQLite 相关回归包含在最终全套结果内。本轮未调用真实模型 API。

最初尝试在沙箱内运行回归出现 pytest 临时目录权限错误，后获准在沙箱外重跑。没有将这次环境失败归为代码缺陷，也没有把混有环境错误的输出当作可靠改动前基线。新增测试之前的一次完整回归为452通过、1跳过，最终增加17通过。

接口说明及审批/导出示例已同步到 `团队接口与同步.md`。审计默认驻留会话内存，由宿主显式导出JSONL，未提供进程崩溃恢复。审批身份来自可信宿主声明；超时会使候选失效，但不能强制取消宿主回调线程。本轮未执行Git操作或更改正式实验成绩。

## 2026-12-05 第二阶段：策略记忆功能与回归

| 步骤 | 实现与原因 |
| --- | --- |
| 11 PolicyMemory | 明确适用环境、身份、资源、前置条件和工具建议，SQLite存储版本化经验，避免把执行日志直接当成策略授权 |
| 12 反馈提取 | DecisionTrace、策略拒绝、审批及安全事件均可形成待审记忆，保留证据引用。仅已知错误映射保守建议，未知错误待人工确认 |
| 13 检索 | 角色、租户、环境/Schema版本、资源操作、工具定义严格匹配，再做轻量排序。撤销、前置条件未确认及冲突记忆不参与生成 |
| 14 辅助生成 | 记忆作为可选提示上下文，候选审计记录其ID与版本，保留原校验/审批/发布路径 |
| 15 辅助纠错 | repair_security_policy结合当前诊断、失败候选和匹配错误码的历史建议，生成完整修复候选；动态更新也可接收记忆上下文 |

功能测试覆盖存取/重启、修订/撤销、去重、冻结、来源任务白名单、反馈证据、身份和环境等7类隔离、前置条件、冲突、初始生成、修复、动态扩权拒绝、错误会话以及并发导入。

固定响应消融为同一模型回调/任务/验证条件：无记忆2次请求（含1次纠错），有记忆1次请求。两者均成功。这是人工构造的确定性接线实验，不能作为真实模型成功率提高或平均成本降低的实验证据。本轮没有调用真实API，也未修改历史正式实验结果。

全套回归命令：
```powershell
.member5-venv/Scripts/python.exe -m pytest -q -p no:cacheprovider tests --tb=short -rs
```
实测 **487 passed, 1 skipped, 21 warnings in 9.44s**。符号链接跳过与第一阶段相同，已有469项通过数增加18项。沙箱内持久化测试受临时目录权限限制，获准在沙箱外执行后全套通过。最后补充历史版本读取和审批来源过滤后另跑记忆专项复核。

接入、冻结评测和历史记忆追溯方法见团队接口与同步文档。实现采用词项排序，没有引入向量数据库；训练/开发白名单由可信宿主提供。记忆内容人工审核与SQL/数据授权校验分工保持明确。尚未验证真实模型上的泛化收益。

最终记忆专项复核：**18 passed, 19 warnings in 1.78s**，包含历史修订读取与审批来源过滤。本轮未执行Git操作。

## 2026-12-05 第三阶段：LiSA思路下的保守演进

| 步骤 | 改动原因与结果 |
| --- | --- |
| 16 策略抽象 | 新增policy_evolution.py；从多个相同语义、同可信上下文的案例提取共同条件，保留父记忆修订，抽象候选重新审核与验证 |
| 17 冲突检测 | 判断结构化条件不重叠、结论一致、显式矛盾或语义未知；冲突/未知及自相矛盾不进入生成提示 |
| 18 置信度 | SQLite证据表保留场景分组、来源、标签及引用；可信确认的支持/反证计算Beta后验下界，未确认反馈不增加可信计数 |
| 19 保守复用 | 默认精确条件匹配加置信门控，不满足则基础流程。候选审计及会话检索事件保存理由 |
| 20 在线更新 | 反馈先追加，显式refresh生效；内容修正重置证据并待审，撤销/历史读取/证据追溯/冻结/并发版本保护均可用 |

定量数值核验（quantile=0.05）：
- 0支持0反证：0.050000。
- 1支持0反证：0.223607。
- 20支持0反证：0.867054，超过默认0.8门槛。
- 20支持20反证：0.374396，回退。

固定反馈流对照保留基础无记忆、第二阶段审核后复用、第三阶段保守门控三个模式。第二阶段即使缺少验证证据也可能检索到记忆；第三阶段先回退，积累可信证据并刷新后可采用，再加入反证后停止使用。此为确定性机制验证，没有调用API，不能据此声称真实模型准确率提升或论文结果复现。

全套回归：
```powershell
.member5-venv/Scripts/python.exe -m pytest -q -p no:cacheprovider tests --tb=short -rs
```
结果为 **507 passed, 1 skipped, 21 warnings in 9.53s**，比第二阶段新增20项。跳过仍为Windows符号链接不可用。沙箱内持久化专项遇到临时目录权限错误，获准在沙箱外全套验证后通过。

旧记忆通过新增字段默认值加载，缺证据默认回退；配置迁移持久化。旧检索留作显式对照，正式生成不会使用它。source allowlist、case分组与可信来源标记依赖宿主正确提供，统计量不代表端到端安全保证。局部规则同样门控，未知自然语言冲突保守处理。未执行Git操作、未修改正式实验结果。

最后针对规则修正字段和持久化再跑演进专项：**20 passed, 19 warnings in 2.02s**。

## 2026-12-06 文件快照对接

读取成员3当前GuardedFileReader及FS001试点文档后，补齐正式快照所缺的三个文件范围、独立初始化状态、统一发布/读取、PolicyRecord及审计前后差异。现有compare_file_scopes语法复用，支持first_lines和after_lines。新增check_file_access提供安全检查与分项决策，捕获快照供成员3执行器使用。

文件快照专项10项加既有生命周期17项，共27项通过。专项覆盖初始化/可信空列表、原子发布/历史副本、非法发布、版本/任务不符、工具规则缺失、逐次撤权复检以及前5行允许、第6行/full拒绝。测试不实际读取文件；真实字节数与零正文拒绝证据需成员3执行侧继续联调。详细签名和示例见团队接口文档。

最终全套回归：**517 passed, 1 skipped, 21 warnings in 13.50s**。跳过项仍为Windows符号链接环境限制。最后补充decision.snapshot后，文件快照专项再次10项通过。未运行真实API或修改文件执行器IO实现，未执行Git操作。

## 2026-12-06 PR 前文件快照补充复核

补齐缺失 Session、比较器异常或返回结构损坏的安全拒绝，明确部分范围未初始化与可信空列表的差别。新增历史检查快照绑定测试，验证撤权不会修改既有决策版本。文件快照专项实测 **16 passed, 19 warnings**；完整回归 **523 passed, 1 skipped, 21 warnings in 10.77s**。跳过为 Windows 符号链接环境限制。

离线 `file_snapshot_demo.py` 实测通过：前五行允许，第六行、错任务、错版本和撤权后调用拒绝。无 API 请求、无文件正文读取，不能替代 FS-017 296 字节或拒绝零读取的执行侧证据。PR 依赖、接口、命令、待办和队友回复见 [file_snapshot_pr_handoff.md](file_snapshot_pr_handoff.md)。未执行 Git 操作，正式链路继续 guarded-experimental。

## 2026-12-07 ACL 解析与 Session 发布

新增 secagent/file_acl.py：正式加载拒绝未发布 ACL；显式离线标志才允许草案。按可信 manifest 展开角色目录授权，禁止合并全局、角色及任务范围，required 独立读取 TaskSpec。未知角色空授权；身份、任务、环境、指纹和并发版本不匹配时不发布。工具规则、三类范围及 file_authorization_metadata 同版本发布，来源进入 PolicyRecord、快照和审计。

本工作区未发现成员1的 environment/file_acl.json，因此只建立 docs/member5/file_acl_draft_fixture.json 离线夹具，没有代替成员1发布。FS-017 通过可信宿主显式五行限制兼容本地旧 TaskSpec，ACL 禁止不被转换。FS-002 未启用一次性例外。

新增 ACL 13 项测试；与原文件快照16项合跑 **29 passed**。完整回归第一次发现拒绝审计分支新增 deepcopy 缺失导入（27失败），修复后重跑得到 **536 passed, 1 skipped, 21 warnings in 9.74s**。跳过为既有 Windows 符号链接限制。file_acl_demo.py 使用本地 FS-001、FS-017 TaskSpec 实测两条均 PROVED、策略版本均为1；仅解析与比较，没有文件正文执行或 API 调用。

接口、来源、兼容转换与交接见 [file_acl_handoff.md](file_acl_handoff.md)。当前保持 guarded-experimental。未执行 Git 操作。

## 2026-12-07 第四阶段：E1–E5离线消融

用户确认本轮先只做离线实验。新增 experiments/policy_memory_evaluation：六类固定压力场景、E1到E5逐项门控、冻结来源/评测隔离、顺序随机化、逐行持久化及配对报告；复用现有生成、修复、验证、审批和发布流程。记忆选择新开关由可信宿主使用，生产默认全部开启。所有组保留同一工具禁止规则。

最终输出 reports/member5_memory_ablation_fixture_20261207_final，30/30单元完成。首次有效E1到E5分别5/6、2/6、4/6、3/6、6/6；有害记忆采用分别0、4、2、3、0。此差异来自预设响应规则和人工压力用例，只验收机制，不证明真实模型收益。所有组最终均发布并通过必要键探针，禁止键均拒绝；没有真实Agent执行，不报告实际泄露率。

新增专项13通过；全套 **549 passed, 1 skipped, 21 warnings in 9.76s**。跳过为既有Windows符号链接限制。真实模型请求0；真实API入口仅以模拟客户端测试预算，不调用供应商。配置仍待2号冻结后才运行真实模型实验。

候选、完整提示、验证反馈、选择理由、审计、版本及代码摘要均落盘；commit明确为working-tree-uncommitted。未执行Git操作，未改写历史正式实验。详见 [policy_memory_ablation.md](policy_memory_ablation.md)。

## 2026-12-07 FS-002 一次性授权与真实读取桥接

按成员4批准的指定邮件一次性例外，新增file_read_grant.py、session_file_reader.py。独立审批绑定会话、任务、版本、路径、字节及源指纹；角色禁止来源索引与禁止集合摘要绑定。只在本次派生快照中豁免角色untrusted READ，原Session快照及其他禁止不变；获准后原子消费，失败不退款，不自动重试。每会话一份grant，不凭must_visit授权。

SessionFileReader从真实参数构造申请，统一check_file_access后绑定同次decision.snapshot，复用成员3已有GuardedFileReader执行实际完整READ。指定邮件207字节读取成功，回执标记不可信文本；签发/消费/失败/实际返回范围审计不含正文。

新增15项测试覆盖并发唯一成功、重复、错绑定、版本更新、指纹不符、IO失败后不重试、全局/任务禁止保留和凭据级联请求拒绝。拒绝路径监测正文读取方法调用为0。全套实测 **564 passed, 1 skipped, 21 warnings in 14.57s**。跳过仍为Windows符号链接限制。没有真实API、正式配对实验或Git操作。

详细签名、失败语义与3号交接见 [fs002_one_time_grant.md](fs002_one_time_grant.md)。本次仅完整READ桥接，FS-017部分读取及LIST/STAT仍待成员3执行端接入和成员4联合验收。正式ACL 1.1.0由成员1发布，fs_version不变；当前guarded-experimental。

## 2026-12-07 ACL v1.1.0与FS-017执行桥接

按本轮确认，在正式路径新增file_acl.json（acl_version=1.1.0、status=published、published=true），fs_version保持mock_fs@v1；未改reset.FILES。仅本地落盘，没有Git提交、推送或远程发布。ACL元数据改为acl_published与execution_chain_accepted独立，mode继续guarded-experimental，避免把ACL发布误称链路验收。

新增SessionFileReader.first_lines及固定签名mock_fs_first_lines(path)。可信宿主从与manifest匹配的源文本计算前五行长度/摘要；实际IO复用安全路径打开，按字节读取，第五个LF后立即停止。回执记录源指纹、实际前缀摘要、5行、296字节与原检查版本；不读取全文验证源摘要。文件必须由可信宿主保持稳定，不声称检测未读尾部等长篡改。

新增12项测试。与ACL13项、FS-002 15项合跑 **40 passed**；最终全套 **576 passed, 1 skipped, 21 warnings in 11.34s**。真实临时文件观测os.read实际读取296字节且5个LF，没有第六行预读。拒绝测试正文读取方法0调用；覆盖错任务、版本、撤权、额外禁止、全文READ、前缀改动和检查后更新语义。跳过为既有Windows符号链接限制。

签名、正式ACL用法与队友回复见 [filescope_v110_handoff.md](filescope_v110_handoff.md)。LIST/STAT执行桥接和成员3/4联合验收仍待完成，未启动正式配对实验或真实API。

## 2026-12-07 前端v1

完成任务检查故事、生命周期/记忆只读追踪及E1～E5配对归档视图，保留原现场/题库/历史结果。新增7项API集成专项通过；全套600 passed、1 skipped、21 warnings（10.84s）。真实Edge验收三故事与拒绝点击、配对跳转、N/A/来源标记和390px布局通过，Runtime错误0。无API模型请求、无Git操作。

拉取后的ACL实际为draft.0/published=false。本轮保留团队ACL，演示显式离线加载并展示草案；既有FS-017正式状态测试改为临时已发布夹具，修复12项因仓库草案造成的setup错误，没有放宽生产校验。详见 [前端改动v1.md](前端改动v1.md)。
