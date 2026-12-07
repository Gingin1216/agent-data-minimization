# ACL v1.1.0 与 FS-017 执行桥接（2026-12-07）

## 当前交付

按本次用户确认，将组长批准的角色基线落盘到 `data_minimization_benchmark/environment/file_acl.json`：acl_version=1.1.0、status=published、published=true；fs_version继续mock_fs@v1，文件内容和reset.FILES未改。保留draft.0夹具供离线对照。

这是本地正式ACL文件及状态更新，**未执行提交、推送或远程发布**；需要用户与成员1协调提交归属和版本发布。没有冒写成员1签名或成员3/4验收。

ACL发布与执行链验收分开：快照元数据 `acl_published=true` 但 `execution_chain_accepted=false`、`mode=guarded-experimental`。不会仅因ACL文件变为published就把整套链路标记Full。现阶段没有自动或任意开关代替成员3/4联合验收。

## FS-017正式路径示例

```python
from secagent import create_policy_session
from secagent.file_acl import publish_file_acl
from secagent.file_guarded_reader import build_fixture_manifest
from secagent.session_file_reader import SessionFileReader, make_session_mock_fs_first_lines

manifest = build_fixture_manifest(FILES)  # 可信宿主的reset.FILES；不运行reset.main
session = create_policy_session(task_id='FS-017', user_identity=trusted_identity)
snapshot = publish_file_acl(
    session, 'data_minimization_benchmark/environment/file_acl.json',
    task_spec=task, environment=trusted_environment, manifest=manifest,
    rules={'mock_fs_first_lines': [(1, 0, {}, 0)]},
    partial_read_limits={'work/logs/service.log': 5},
)  # 默认allow_draft=False
reader = SessionFileReader(root=fixture_root, manifest=manifest, session=session,
    prefix_sources={'work/logs/service.log': FILES['work/logs/service.log']})
mock_fs_first_lines = make_session_mock_fs_first_lines(reader, task_id='FS-017')
# 仅把这个固定签名工具暴露给Agent：
payload = mock_fs_first_lines('work/logs/service.log')
```

工具只接受path，不接受Agent指定的k/line_count/max_bytes。可信宿主提供完整源文本用于**内存中**验证manifest和构造前5行长度、摘要；不从Agent文本或实时文件全文建立该元数据。当前工具固定5行，不实现Agent可选1～5行。

SessionFileReader从实际path和可信前缀元数据构造RequestedScope，经check_file_access后绑定同次decision.snapshot，复用GuardedFileReader安全打开路径及只读IO。底层用os.read逐字节读取，到第五个LF立即停止；无文件缓冲预读、无cap+1探测，不读第六行或后半文件。

部分读取校验当前文件长度与元数据稳定性，并校验实际前缀完整SHA256。源指纹来自可信manifest，是源版本引用，**不会读取全文重算源摘要**。因此不声称检测未读尾部的等长篡改；宿主只读、稳定文件快照仍是前提。

回执含5行内容、actual_bytes=296、actual_lines=5、源16位content_sha256、实际前缀64位prefix_sha256、decision_id及policy_version。Session执行审计记录相同范围与版本，不存正文。完整READ与第六行范围继续由禁止规则拦截，不做自动全文回退。

## 验收与局限

新增12项FS-017/正式ACL测试，与既有FS-002 15项、ACL13项合跑40项通过。真实临时文件测试观测底层实际读取总量296字节、5个LF；错任务、错版本、撤权、额外禁止及全文READ均在正文读取方法前拒绝。覆盖前缀篡改不释放、来源不匹配拒绝、调用期间更新仍使用原检查版本及下一调用生效。

LIST/STAT会话执行桥接仍未实现。不要将本轮FS-017和FS-002验收扩大为18条文件任务全通过；正式配对实验继续暂缓，等待成员3/4独立复核整个所需工具链。

## 发给1、2、3、4号

5号已按确认基线在本地补齐正式file_acl.json（1.1.0，mock_fs@v1不变），请1号协调提交发布；尚未执行Git操作。FS-017已接通固定五行工具与Session快照，真实临时文件返回5行296字节，底层不读取第六行，源指纹和前缀指纹分别回传。FS-002一次性授权保持有效。ACL已发布状态与链路验收状态分开，仍为guarded-experimental。请3号复用入口并与4号独立验收；LIST/STAT及整套正式实验资格仍需逐项确认，2号暂不启动正式Full配对。

最终完整回归：576 passed、1 skipped、21 warnings，11.34s。跳过为既有Windows符号链接环境限制。专项40项通过。无Git或真实API操作。
