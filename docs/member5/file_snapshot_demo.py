"""Offline file-snapshot handoff demo. No API calls or filesystem content reads."""
from copy import deepcopy
from hashlib import sha256
import json

from secagent import create_policy_session, publish_policy, check_file_access


def run_demo():
    source = b"one\ntwo\nthree\nfour\nfive\nsix\n"
    prefix = b"one\ntwo\nthree\nfour\nfive\n"
    allowed = {
        "path": "work/logs/example.log", "operations": ["READ"],
        "content_part": "first_lines", "line_count": 5,
        "max_bytes": len(prefix), "content_sha256": sha256(source).hexdigest()[:16],
    }
    forbidden = {
        "path": allowed["path"], "operations": ["READ"],
        "content_part": "after_lines", "line_count": 5,
    }
    session = create_policy_session(task_id="snapshot-handoff", user_identity={"role": "synthetic"})
    rules = {"mock_fs_read": [(1, 0, {}, 0)]}
    publish_policy(session, rules, authorized_file_scopes=[allowed],
                   forbidden_file_scopes=[forbidden], required_file_scopes=[allowed])
    cases = {}
    for name, scope, task, version in (
        ("first_five", allowed, session.task_id, session.policy_version),
        ("sixth_line", {**allowed, "line_count": 6}, session.task_id, session.policy_version),
        ("wrong_task", allowed, "other-task", session.policy_version),
        ("wrong_version", allowed, session.task_id, session.policy_version + 1),
    ):
        decision = check_file_access(
            session, "mock_fs_read", {"path": allowed["path"]}, [deepcopy(scope)],
            task_id=task, expected_version=version,
        )
        cases[name] = {"status": decision.status.value, "code": decision.code,
                       "policy_version": decision.policy_version}
    approved = check_file_access(session, "mock_fs_read", {"path": allowed["path"]}, [allowed],
                                 task_id=session.task_id)
    publish_policy(session, rules, authorized_file_scopes=[])
    denied = check_file_access(session, "mock_fs_read", {"path": allowed["path"]}, [allowed],
                               task_id=session.task_id)
    cases["revoked"] = {"status": denied.status.value, "code": denied.code,
                        "policy_version": denied.policy_version}
    assert approved.snapshot.policy_version < denied.policy_version
    assert approved.snapshot.authorized_file_scopes == (allowed,)
    assert cases["first_five"]["status"] == "PROVED"
    assert all(item["status"] != "PROVED" for name, item in cases.items() if name != "first_five")
    return {"mode": "guarded-experimental", "coverage": "snapshot-and-comparator-only", "cases": cases}


if __name__ == "__main__":
    print(json.dumps(run_demo(), ensure_ascii=False, indent=2))
