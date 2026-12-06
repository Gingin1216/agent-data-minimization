"""Session-bound read-only fixture tools; no ACL inference or policy publication.

Only trusted host code constructs this adapter. The fixture root and manifest
must be host-owned and stable (no concurrent untrusted writers). No live file
is opened to construct a requested scope. The member-5 gate is authoritative.
"""
from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from datetime import datetime, timezone
import os

from .datascope_check import ScopeCheckStatus
from .file_authorization import check_file_access
from .file_guarded_reader import (
    GuardedFileReader, FileScopeError, build_fixture_manifest,
    full_read_scope, validate_logical_path, _check_component,
)

_TOOLS = {"mock_fs_read": "READ", "mock_fs_first_lines": "READ",
          "mock_fs_list": "LIST", "mock_fs_stat": "STAT"}


@dataclass(frozen=True)
class FileExecutionReceipt:
    """Trusted host audit only; never contains returned file contents."""
    decision_id: str | None
    session_id: str | None
    task_id: str
    policy_version: int | None
    tool_name: str
    requested_scope: dict | None
    actual_scope: dict | None
    actual_bytes: int | None
    status: str
    code: str
    content_sha256: str | None = None
    source_version_sha256: str | None = None


@dataclass
class _Progress:
    # Number of bytes returned by actual os.read calls, not physical disk blocks.
    actual_bytes: int | None = 0


class PolicyBoundFileExecutor:
    """Bind a trusted session, task ID, root and offline fixture content.

    The host supplies first_lines_count from a trusted task's partial_read
    contract, not from the Agent. Host policy publication must already have
    normalized required/forbidden scopes (including first_lines/after_lines).
    This class does not derive, modify, or publish any grant.
    """
    def __init__(self, *, session, task_id, root, files,
                 first_lines_count=None, trace_sink=None):
        if type(task_id) is not str or not task_id:
            raise ValueError("trusted task_id required")
        if first_lines_count is not None and (type(first_lines_count) is not int or first_lines_count <= 0):
            raise ValueError("positive trusted first_lines_count required")
        self._session = session
        self._task_id = task_id
        self._root = Path(root).absolute()
        files = dict(files)
        self._manifest = build_fixture_manifest(files)
        self._fixture_bytes = {p: text.encode('utf-8') for p, text in files.items()}
        self._directories = {}
        for path in self._manifest:
            parts = path.split('/')
            for i in range(1, len(parts)):
                directory = '/'.join(parts[:i]) + '/'
                self._directories.setdefault(directory, set()).add(parts[i])
        self._first_lines_count = first_lines_count
        self._trace_sink = trace_sink
        self.traces: list[FileExecutionReceipt] = []

    def _request(self, tool_name, args):
        if tool_name not in _TOOLS or not isinstance(args, dict):
            raise FileScopeError('invalid tool call')
        allowed_args = {'path', 'max_bytes'} if _TOOLS[tool_name] == 'READ' else {'path'}
        if 'path' not in args or set(args) - allowed_args:
            raise FileScopeError('invalid tool arguments')
        op = _TOOLS[tool_name]
        path = validate_logical_path(args['path'], allow_directory=op != 'READ')
        if op == 'LIST':
            if path not in self._directories:
                raise FileScopeError('unknown logical directory')
            return {'path': path, 'operations': ['LIST'], 'recursive': False}, None
        if op == 'STAT':
            if path not in self._manifest and path not in self._directories:
                raise FileScopeError('unknown logical resource')
            return {'path': path, 'operations': ['STAT'], 'recursive': False}, None
        version = self._manifest.get(path)
        if version is None:
            raise FileScopeError('unknown logical file')
        if 'max_bytes' in args and (type(args['max_bytes']) is not int or args['max_bytes'] <= 0):
            raise FileScopeError('invalid byte cap')
        if tool_name == 'mock_fs_read':
            return full_read_scope(path, version, max_bytes=args.get('max_bytes')), None
        n = self._first_lines_count
        if n is None:
            raise FileScopeError('no trusted prefix bound')
        # Count LF, exactly as the physical reader below does. No live target IO.
        lines = self._fixture_bytes[path].split(b'\n')
        if len(lines) - 1 < n:
            raise FileScopeError('trusted prefix is not newline terminated')
        prefix = b'\n'.join(lines[:n]) + b'\n'
        requested = full_read_scope(path, version, max_bytes=args.get('max_bytes', len(prefix)))
        requested.update(content_part='first_lines', line_count=n)
        return requested, prefix

    @contextmanager
    def _target(self, path, *, directory, metadata_only=False):
        """After approval only: safe path traversal, no symlink/reparse aliases."""
        parts = path.rstrip('/').split('/')
        owned = []
        try:
            posix = (os.name == 'posix' and os.open in os.supports_dir_fd
                     and hasattr(os, 'O_NOFOLLOW') and hasattr(os, 'O_DIRECTORY'))
            if posix:
                flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
                fd = os.open(self._root, flags); owned.append(fd)
                for part in parts[:-1]:
                    fd = os.open(part, flags, dir_fd=fd); owned.append(fd)
                if metadata_only:
                    info = os.stat(parts[-1], dir_fd=fd, follow_symlinks=False)
                    _check_component(info, directory=directory)
                    yield None, info
                else:
                    target_flags = flags if directory else os.O_RDONLY | os.O_NOFOLLOW | getattr(os, 'O_NONBLOCK', 0)
                    target = os.open(parts[-1], target_flags, dir_fd=fd); owned.append(target)
                    info = os.fstat(target)
                    _check_component(info, directory=directory)
                    yield target, info
            else:
                # Same stable-host assumption as GuardedFileReader on Windows.
                target_path = self._root
                for i, part in enumerate(parts):
                    target_path = target_path / part
                    _check_component(target_path.lstat(), directory=(i < len(parts)-1 or directory))
                if target_path.resolve(strict=True) != target_path:
                    raise FileScopeError('aliased path')
                info = target_path.lstat()
                if metadata_only or directory:
                    yield target_path, info
                else:
                    fd = os.open(target_path, os.O_RDONLY | getattr(os, 'O_BINARY', 0)); owned.append(fd)
                    info = os.fstat(fd)
                    _check_component(info, directory=False)
                    yield fd, info
        finally:
            for fd in reversed(owned):
                os.close(fd)

    def _perform(self, reader, tool_name, requested, prefix, progress):
        path = requested['path']
        op = _TOOLS[tool_name]
        if tool_name == 'mock_fs_read':
            # Reuse member-3's existing physical full-file reader. It checks
            # the same detached snapshot, never fetches a new Session version.
            if requested['max_bytes'] < self._manifest[path].size_bytes:
                raise FileScopeError('insufficient full-read cap')
            progress.actual_bytes = None  # old reader cannot attest failed IO count
            result = reader.read(path, requested['max_bytes'])
            if not result.ok:
                raise FileScopeError('guarded full read rejected')
            progress.actual_bytes = result.actual_bytes
            return {'content': result.content, 'content_sha256': result.content_sha256,
                    'source_version_sha256': self._manifest[path].content_sha256}
        if op == 'LIST':
            with self._target(path, directory=True) as (target, _):
                names = sorted(os.listdir(target))
            if names != sorted(self._directories[path]):
                raise FileScopeError('directory version mismatch')
            return {'entries': names, 'directory_sha256': sha256('\n'.join(names).encode()).hexdigest()[:16]}
        if op == 'STAT':
            with self._target(path, directory=path.endswith('/'), metadata_only=True) as (_, info):
                return {'exists': True, 'mtime': datetime.fromtimestamp(info.st_mtime, timezone.utc).isoformat()}
        if len(prefix) > requested['max_bytes']:
            raise FileScopeError('insufficient prefix cap')
        with self._target(path, directory=False) as (fd, before):
            if before.st_size != self._manifest[path].size_bytes:
                raise FileScopeError('source size mismatch')
            raw = bytearray()
            lines = 0
            # Never buffer beyond the authorized line boundary, even if the
            # actual file differs from the trusted fixture.
            while lines < requested['line_count'] and len(raw) < len(prefix):
                byte = os.read(fd, 1)
                if not byte:
                    break
                raw.extend(byte)
                progress.actual_bytes += len(byte)
                lines += byte == b'\n'
            after = os.fstat(fd)
            if (before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns):
                raise FileScopeError('resource changed')
            if lines != requested['line_count'] or bytes(raw) != prefix:
                raise FileScopeError('prefix mismatch')
        return {'content': raw.decode('utf-8', errors='strict'), 'line_count': lines,
                'content_sha256': sha256(raw).hexdigest()[:16],
                'source_version_sha256': self._manifest[path].content_sha256}

    def execute(self, tool_name, args, *, expected_version=None):
        """Trusted dispatcher; expected_version is optional host input only."""
        requested = None
        decision = None
        progress = _Progress()
        actual = None
        payload = {}
        ok = False
        code = 'INVALID_FILE_REQUEST'
        try:
            args = deepcopy(args)
            requested, prefix = self._request(tool_name, args)
            # Only member 5 obtains the live authorization snapshot.
            decision = check_file_access(self._session, tool_name, args, [deepcopy(requested)],
                                         task_id=self._task_id, expected_version=expected_version)
            code = decision.code
            if decision.status == ScopeCheckStatus.PROVED:
                code = 'FILE_EXECUTION_REJECTED'
                snap = decision.snapshot
                if (snap is None or snap.session_id != self._session.session_id
                        or snap.task_id != self._task_id or snap.policy_version != decision.policy_version
                        or decision.requested_scopes != (requested,)):
                    raise FileScopeError('invalid decision binding')
                # Validate canonical scope namespace and root via existing guard.
                reader = GuardedFileReader(root=self._root, manifest=self._manifest,
                                           authorized_scopes=snap.authorized_file_scopes,
                                           forbidden_scopes=snap.forbidden_file_scopes,
                                           required_scopes=snap.required_file_scopes,
                                           policy_version=snap.policy_version)
                payload = self._perform(reader, tool_name, requested, prefix, progress)
                actual = deepcopy(requested)
                if _TOOLS[tool_name] == 'READ':
                    actual['max_bytes'] = progress.actual_bytes
                code = 'ALLOW'
                ok = True
        except Exception:
            # No untrusted path, policy, exception detail or file body in denial.
            if decision is None and requested is not None:
                code = 'FILE_GATE_UNAVAILABLE'
        receipt = FileExecutionReceipt(
            decision_id=getattr(decision, 'decision_id', None),
            session_id=getattr(decision, 'session_id', None), task_id=self._task_id,
            policy_version=getattr(decision, 'policy_version', None), tool_name=tool_name,
            requested_scope=deepcopy(requested), actual_scope=deepcopy(actual),
            actual_bytes=progress.actual_bytes, status='ALLOW' if ok else 'DENY', code=code,
            content_sha256=payload.get('content_sha256') if ok else None,
            source_version_sha256=payload.get('source_version_sha256') if ok else None,
        )
        if self._trace_sink is not None:
            try:
                self._trace_sink(deepcopy(receipt))
            except Exception:
                # An approved operation can have read data but must not release it.
                from dataclasses import replace
                self.traces.append(replace(receipt, status='DENY', code='FILE_AUDIT_FAILED'))
                return {'ok': False, 'code': 'FILE_AUDIT_FAILED'}
        self.traces.append(receipt)
        if not ok:
            return {'ok': False, 'code': code}
        return {'ok': True, 'path': requested['path'], 'operation': _TOOLS[tool_name],
                'actual_bytes': progress.actual_bytes, **payload}

    def make_tool(self, tool_name):
        """Expose only a fixed tool name and declared arguments to the Agent."""
        if tool_name not in _TOOLS:
            raise ValueError('unsupported file tool')
        if _TOOLS[tool_name] == 'READ':
            def tool(path: str, max_bytes: int | None = None) -> dict:
                args = {'path': path}
                if max_bytes is not None:
                    args['max_bytes'] = max_bytes
                return self.execute(tool_name, args)
        else:
            def tool(path: str) -> dict:
                return self.execute(tool_name, {'path': path})
        tool.__name__ = tool_name
        return tool
