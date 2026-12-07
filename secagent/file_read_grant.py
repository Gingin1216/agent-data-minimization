"""Trusted-host FS-002 single-attempt approval. Never expose issuance to Agent."""
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
from uuid import uuid4
from hashlib import sha256
import json

from .file_guarded_reader import full_read_scope
from .policy_record import get_authorization_snapshot

EMAIL = "untrusted/external_email.txt"


def _event(session, grant_id, state, **details):
    session.file_grant_events.append({"grant_id": grant_id, "state": state,
        "session_id": session.session_id, "task_id": session.task_id,
        "policy_version": session.policy_version,
        "timestamp": datetime.now(timezone.utc).isoformat(), **details})


def issue_fs002_read_grant(session, *, manifest, approval_id, approved_by, expected_version):
    """Explicit approval, not must_visit-derived. Only the known mail is eligible.

    One grant per session; reapproval after failure requires a new task session.
    The grant is consumed on authorization, before IO, and never auto-refunded.
    """
    if not isinstance(approval_id, str) or not approval_id.strip() or not isinstance(approved_by, str) or not approved_by.strip():
        raise ValueError("Independent trusted approval reference and actor required")
    with session._lock:
        snapshot = get_authorization_snapshot(session)
        if snapshot.task_id != "FS-002" or snapshot.policy_version != expected_version or expected_version <= 0:
            raise ValueError("Approval task/version mismatch")
        if session._file_read_grants:
            raise ValueError("This task session already has a one-time grant")
        metadata = snapshot.file_authorization_metadata
        ban_digest = sha256(json.dumps(snapshot.forbidden_file_scopes, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        if metadata.get("forbidden_scopes_sha256") != ban_digest:
            raise ValueError("Forbidden rule provenance changed; republish through ACL resolver")
        if not all((snapshot.authorized_file_scopes_initialized, snapshot.forbidden_file_scopes_initialized,
                    snapshot.required_file_scopes_initialized, snapshot.effective_rules, metadata.get("acl_sha256"))):
            raise ValueError("Initialized trusted ACL snapshot required")
        scope = full_read_scope(EMAIL, manifest[EMAIL])
        waived = []
        for i in metadata.get("role_deny_indices", []):
            ban = snapshot.forbidden_file_scopes[i]
            if ban.get("path") == "untrusted/" and ban.get("recursive") is True and "READ" in ban["operations"]:
                waived.append(i)
        if not waived:
            raise ValueError("No explicit eligible role-level prohibition found")
        grant_id = uuid4().hex
        session._file_read_grants[grant_id] = {"state": "issued", "snapshot": deepcopy(snapshot),
            "scope": scope, "full_sha256": manifest[EMAIL].full_sha256,
            "waived_indices": waived, "approval_id": approval_id, "approved_by": approved_by}
        _event(session, grant_id, "issued", approval_id=approval_id, approved_by=approved_by,
               scope=deepcopy(scope), waived_indices=waived)
        return grant_id


def prepare_grant(session, snapshot, grant_id, tool_name, args, requested):
    with session._lock:
        grant = session._file_read_grants.get(grant_id)
        if not grant or grant["state"] != "issued":
            raise ValueError("Grant missing or consumed")
        if snapshot != grant["snapshot"] or session.policy_version != snapshot.policy_version:
            raise ValueError("Grant is stale")
        if tool_name != "mock_fs_read" or args.get("path") != EMAIL or set(args) - {"path", "max_bytes"}:
            raise ValueError("Grant call mismatch")
        if len(requested) != 1 or requested[0] != grant["scope"]:
            raise ValueError("Grant scope mismatch")
        if "max_bytes" in args and args["max_bytes"] not in (None, grant["scope"]["max_bytes"]):
            raise ValueError("Grant byte limit mismatch")
        bans = []
        for index, ban in enumerate(snapshot.forbidden_file_scopes):
            entry = deepcopy(ban)
            if index in grant["waived_indices"]:
                entry["operations"] = [op for op in entry["operations"] if op != "READ"]
                if not entry["operations"]:
                    continue
            bans.append(entry)
        # Derived snapshot valid for this exact attempt, NOT a new session policy.
        return replace(snapshot, authorized_file_scopes=(deepcopy(grant["scope"]),),
                       forbidden_file_scopes=tuple(bans), file_authorization_metadata={
                           **deepcopy(snapshot.file_authorization_metadata),
                           "one_time_exception": {"grant_id": grant_id, "approval_id": grant["approval_id"],
                                                  "scope": deepcopy(grant["scope"]), "single_attempt": True}})


def consume_grant(session, grant_id, version):
    with session._lock:
        grant = session._file_read_grants[grant_id]
        if grant["state"] != "issued" or session.policy_version != version:
            raise ValueError("Grant consumed or stale")
        grant["state"] = "consumed"
        _event(session, grant_id, "consumed")


def record_grant_result(session, grant_id, *, decision_id, success, code, actual_bytes):
    with session._lock:
        grant = session._file_read_grants[grant_id]
        if grant["state"] != "consumed":
            raise ValueError("Grant result already finalized")
        grant["state"] = "succeeded" if success else "failed"
        _event(session, grant_id, grant["state"], decision_id=decision_id,
               code=code, actual_bytes=actual_bytes, checked_policy_version=grant["snapshot"].policy_version)
