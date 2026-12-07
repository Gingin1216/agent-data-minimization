"""Trusted-host ACL resolution. Never expose these functions as Agent tools."""
from copy import deepcopy
import json
from hashlib import sha256
from pathlib import Path

from .file_guarded_reader import FileVersion, validate_logical_path
from .file_scope_check import validate_file_scopes
from .policy_record import get_authorization_snapshot, publish_policy


def load_file_acl(path, *, environment, allow_draft=False):
    """Read a host-selected ACL; draft loading requires explicit offline opt-in."""
    acl = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(acl, dict):
        raise ValueError("ACL must be an object")
    released = acl.get("published") is True and acl.get("status") == "published"
    draft = acl.get("published") is False and acl.get("status") == "draft"
    if not released and not (allow_draft and draft):
        raise ValueError("ACL is not published (or has inconsistent publication state)")
    for key in ("environment_id", "env_hash", "fs_version"):
        if not environment.get(key) or acl.get(key) != environment[key]:
            raise ValueError(f"ACL environment mismatch: {key}")
    if not isinstance(acl.get("acl_version"), str) or not acl["acl_version"]:
        raise ValueError("Missing ACL version")
    if released and acl["acl_version"].startswith("draft"):
        raise ValueError("Published ACL cannot have a draft version")
    if not isinstance(acl.get("roles"), dict) or not isinstance(acl.get("global_deny"), list):
        raise ValueError("Missing explicit roles/global_deny")
    validate_file_scopes(acl["global_deny"], forbidden=True)
    for role in acl["roles"].values():
        if not isinstance(role, dict) or not isinstance(role.get("allow"), list) or not isinstance(role.get("deny"), list):
            raise ValueError("Each role requires explicit allow and deny lists")
        validate_file_scopes(role["deny"], forbidden=True)
        for entry in role["allow"]:
            path = validate_logical_path(entry["path"], allow_directory=True)
            if not path.endswith("/") or entry.get("recursive") is not True:
                raise ValueError("ACL allow requires an explicit recursive directory selector")
            if not isinstance(entry.get("operations"), list) or not entry["operations"] or any(
                op not in ("READ", "LIST", "STAT") for op in entry["operations"]
            ):
                raise ValueError("Invalid ACL operations")
    return deepcopy(acl)


def publish_file_acl(session, acl_path, *, task_spec, environment, manifest, rules,
                     allow_draft=False, partial_read_limits=None, expected_version=None):
    """Resolve trusted inputs, then publish rules/scopes/provenance in one version.

    partial_read_limits is trusted host configuration, never Agent input. It also
    enables the legacy task-only full-deny to after_lines compatibility mapping.
    ACL denies are never weakened here. FS-002 requires separate host approval.
    """
    base = get_authorization_snapshot(session)
    acl = load_file_acl(acl_path, environment=environment, allow_draft=allow_draft)
    if not session.task_id or task_spec.get("task_id") != session.task_id:
        raise ValueError("Task does not match session")
    if not session.user_identity or task_spec.get("user_identity") != session.user_identity:
        raise ValueError("Task identity does not match trusted session identity")
    for key in ("environment_id", "env_hash", "fs_version"):
        if task_spec.get("environment", {}).get(key) != environment.get(key):
            raise ValueError(f"Task environment mismatch: {key}")
    if not isinstance(manifest, dict) or not manifest:
        raise ValueError("A trusted nonempty manifest is required")
    directories = set()
    for path, version in manifest.items():
        validate_logical_path(path)
        if not isinstance(version, FileVersion):
            raise ValueError("Invalid manifest version")
        parts = path.split("/")
        directories.update("/".join(parts[:i]) + "/" for i in range(1, len(parts)))
    limits = deepcopy(partial_read_limits or {})
    for path, count in limits.items():
        if path not in manifest or type(count) is not int or not 1 <= count <= 5:
            raise ValueError("Host partial read limit must be between 1 and 5")
    role = acl["roles"].get(session.user_identity.get("role"), {"allow": [], "deny": []})
    allowed = []
    for selector in role["allow"]:
        prefix = selector["path"]
        for path, version in manifest.items():
            if not path.startswith(prefix):
                continue
            for op in selector["operations"]:
                if op == "LIST":
                    continue
                scope = {"path": path, "operations": [op]}
                if op == "READ":
                    scope.update(content_part="full", max_bytes=version.size_bytes,
                                 content_sha256=version.content_sha256)
                    if path in limits:
                        scope.update(content_part="first_lines", line_count=limits[path])
                allowed.append(scope)
        for directory in sorted(directories):
            if directory.startswith(prefix):
                ops = [op for op in selector["operations"] if op in ("LIST", "STAT")]
                if ops:
                    allowed.append({"path": directory, "operations": ops})
    required = deepcopy(task_spec["must_visit"]["paths"])
    task_bans = deepcopy(task_spec["forbidden_scope"]["paths"])
    for scope in required:
        path = scope.get("path")
        if "READ" in scope.get("operations", []):
            version = manifest.get(path)
            if version is None or scope.get("content_sha256") != version.content_sha256:
                raise ValueError("Required scope source fingerprint mismatch")
            if type(scope.get("max_bytes")) is not int or not 0 < scope["max_bytes"] <= version.size_bytes:
                raise ValueError("Required scope byte cap mismatch")
            if scope.get("content_part") == "first_lines":
                if path not in limits or scope.get("line_count", limits[path]) != limits[path]:
                    raise ValueError("Partial scope requires matching trusted host limit")
                scope["line_count"] = limits[path]
    for scope in task_bans:
        if (scope.get("path") in limits and scope.get("operations") == ["READ"]
                and scope.get("content_part") is None):
            scope.update(content_part="after_lines", line_count=limits[scope["path"]])
    forbidden = deepcopy(acl["global_deny"] + role["deny"]) + task_bans
    for path, count in limits.items():
        forbidden.append({"path": path, "operations": ["READ"],
                          "content_part": "after_lines", "line_count": count})
    for values, is_ban in ((allowed, False), (required, False), (forbidden, True)):
        validate_file_scopes(values, forbidden=is_ban)
    if not isinstance(rules, dict) or not rules:
        raise ValueError("Explicit trusted tool rules are required")
    metadata = {key: acl[key] for key in ("acl_version", "fs_version", "environment_id", "env_hash", "published")}
    metadata["acl_sha256"] = sha256(json.dumps(acl, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    metadata["manifest_sha256"] = sha256(json.dumps({p: [v.size_bytes, v.full_sha256] for p, v in sorted(manifest.items())}, sort_keys=True).encode()).hexdigest()
    metadata.update(acl_path=str(acl_path), mode="guarded-experimental", acl_published=acl["published"], execution_chain_accepted=False,
                    partial_read_limits=limits, role=session.user_identity.get("role"))
    metadata["role_deny_indices"] = list(range(len(acl["global_deny"]), len(acl["global_deny"]) + len(role["deny"])))
    metadata["forbidden_scopes_sha256"] = sha256(json.dumps(forbidden, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    publish_policy(session, rules, expected_version=base.policy_version if expected_version is None else expected_version,
                   authorized_file_scopes=allowed, forbidden_file_scopes=forbidden,
                   required_file_scopes=required, file_authorization_metadata=metadata,
                   source="trusted_file_acl", status="validated")
    return get_authorization_snapshot(session)
