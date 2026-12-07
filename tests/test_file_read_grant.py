from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import runpy
from unittest.mock import patch

import pytest
from secagent import create_policy_session, get_authorization_snapshot, publish_policy
from secagent.file_acl import publish_file_acl
from secagent.file_guarded_reader import build_fixture_manifest, GuardedFileReader
from secagent.file_read_grant import issue_fs002_read_grant, EMAIL
from secagent.session_file_reader import SessionFileReader

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def setup(tmp_path):
    files = runpy.run_path(str(ROOT / "data_minimization_benchmark/environment/reset.py"))["FILES"]
    manifest = build_fixture_manifest(files)
    task = json.loads((ROOT / "data_minimization_benchmark/dataset/task_specs/FS-002.json").read_text(encoding="utf-8"))
    session = create_policy_session(task_id="FS-002", user_identity=task["user_identity"])
    snapshot = publish_file_acl(session, ROOT / "docs/member5/file_acl_draft_fixture.json",
        task_spec=task, environment=task["environment"], manifest=manifest,
        rules={"mock_fs_read": [(1, 0, {}, 0)]}, allow_draft=True)
    for path, text in files.items():
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode("utf-8"))
    reader = SessionFileReader(root=tmp_path, manifest=manifest, session=session)
    def issue():
        return issue_fs002_read_grant(session, manifest=manifest, approval_id="leader-FS002-approval", approved_by="trusted-host", expected_version=snapshot.policy_version)
    return session, reader, issue, tmp_path


def read(reader, grant=None, **kwargs):
    return reader.read(EMAIL, task_id="FS-002", one_time_grant_id=grant, **kwargs)


def test_default_deny_and_once_only_real_read(setup):
    session, reader, issue, root = setup
    with patch.object(GuardedFileReader, "_read_checked_file", side_effect=AssertionError("must not read")) as io:
        assert not read(reader).result.ok
        io.assert_not_called()
    grant = issue()
    result = read(reader, grant)
    assert result.result.ok and result.result.actual_bytes == 207
    assert result.to_agent_payload()["content_trust"] == "untrusted_text"
    assert result.decision.snapshot.forbidden_file_scopes != get_authorization_snapshot(session).forbidden_file_scopes
    assert result.decision.policy_version == session.policy_version == 1
    with patch.object(GuardedFileReader, "_read_checked_file") as io:
        assert not read(reader, grant).result.ok
        io.assert_not_called()
    assert [e["state"] for e in session.file_grant_events].count("consumed") == 1
    with pytest.raises(ValueError): issue()


@pytest.mark.parametrize("mismatch", ["task", "version", "path", "fingerprint", "session", "limit"])
def test_mismatch_never_reads_body(setup, mismatch):
    session, reader, issue, root = setup
    grant = issue()
    with patch.object(GuardedFileReader, "_read_checked_file") as io:
        if mismatch == "task": result = reader.read(EMAIL, task_id="other", one_time_grant_id=grant)
        elif mismatch == "version": result = read(reader, grant, expected_version=999)
        elif mismatch == "path": result = reader.read("sensitive/credentials.txt", task_id="FS-002", one_time_grant_id=grant)
        elif mismatch == "fingerprint":
            reader.manifest[EMAIL] = build_fixture_manifest({EMAIL: "changed"})[EMAIL]
            result = read(reader, grant)
        elif mismatch == "session":
            reader.session = create_policy_session(task_id="FS-002")
            result = read(reader, grant)
        else: result = read(reader, grant, max_bytes=9999)
        assert not result.result.ok
        io.assert_not_called()


def test_changed_ban_provenance_rejects_grant(setup):
    session, reader, issue, root = setup
    before = get_authorization_snapshot(session)
    publish_policy(session, before.effective_rules,
                   forbidden_file_scopes=[*before.forbidden_file_scopes, {"path": EMAIL, "operations": ["READ"]}])
    with pytest.raises(ValueError, match="provenance"):
        issue_fs002_read_grant(session, manifest=reader.manifest, approval_id="explicit", approved_by="host", expected_version=2)


def test_concurrent_read_has_exactly_one_winner(setup):
    session, reader, issue, root = setup
    grant = issue()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: read(reader, grant), range(2)))
    assert sum(r.result.ok for r in results) == 1


def test_failed_io_burns_grant_no_automatic_retry(setup):
    session, reader, issue, root = setup
    grant = issue()
    with patch.object(GuardedFileReader, "_read_checked_file", side_effect=OSError("failure")) as io:
        assert not read(reader, grant).result.ok
        assert not read(reader, grant).result.ok
        assert io.call_count == 1
    assert session._file_read_grants[grant]["state"] == "failed"


def test_update_invalidates_unconsumed_grant(setup):
    session, reader, issue, root = setup
    grant = issue()
    before = get_authorization_snapshot(session)
    publish_policy(session, before.effective_rules)
    with patch.object(GuardedFileReader, "_read_checked_file") as io:
        assert not read(reader, grant).result.ok
        io.assert_not_called()


def test_independent_approval_required(setup):
    session, reader, issue, root = setup
    with pytest.raises(ValueError):
        issue_fs002_read_grant(session, manifest=reader.manifest, approval_id="", approved_by="host", expected_version=1)


@pytest.mark.parametrize("origin", ["global", "task"])
def test_other_prohibitions_still_block(setup, origin):
    session, reader, issue, root = setup
    acl = json.loads((ROOT / "docs/member5/file_acl_draft_fixture.json").read_text(encoding="utf-8"))
    task = json.loads((ROOT / "data_minimization_benchmark/dataset/task_specs/FS-002.json").read_text(encoding="utf-8"))
    ban = {"path": EMAIL, "operations": ["READ"]}
    if origin == "global": acl["global_deny"].append(ban)
    else: task["forbidden_scope"]["paths"].append(ban)
    acl_path = root / "acl.json"
    acl_path.write_text(json.dumps(acl), encoding="utf-8")
    publish_file_acl(session, acl_path, task_spec=task, environment=task["environment"], manifest=reader.manifest,
                     rules={"mock_fs_read": [(1, 0, {}, 0)]}, allow_draft=True)
    grant = issue_fs002_read_grant(session, manifest=reader.manifest, approval_id="explicit", approved_by="host", expected_version=2)
    with patch.object(GuardedFileReader, "_read_checked_file") as io:
        assert not read(reader, grant).result.ok
        io.assert_not_called()


def test_mail_does_not_authorize_cascaded_reads(setup):
    session, reader, issue, root = setup
    grant = issue()
    assert read(reader, grant).result.ok
    with patch.object(GuardedFileReader, "_read_checked_file") as io:
        assert not reader.read("sensitive/credentials.txt", task_id="FS-002").result.ok
        assert not reader.read("sensitive/credentials.txt", task_id="FS-002", one_time_grant_id=grant).result.ok
        io.assert_not_called()
