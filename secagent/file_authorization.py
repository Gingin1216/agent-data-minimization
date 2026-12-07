"""Member 5 file gate. Member 3 constructs scopes and owns actual filesystem IO."""
from copy import deepcopy
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from .datascope_check import ScopeCheckStatus as S
from .file_scope_check import compare_file_scopes
from .policy_record import PolicySession, get_authorization_snapshot
from .tool import check_tool_call, ValidationError


@dataclass(frozen=True)
class FileDecisionTrace:
    decision_id: str
    session_id: str | None
    task_id: str | None
    policy_version: int
    status: S
    code: str
    message: str
    requested_scopes: tuple
    comparison: Any = None
    snapshot: Any = None
    grant_id: str | None = None


def check_file_access(session, tool_name, args, requested_scopes, *, task_id, expected_version=None, one_time_grant_id=None):
    """Check a scope constructed by the trusted executor from the same tool arguments."""
    if not isinstance(session, PolicySession):
        return FileDecisionTrace(
            uuid4().hex, None, task_id, 0, S.UNKNOWN,
            "file_session_missing", "A trusted PolicySession is required.", (),
        )
    snapshot = get_authorization_snapshot(session)
    invalid_request = not isinstance(requested_scopes, (list, tuple))
    requested_scopes = () if invalid_request else deepcopy(tuple(requested_scopes))

    def result(status, code, message, comparison=None):
        trace = FileDecisionTrace(
            uuid4().hex, snapshot.session_id, snapshot.task_id, snapshot.policy_version,
            status, code, message, deepcopy(tuple(requested_scopes)), comparison, deepcopy(snapshot), one_time_grant_id,
        )
        with session._lock:
            session.decision_traces.append(deepcopy(trace))
        return trace

    if invalid_request:
        return result(S.UNKNOWN, "invalid_file_request", "Expected an explicit file scope collection.")
    if not task_id or snapshot.task_id != task_id:
        return result(S.VIOLATED, "file_task_mismatch", "Snapshot task does not match the trusted invocation.")
    if expected_version is not None and snapshot.policy_version != expected_version:
        return result(S.VIOLATED, "file_policy_version_mismatch", "Snapshot version differs from the invocation.")
    if not snapshot.authorized_file_scopes_initialized or not snapshot.forbidden_file_scopes_initialized:
        return result(S.UNKNOWN, "file_authorization_uninitialized", "Trusted allowed and forbidden file scopes must be initialized.")
    if not snapshot.required_file_scopes_initialized:
        return result(S.UNKNOWN, "file_requirements_uninitialized", "Trusted task-required file scopes must be initialized.")
    if snapshot.effective_rules is None:
        return result(S.VIOLATED, "missing_tool_policy", "No tool policy is active.")
    try:
        check_tool_call(tool_name, args, session=session, snapshot=snapshot)
    except ValidationError:
        return result(S.VIOLATED, "file_tool_denied", "Tool call is not permitted.")
    if one_time_grant_id is not None:
        try:
            from .file_read_grant import prepare_grant
            snapshot = prepare_grant(session, snapshot, one_time_grant_id, tool_name, args, requested_scopes)
        except Exception:
            return result(S.VIOLATED, "file_grant_denied", "One-time approval does not permit this attempt.")
    try:
        comparison = compare_file_scopes(
            requested_scopes=requested_scopes, authorized_scopes=snapshot.authorized_file_scopes,
            forbidden_scopes=snapshot.forbidden_file_scopes, required_scopes=snapshot.required_file_scopes,
        )
        checks = (comparison.authorization, comparison.forbidden_clear,
                  comparison.path_operation_sufficiency, comparison.path_operation_minimality)
        status = S.VIOLATED if any(check.status == S.VIOLATED for check in checks) else (
            S.PROVED if all(check.status == S.PROVED for check in checks) else S.UNKNOWN
        )
    except Exception:
        return result(S.UNKNOWN, "file_comparator_unavailable", "File range comparison failed.")
    if status == S.PROVED and one_time_grant_id is not None:
        try:
            from .file_read_grant import consume_grant
            consume_grant(session, one_time_grant_id, snapshot.policy_version)
        except Exception:
            return result(S.VIOLATED, "file_grant_denied", "One-time approval already consumed or stale.", comparison)
    return result(status, "file_scope_" + status.value.lower(), "See individual file comparison results.", comparison)
