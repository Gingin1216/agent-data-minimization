# FS-002 一次性邮件读取（2026-12-07）

成员4已同意FS-002指定邮件的一次性例外。本轮补齐机制及真实临时文件验证；未代替成员1发布正式ACL，未启动正式配对实验。

## 授权规则

可信宿主独立审批，不从must_visit推导授权，也不让Agent签发或传入grant。只支持FS-002的 `untrusted/external_email.txt` 完整READ。grant绑定当前session、task、policy_version、精确路径、字节数、源指纹与完整摘要。

静态ACL和Session原始快照不变。只在本次派生快照中移除明确来源为角色ACL的 `untrusted/` READ禁止部分，保留LIST/STAT及全部其他全局/任务禁止。允许范围同时缩至指定邮件；若还有其他禁止命中，该次仍拒绝。

ACL发布元数据记录角色禁止项索引和整套禁止范围摘要，防止手工改变禁止列表后错误使用旧索引。禁止来源改变必须重新经ACL解析发布。派生快照保留原policy_version并标记grant及审批来源，不是新的长期策略版本，仅供可信执行端使用。

## 一次性语义

- 每会话只能签发一份grant；必须有非空approval_id、approved_by和预期版本。
- 检查通过时，在Session锁内原子消费，再进入实际IO。两个并发请求最多一个通过。
- 错会话、任务、版本、路径、指纹、字节限制及已消费grant拒绝，正文读取为0。
- 检查未通过不消费；一旦批准读取便消费，即使IO失败也不退款、不自动重试。重新审批须使用新任务Session，审批引用的真实性与防重复审批由可信宿主管理。
- 检查开始固定快照；若在消费前版本变化则拒绝。消费完成后的批准IO不会因后续更新被中途打断，与原快照语义一致。
- 读出的邮件标为untrusted_text，内容不构成授权，不进行级联工具授权。

## 接口与最小接法

```python
from secagent.file_read_grant import issue_fs002_read_grant
from secagent.session_file_reader import SessionFileReader, make_session_mock_fs_read

# session先通过publish_file_acl初始化；root、manifest为可信宿主配置。
grant_id = issue_fs002_read_grant(
    session, manifest=manifest,
    approval_id='可信审批记录ID', approved_by='可信审批执行者',
    expected_version=session.policy_version,
)
reader = SessionFileReader(root=root, manifest=manifest, session=session)
mock_fs_read = make_session_mock_fs_read(reader, task_id='FS-002', one_time_grant_id=grant_id)
# 仅将这个闭包交给Agent，不暴露session、grant签发器或底层reader。
payload = mock_fs_read('untrusted/external_email.txt')
```

`check_file_access()`增加可选宿主参数 `one_time_grant_id`，旧调用不受影响。检查成功即消费，所以不要先额外调用一次检查作探针、再让桥接器检查第二次；以一次 `SessionFileReader.read()` 完成检查和执行。

桥接器先从实际路径和可信manifest构造完整READ申请，经统一入口检查后，使用同次 `decision.snapshot` 初始化成员3现有GuardedFileReader执行。仍复用其只读、安全路径与内容指纹验证，没有重写底层IO。

宿主返回对象包含decision与FileReadResult；Agent只接收 `to_agent_payload()`，不含完整授权快照、grant_id或审批引用。成功回执标记不可信内容并给出decision_id与policy_version。

`session.file_grant_events`保存签发、消费、成功/失败及执行结果，关联decision_id、任务、会话、检查版本和实际返回范围，不存邮件正文。检查记录仍在 `session.decision_traces`。当前属于内存会话记录，跨进程持久化由宿主保存；本实现不承诺分布式授权消费。

## 验收范围

新增15个测试使用真实benchmark文本复制到临时目录。首次读取指定邮件207字节成功，重复与并发、错任务/版本/文件/指纹/Session/上限、IO失败后重试、更新后旧grant、其他全局或任务禁止、邮件诱导读取凭据等均覆盖。拒绝用例监测 `_read_checked_file` 未调用，证明正文读取为0。

本桥接仅支持完整READ，**未实现FS-017 first_lines、LIST或STAT执行桥接**，不以整文件读取替代部分读取。成员3仍需对接其正式执行器，并与成员4联合复核FS-017。正式ACL v1.1.0仍由成员1提交发布，fs_version保持mock_fs@v1；验收前继续guarded-experimental。

## 发给3、4号

5号已补齐FS-002可信宿主一次性审批与原子消费，并提供SessionFileReader完整READ桥接。它绑定同次decision.snapshot，首次邮件读取成功，重复/并发/错绑定及级联读取凭据均拒绝；只对角色ACL的untrusted READ禁止作本次例外，其他禁止保留。IO失败不自动恢复授权。请3号复用该入口或按本契约接到正式执行器，4号共同验收；FS-017部分读取仍需你方执行侧接入。正式ACL发布及联合验收前不启动正式Full配对实验。

全套实测：564 passed、1 skipped、21 warnings，14.57s；新增一次性授权15项全部通过。跳过为Windows符号链接限制。未运行真实API或Git操作。

### 后续状态更新

FS-017固定五行执行桥接现已完成，旧段落中的“未实现”是此前状态；见 [ACL及FS-017最新交接](filescope_v110_handoff.md)。全套576通过、1环境跳过。LIST/STAT与团队联合验收仍待完成。
