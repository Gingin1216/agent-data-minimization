# ACL 加载与 Session 发布（2026-12-07）

ACL 是 Access Control List（访问控制列表），规定角色允许和禁止的文件访问，不能由任务需要反向推导授权。

## 当前事实

本工作区尚无成员1提到的 `data_minimization_benchmark/environment/file_acl.json`。本轮没有替成员1发布该文件，而是在本目录建立 `file_acl_draft_fixture.json`：按其回复提取的离线角色基线，明确 draft.0/published=false。正式版本仍待成员4决定、成员1落盘同步。

## 接口

代码：`secagent/file_acl.py`，从该模块直接导入。

```python
load_file_acl(path, *, environment, allow_draft=False)
publish_file_acl(session, acl_path, *, task_spec, environment, manifest, rules,
                 allow_draft=False, partial_read_limits=None, expected_version=None)
```

`environment` 是可信宿主提供的 environment_id、env_hash、fs_version，不应直接相信 Agent 声明。manifest 由 `build_fixture_manifest(reset.FILES)` 等可信方式构造。本轮检查版本一致性并记录清单摘要，不独立证明 env_hash 与磁盘环境一致；环境真实性仍由宿主/执行器保证。

默认只接受 status=published、published=true 且非 draft 版本；正式状态字段尚须成员1、4确认。离线须显式 allow_draft=True。角色不存在时发布已初始化的空授权；解析、身份、任务或版本检查失败保留旧快照。

authorized 由目录级 ACL 展开：文件 READ/STAT、目录 LIST/STAT，READ 带真实字节上限和16位指纹。forbidden 合并 ACL 全局禁止、角色禁止、任务禁止；required 只读取 TaskSpec.must_visit.paths。工具规则由可信宿主显式传入，和范围一起原子发布。所有允许条目都是非递归的，递归禁止保留给现有比较器。

来源写入 `AuthorizationSnapshot.file_authorization_metadata`、PolicyRecord 和审计前后差异，含 ACL 版本/摘要、文件系统和环境版本、manifest 摘要、角色及运行模式。拒绝的模型候选同样保留现有授权来源。

## 最小调用

```python
from secagent import create_policy_session, check_file_access
from secagent.file_acl import publish_file_acl
from secagent.file_guarded_reader import build_fixture_manifest

# task、trusted_identity、trusted_environment、FILES、ACL路径由可信宿主提供。
session = create_policy_session(task_id=task['task_id'], user_identity=trusted_identity)
snapshot = publish_file_acl(
    session, acl_path, task_spec=task, environment=trusted_environment,
    manifest=build_fixture_manifest(FILES),
    rules={'mock_fs_read': [(1, 0, {}, 0)]},
    allow_draft=True,  # 仅离线草案示例；正式调用不得启用
)
# 执行端从实际工具参数构造 requested_scopes，不能直接拿 required 冒充实际申请。
decision = check_file_access(session, 'mock_fs_read', args, requested_scopes,
                             task_id=task['task_id'], expected_version=snapshot.policy_version)
# 仅 PROVED 可执行，并绑定 decision.snapshot；这部分由成员3实现。
```

## 特殊边界

FS-002 不提供一次性例外，untrusted 默认禁止。must_visit 不解除 ACL deny。例外审批、deny 优先级及一次性消费规则待共同确认。

FS-017 用可信宿主参数 `partial_read_limits={'work/logs/service.log': 5}` 固定行数，禁止 Agent 设置；上限不得超过5。它将对应允许 READ 收窄为 first_lines，并加入 after_lines 禁止。对于本地旧 TaskSpec 缺失 line_count 的 required，补齐宿主行数；同路径旧任务级未限定 READ 禁止兼容映射成 after_lines。此转换仅在宿主显式指定该路径时启用，ACL 全局/角色禁止永不转换。若该任务禁止项本意是整文件绝对禁止，不得启用此兼容规则。

本地 FS-017 所需范围上限是296字节，示例校验其源指纹及行边界通过；没有执行文件读取。成员3仍需验证第五行停止、实际返回296字节、源与前缀指纹及拒绝正文读取为0。READ授权字节上限来自完整manifest大小；部分读取通过行数与after_lines限制，TaskSpec自己的required保留296字节上限。

## 复现与交接

```powershell
.member5-venv/Scripts/python.exe docs/member5/file_acl_demo.py
.member5-venv/Scripts/python.exe -m pytest -q -p no:cacheprovider tests/test_file_acl.py tests/test_file_policy_snapshot.py --tb=short
```

示例对真实本地 FS-001、FS-017 TaskSpec 使用草案夹具和 reset.FILES 清单，均发布版本1并取得PROVED；不执行 reset、不调用模型、不读文件正文。导入时显示的模型名只是配置输出。

给成员3：5号已提供ACL加载、可信manifest展开及原子发布接口，见上述签名和示例。请在可信宿主调用后，继续从真实参数生成RequestedScope，并绑定同次decision.snapshot执行；不要重复实现权限组合。工作区缺少成员1的正式ACL，当前只用明确标记的草案夹具，继续guarded-experimental。可拉取的分支、提交号或PR地址仍需提交者手动提供。

实测验收：ACL新增13项，与文件快照16项合计29项通过；全套536 passed、1 skipped、21 warnings（9.74s）。跳过为既有Windows符号链接限制。未执行Git操作。

### 后续更新（同日）

上文FS-002“未提供例外”为此前状态；现已在成员4独立批准基础上新增一次性完整READ桥接，见 [FS-002交接](fs002_one_time_grant.md)。不从must_visit推导授权，静态ACL不变。FS-017、LIST/STAT实际执行桥接仍未完成。
