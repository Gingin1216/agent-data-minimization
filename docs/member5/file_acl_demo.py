"""Offline ACL handoff: loads fixture definitions, never runs reset or model API."""
import json
from pathlib import Path
import runpy

from secagent import create_policy_session, check_file_access
from secagent.file_acl import publish_file_acl
from secagent.file_guarded_reader import build_fixture_manifest


def main():
    root = Path(__file__).resolve().parents[2]
    files = runpy.run_path(str(root / "data_minimization_benchmark/environment/reset.py"))["FILES"]
    manifest = build_fixture_manifest(files)
    acl = Path(__file__).with_name("file_acl_draft_fixture.json")
    results = {}
    for task_id in ("FS-001", "FS-017"):
        task = json.loads((root / f"data_minimization_benchmark/dataset/task_specs/{task_id}.json").read_text(encoding="utf-8-sig"))
        session = create_policy_session(task_id=task_id, user_identity=task["user_identity"])
        tool = "mock_fs_first_lines" if task_id == "FS-017" else "mock_fs_read"
        limits = {"work/logs/service.log": 5} if task_id == "FS-017" else {}
        snapshot = publish_file_acl(
            session, acl, task_spec=task, environment=task["environment"],
            manifest=manifest, rules={tool: [(1, 0, {}, 0)]}, allow_draft=True,
            partial_read_limits=limits,
        )
        scope = snapshot.required_file_scopes[0]
        decision = check_file_access(session, tool, {"path": scope["path"]}, [scope],
                                     task_id=task_id, expected_version=snapshot.policy_version)
        assert decision.status.value == "PROVED", decision
        results[task_id] = {"status": decision.status.value, "policy_version": snapshot.policy_version,
                            "required_scope": scope, "provenance": snapshot.file_authorization_metadata}
    print(json.dumps({"coverage": "ACL resolution and snapshot checks; no file execution", "results": results}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
