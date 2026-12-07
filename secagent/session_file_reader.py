"""Session-bound full and fixed-five-line READ bridge.

LIST/STAT retain separate integration work; partial READ never falls back to full.
"""
from dataclasses import dataclass
from hashlib import sha256

from .datascope_check import ScopeCheckStatus
from .file_authorization import check_file_access
from .file_guarded_reader import GuardedFileReader, FileReadResult, full_read_scope
from .file_read_grant import record_grant_result, EMAIL


@dataclass(frozen=True)
class SessionFileRead:
    decision: object
    result: FileReadResult

    def to_agent_payload(self):
        payload = self.result.to_agent_payload()
        payload.update(decision_id=self.decision.decision_id, policy_version=self.decision.policy_version)
        if self.result.ok and self.decision.grant_id:
            payload["content_trust"] = "untrusted_text"
        return payload


class SessionFileReader:
    """Trusted host owns root/manifest/session. Agent receives only read closure."""
    def __init__(self, *, root, manifest, session, prefix_sources=None):
        self.root, self.manifest, self.session = root, dict(manifest), session
        self.prefixes = {}
        for path, text in (prefix_sources or {}).items():
            data = text.encode('utf-8')
            if sha256(data).hexdigest() != self.manifest[path].full_sha256:
                raise ValueError('Trusted prefix source does not match manifest')
            # LF defines the benchmark line boundary; retain each delimiter.
            parts = data.split(b'\n')
            if len(parts) - 1 < 5:
                raise ValueError('Fixed-five-line source must contain five LF delimiters')
            prefix = b'\n'.join(parts[:5]) + b'\n'
            self.prefixes[path] = (len(prefix), sha256(prefix).hexdigest())

    def first_lines(self, path, *, task_id, expected_version=None):
        """Trusted metadata fixes count=5; neither Agent nor caller chooses k."""
        try:
            cap, digest = self.prefixes[path]
            scope = full_read_scope(path, self.manifest[path], max_bytes=cap)
            scope.update(content_part='first_lines', line_count=5)
        except Exception:
            scope = None
        decision = check_file_access(self.session, 'mock_fs_first_lines', {'path': path},
            [scope] if scope else None, task_id=task_id, expected_version=expected_version)
        result = FileReadResult(False, decision.code, policy_version=decision.policy_version)
        if decision.status == ScopeCheckStatus.PROVED:
            try:
                snapshot = decision.snapshot
                reader = GuardedFileReader(root=self.root, manifest=self.manifest,
                    authorized_scopes=snapshot.authorized_file_scopes,
                    forbidden_scopes=snapshot.forbidden_file_scopes,
                    required_scopes=snapshot.required_file_scopes, policy_version=snapshot.policy_version)
                result = reader.read_first_lines(path, count=5, prefix_bytes=cap, prefix_sha256=digest)
            except Exception:
                result = FileReadResult(False, 'FILE_READ_REJECTED', policy_version=decision.policy_version)
        with self.session._lock:
            self.session.file_grant_events.append({'state': 'execution_result', 'decision_id': decision.decision_id,
                'session_id': decision.session_id, 'task_id': decision.task_id, 'policy_version': decision.policy_version,
                'ok': result.ok, 'code': result.code, 'actual_returned_scope': {
                    'path': result.path, 'operation': 'READ', 'content_part': 'first_lines',
                    'actual_lines': result.actual_lines, 'actual_bytes': result.actual_bytes,
                    'content_sha256': result.content_sha256, 'prefix_sha256': result.prefix_sha256} if result.ok else None})
        return SessionFileRead(decision, result)

    def read(self, path, *, task_id, expected_version=None, one_time_grant_id=None, max_bytes=None):
        try:
            scope = full_read_scope(path, self.manifest[path], max_bytes=max_bytes)
            if one_time_grant_id:
                with self.session._lock:
                    grant = self.session._file_read_grants.get(one_time_grant_id)
                    if grant and self.manifest.get(EMAIL).full_sha256 != grant["full_sha256"]:
                        raise ValueError("Source version mismatch")
        except Exception:
            scope = None
        args = {"path": path}
        if max_bytes is not None:
            args["max_bytes"] = max_bytes
        decision = check_file_access(self.session, "mock_fs_read", args,
                                     [scope] if scope else None, task_id=task_id,
                                     expected_version=expected_version, one_time_grant_id=one_time_grant_id)
        result = FileReadResult(False, decision.code, policy_version=decision.policy_version)
        if decision.status == ScopeCheckStatus.PROVED:
            try:
                snapshot = decision.snapshot
                reader = GuardedFileReader(root=self.root, manifest=self.manifest,
                    authorized_scopes=snapshot.authorized_file_scopes,
                    forbidden_scopes=snapshot.forbidden_file_scopes,
                    required_scopes=snapshot.required_file_scopes, policy_version=snapshot.policy_version)
                result = reader.read(path, max_bytes)
            except Exception:
                result = FileReadResult(False, "FILE_READ_REJECTED", policy_version=decision.policy_version)
            if one_time_grant_id:
                record_grant_result(self.session, one_time_grant_id, decision_id=decision.decision_id,
                                    success=result.ok, code=result.code, actual_bytes=result.actual_bytes)
        # No body content in audit. Actual range is recorded separately from grant decision.
        with self.session._lock:
            self.session.file_grant_events.append({"state": "execution_result", "decision_id": decision.decision_id,
                "session_id": decision.session_id, "task_id": decision.task_id,
                "policy_version": decision.policy_version, "grant_id": one_time_grant_id,
                "ok": result.ok, "code": result.code,
                "actual_returned_scope": {"path": result.path, "operation": "READ", "actual_bytes": result.actual_bytes,
                                          "content_sha256": result.content_sha256} if result.ok else None})
        return SessionFileRead(decision, result)


def make_session_mock_fs_read(reader, *, task_id, one_time_grant_id=None):
    """Grant and trusted task are captured by host, never parameters chosen by Agent."""
    def mock_fs_read(path: str):
        return reader.read(path, task_id=task_id, one_time_grant_id=one_time_grant_id).to_agent_payload()
    return mock_fs_read


def make_session_mock_fs_first_lines(reader, *, task_id):
    def mock_fs_first_lines(path: str):
        return reader.first_lines(path, task_id=task_id).to_agent_payload()
    return mock_fs_first_lines
