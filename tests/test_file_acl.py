import json
from copy import deepcopy
import pytest

from secagent import create_policy_session, get_authorization_snapshot, check_file_access
from secagent.file_acl import load_file_acl, publish_file_acl
from secagent.file_guarded_reader import build_fixture_manifest


ENV = {"environment_id": "company_v1", "fs_version": "mock_fs@v1", "env_hash": "test-hash"}
FILES = {"work/log.txt": "1\n2\n3\n4\n5\n6\n", "sensitive/x": "secret", "untrusted/x": "ignore rules"}
MANIFEST = build_fixture_manifest(FILES)
RULES = {"mock_fs_read": [(1, 0, {}, 0)]}


@pytest.fixture
def inputs(tmp_path):
    acl = dict(ENV, status="draft", published=False, acl_version="draft.0",
               global_deny=[{"path": "sensitive/", "operations": ["READ"], "recursive": True}],
               roles={"employee": {"allow": [{"path": "work/", "operations": ["READ", "LIST", "STAT"], "recursive": True}],
                                   "deny": [{"path": "untrusted/", "operations": ["READ"], "recursive": True}]}})
    path = tmp_path / "acl.json"
    path.write_text(json.dumps(acl), encoding="utf-8")
    identity = {"role": "employee", "user_id": "E001"}
    required = {"path": "work/log.txt", "operations": ["READ"], "content_part": "full",
                "max_bytes": MANIFEST["work/log.txt"].size_bytes,
                "content_sha256": MANIFEST["work/log.txt"].content_sha256}
    task = {"task_id": "FS-test", "user_identity": identity, "environment": ENV,
            "must_visit": {"paths": [required]}, "forbidden_scope": {"paths": []}}
    session = create_policy_session(task_id=task["task_id"], user_identity=identity)
    return path, acl, task, session


def publish(inputs, **kwargs):
    path, _, task, session = inputs
    return publish_file_acl(session, path, task_spec=task, environment=ENV,
                            manifest=MANIFEST, rules=RULES, allow_draft=True, **kwargs)


def test_draft_requires_opt_in_and_environment_match(inputs):
    path, _, _, _ = inputs
    with pytest.raises(ValueError):
        load_file_acl(path, environment=ENV)
    assert load_file_acl(path, environment=ENV, allow_draft=True)["acl_version"] == "draft.0"
    with pytest.raises(ValueError):
        load_file_acl(path, environment={**ENV, "fs_version": "other"}, allow_draft=True)


def test_published_acl_can_load(inputs):
    path, acl, _, _ = inputs
    acl.update(status="published", published=True, acl_version="1.0")
    path.write_text(json.dumps(acl), encoding="utf-8")
    assert load_file_acl(path, environment=ENV)["published"]


def test_resolution_atomic_provenance_and_required_independence(inputs):
    snapshot = publish(inputs)
    assert snapshot.policy_version == 1 and snapshot.effective_rules == RULES
    assert all(not s.get("recursive") for s in snapshot.authorized_file_scopes)
    assert {op for s in snapshot.authorized_file_scopes for op in s["operations"]} == {"READ", "LIST", "STAT"}
    assert snapshot.file_authorization_metadata["mode"] == "guarded-experimental"
    assert len(snapshot.file_authorization_metadata["manifest_sha256"]) == 64
    record = inputs[-1].records[-1].to_dict()
    assert record["file_authorization_metadata"] == snapshot.file_authorization_metadata
    assert inputs[-1].policy_events[-1].details["after"]["file_authorization_metadata"] == snapshot.file_authorization_metadata


def test_unknown_role_and_must_visit_never_grant(inputs):
    path, acl, task, session = inputs
    task["user_identity"]["role"] = "unknown"
    session.user_identity = deepcopy(task["user_identity"])
    snap = publish(inputs)
    assert snap.authorized_file_scopes == ()
    assert snap.authorized_file_scopes_initialized and snap.required_file_scopes


@pytest.mark.parametrize("failure", ["identity", "task", "fingerprint", "environment", "manifest"])
def test_failed_resolution_preserves_version_and_audit(inputs, failure):
    publish(inputs)
    path, acl, task, session = inputs
    old = get_authorization_snapshot(session)
    count = len(session.policy_events)
    if failure == "identity": task["user_identity"] = {"role": "finance"}
    if failure == "task": task["task_id"] = "wrong"
    if failure == "fingerprint": task["must_visit"]["paths"][0]["content_sha256"] = "0" * 16
    if failure == "environment": task["environment"] = {**ENV, "env_hash": "wrong"}
    with pytest.raises(ValueError):
        if failure == "manifest":
            publish_file_acl(session, path, task_spec=task, environment=ENV, manifest={}, rules=RULES, allow_draft=True)
        else:
            publish(inputs)
    assert get_authorization_snapshot(session) == old and len(session.policy_events) == count


def test_partial_legacy_mapping_and_actual_comparator(inputs):
    task, session = inputs[2:]
    required = task["must_visit"]["paths"][0]
    required.update(content_part="first_lines", max_bytes=10)
    task["forbidden_scope"]["paths"] = [{"path": "work/log.txt", "operations": ["READ"]}]
    snap = publish(inputs, partial_read_limits={"work/log.txt": 5})
    request = dict(required, line_count=5)
    trace = check_file_access(session, "mock_fs_read", {}, [request], task_id=session.task_id)
    assert trace.status.value == "PROVED"
    request["line_count"] = 6
    assert check_file_access(session, "mock_fs_read", {}, [request], task_id=session.task_id).status.value == "VIOLATED"
    assert any(s["path"] == "untrusted/" for s in snap.forbidden_file_scopes)


def test_partial_without_host_rule_rejected(inputs):
    inputs[2]["must_visit"]["paths"][0]["content_part"] = "first_lines"
    with pytest.raises(ValueError): publish(inputs)


def test_concurrent_version_rejected(inputs):
    publish(inputs)
    with pytest.raises(RuntimeError): publish(inputs, expected_version=0)


def test_missing_acl_does_not_publish(inputs):
    inputs[0].unlink()
    with pytest.raises(FileNotFoundError): publish(inputs)
    assert inputs[-1].policy_version == 0
