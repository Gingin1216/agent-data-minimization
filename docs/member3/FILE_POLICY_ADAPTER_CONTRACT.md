# Member 3: FileScope execution adapter — PR #41 integration

Baseline: `4daf48cd51cd0c8a09c04a4316de1758aaf753a9`. Status: guarded-experimental; local integration tests pending. This replaces the earlier provisional adapter (which independently fetched snapshots and checked ranges).

## Host API

```python
from secagent.file_policy_adapter import PolicyBoundFileExecutor

executor = PolicyBoundFileExecutor(
    session=session,                  # trusted, published PolicySession
    task_id=trusted_task_id,           # trusted task context, not Agent input
    root=trusted_fixture_root,
    files=trusted_offline_fixture_files, # e.g. reset.FILES; not live file reads
    first_lines_count=trusted_prefix_count, # None unless prefix is supported
    trace_sink=host_audit_sink,        # optional; required by host if durable audit is needed
)
mock_fs_read = executor.make_tool('mock_fs_read')
mock_fs_first_lines = executor.make_tool('mock_fs_first_lines')
mock_fs_list = executor.make_tool('mock_fs_list')
mock_fs_stat = executor.make_tool('mock_fs_stat')
```

Register only tools allowed for the task. A tool closure binds the operation and does not accept a policy, snapshot, version, task ID, or line count from the Agent. Alternatively, the trusted dispatcher calls `executor.execute(tool_name, args, expected_version=...)`, where `expected_version` is optional and trusted. No experiment runner is changed by this patch; the experiment host must register these closures to use the new adapter rather than the existing experimental guard.

## Authority and execution

1. Construct one requested scope from actual tool arguments and trusted offline fixture metadata. The adapter does not access the live target at this stage.
2. Call member 5's `check_file_access(session, tool_name, args, [scope], task_id=..., expected_version=...)`. The member-5 gate checks the tool rule, initialization, task/version, and member-4 comparator; only PROVED may proceed.
3. Bind the same decision snapshot to `GuardedFileReader`. Never fetch a second live snapshot. Its existing full-read checks use the bound snapshot as defense in depth. New policy becomes effective on the next call.
4. Full READ reuses `GuardedFileReader.read()`. LIST checks directory names against the offline fixture namespace; STAT reports existence and mtime only. Prefix READ physically stops at the requested LF line boundary and at the expected prefix length; verifies prefix bytes against trusted fixture data. No full-file hash is computed from the live suffix.
5. Record a separate `FileExecutionReceipt` linked to the member-5 `decision_id` and policy version. Gate denials record zero body bytes; successful LIST/STAT also have zero body bytes, but their metadata is a disclosure. On failed full READ the old reader cannot report the actual body byte count, so the receipt uses `None`, not an invented zero. For failed prefix reads, the observed byte count is retained. The optional trace sink is host-owned; if configured and it fails, the result is withheld. Without a sink, receipts are in-memory only, not a durable audit guarantee.

The trusted host must already publish initialized file ranges and tool rules through member 5. Do not derive authorization from `must_visit`; required scopes and role authorization are separate. An explicitly empty authorization or missing scope initialization is not a grant. No automatic ACL loader is provided here.

## FS-017 and assumptions

For the benchmark task the host binds `partial_read.count=5`, the existing required scope must include `line_count=5`, and the trusted forbidden collection must contain `after_lines` with `line_count=5` for the same path. The test fixture explicitly normalizes that task-local rule in memory without removing other prohibitions or changing the TaskSpec. This is not a generic transformation of full-file bans. Member 1/5 own authoritative scope publication and ACL provenance.

The current fixture expects 296 bytes, five lines, and independent source and returned-content fingerprints. A live suffix change of identical length is not verified by a prefix read; the source version is from the trusted offline manifest. The root is host-owned and stable, not writable by the Agent or concurrent untrusted actors. POSIX uses directory descriptors and no-follow traversal where available; Windows uses the existing stable-root and lstat/reparse checks. This is not a general OS sandbox against concurrent malicious filesystem mutation. Only benchmark UTF-8/LF files, exact logical paths, and non-recursive LIST are supported. No content-level department filtering (FS-013), WRITE, DELETE, APPEND, MOVE or EXEC.

Local integration tests: 17 passed, 2 warnings in 1.14s.
Baseline: 4daf48cd51cd0c8a09c04a4316de1758aaf753a9.
Environment: Windows.
Status: guarded-experimental.

## Test commands

```powershell
python -m pytest tests/test_file_policy_adapter.py -q
```

17 cases use real member-5 session publication and gate plus temporary copies of actual benchmark fixtures. They cover FS-017 body bytes, pre-I/O denials, full READ, metadata tools, revocation after a decision, changed prefix, and audit failure. No model API calls or `experiments/filescope_agent/run.py` import. The generated replacement files were syntax-checked only in the authoring container; execute the tests in the actual repository before making a commit or claiming integration acceptance. Full role ACL, real Agent registration, and paired experiment acceptance remain outstanding.
