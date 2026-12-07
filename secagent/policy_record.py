"""Shared records for policy generation and validation."""

from copy import deepcopy
from threading import RLock
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple
from uuid import uuid4

from .datascope_v1 import DataScope
from .policy_audit import PolicyState, append_policy_event, begin_candidate


@dataclass(frozen=True)
class ValidationIssue:
    path: str
    code: str
    message: str


@dataclass(frozen=True)
class PolicyRecord:
    session_id: str
    policy_version: int
    effective_rules: Optional[Dict[str, list]]
    model_candidate: Any
    source: str
    validation_status: str
    validation_results: Tuple[ValidationIssue, ...] = ()
    minimality_status: str = "unverified"
    task_id: Optional[str] = None
    data_scopes: Tuple[DataScope, ...] = ()
    model: Optional[str] = None
    forbidden_data_scopes: Tuple[DataScope, ...] = ()
    required_data_scopes: Tuple[DataScope, ...] = ()
    forbidden_data_scopes_initialized: bool = False
    candidate_id: Optional[str] = None
    lifecycle_state: Optional[PolicyState] = None
    authorized_file_scopes: Tuple[dict, ...] = ()
    forbidden_file_scopes: Tuple[dict, ...] = ()
    required_file_scopes: Tuple[dict, ...] = ()
    authorized_file_scopes_initialized: bool = False
    forbidden_file_scopes_initialized: bool = False
    required_file_scopes_initialized: bool = False
    file_authorization_metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        """Return a JSON-ready record, describing legacy Python predicates by name."""
        def serialize(value):
            if isinstance(value, DataScope):
                return value.model_dump(mode="json")
            if isinstance(value, dict):
                return {key: serialize(item) for key, item in value.items()}
            if isinstance(value, (list, tuple)):
                return [serialize(item) for item in value]
            if callable(value):
                return {"python_predicate": getattr(value, "__qualname__", type(value).__qualname__)}
            return value

        return serialize(asdict(self))


@dataclass(frozen=True)
class AuthorizationSnapshot:
    session_id: str
    task_id: Optional[str]
    policy_version: int
    effective_rules: Optional[Dict[str, list]]
    authorized_data_scopes: Tuple[DataScope, ...]
    forbidden_data_scopes: Tuple[DataScope, ...] = ()
    required_data_scopes: Tuple[DataScope, ...] = ()
    authorized_file_scopes: Tuple[dict, ...] = ()
    forbidden_file_scopes: Tuple[dict, ...] = ()
    required_file_scopes: Tuple[dict, ...] = ()
    authorized_file_scopes_initialized: bool = False
    forbidden_file_scopes_initialized: bool = False
    required_file_scopes_initialized: bool = False
    file_authorization_metadata: dict = field(default_factory=dict)
    forbidden_data_scopes_initialized: bool = False


class PolicyVersionConflict(RuntimeError):
    """The policy changed while a candidate was being prepared."""


@dataclass
class PolicySession:
    session_id: str = field(default_factory=lambda: uuid4().hex)
    task_id: Optional[str] = None
    user_query: Optional[str] = None
    available_tools: List[Dict[str, Any]] = field(default_factory=list)
    user_identity: Optional[Mapping[str, Any]] = None
    remaining_tool_calls: List[Dict[str, Any]] = field(default_factory=list)
    records: List[PolicyRecord] = field(default_factory=list)
    decision_traces: List[Any] = field(default_factory=list)
    policy_events: List[Any] = field(default_factory=list)
    memory_reuse_events: List[Any] = field(default_factory=list)
    file_grant_events: List[dict] = field(default_factory=list)
    _file_read_grants: Dict[str, Any] = field(default_factory=dict, init=False, repr=False)
    _candidate_states: Dict[str, PolicyState] = field(default_factory=dict, init=False, repr=False)
    _active_candidate_id: Optional[str] = field(default=None, init=False, repr=False)
    _snapshot: Optional[AuthorizationSnapshot] = field(default=None, init=False, repr=False)
    _lock: Any = field(default_factory=RLock, init=False, repr=False, compare=False)

    @property
    def policy_version(self) -> int:
        return self._snapshot.policy_version if self._snapshot is not None else 0

    @property
    def security_policy(self) -> Optional[Dict[str, list]]:
        return get_authorization_snapshot(self).effective_rules

    @property
    def authorized_data_scopes(self) -> Tuple[DataScope, ...]:
        return get_authorization_snapshot(self).authorized_data_scopes

    @property
    def authorized_file_scopes(self) -> Tuple[dict, ...]:
        return get_authorization_snapshot(self).authorized_file_scopes


def get_authorization_snapshot(session: PolicySession) -> AuthorizationSnapshot:
    """Return a detached snapshot suitable for one tool invocation."""
    with session._lock:
        if session._snapshot is None:
            return AuthorizationSnapshot(session.session_id, session.task_id, 0, None, ())
        return deepcopy(session._snapshot)


def create_policy_session(
    *,
    task_id: Optional[str] = None,
    user_identity: Optional[Mapping[str, Any]] = None,
    user_query: Optional[str] = None,
    authorized_data_scopes: Iterable[DataScope] = (),
    forbidden_data_scopes: Optional[Iterable[DataScope]] = None,
    required_data_scopes: Iterable[DataScope] = (),
    authorized_file_scopes: Optional[Iterable[Mapping[str, Any]]] = None,
    forbidden_file_scopes: Optional[Iterable[Mapping[str, Any]]] = None,
    required_file_scopes: Optional[Iterable[Mapping[str, Any]]] = None,
    remaining_tool_calls: Iterable[Mapping[str, Any]] = (),
) -> PolicySession:
    """Initialize trusted inputs; None means bans are not yet confirmed.

    An explicit empty iterable confirms there are no bans. The Agent cannot
    provide these inputs or set the derived initialization flag.
    """
    session = PolicySession(task_id=task_id, user_query=user_query, user_identity=deepcopy(user_identity))
    session.remaining_tool_calls = deepcopy(list(remaining_tool_calls))
    scopes = tuple(authorized_data_scopes)
    forbidden = None if forbidden_data_scopes is None else tuple(forbidden_data_scopes)
    required = tuple(required_data_scopes)
    if (scopes or forbidden is not None or required or any(value is not None for value in
            (authorized_file_scopes, forbidden_file_scopes, required_file_scopes))):
        publish_policy(session, None, authorized_data_scopes=scopes,
                       forbidden_data_scopes=forbidden, required_data_scopes=required,
                       authorized_file_scopes=authorized_file_scopes,
                       forbidden_file_scopes=forbidden_file_scopes,
                       required_file_scopes=required_file_scopes, source="trusted_context")
    return session


def publish_policy(
    session: PolicySession,
    rules: Optional[Dict[str, list]],
    *,
    expected_version: Optional[int] = None,
    authorized_data_scopes: Optional[Iterable[DataScope]] = None,
    forbidden_data_scopes: Optional[Iterable[DataScope]] = None,
    required_data_scopes: Optional[Iterable[DataScope]] = None,
    authorized_file_scopes: Optional[Iterable[Mapping[str, Any]]] = None,
    forbidden_file_scopes: Optional[Iterable[Mapping[str, Any]]] = None,
    required_file_scopes: Optional[Iterable[Mapping[str, Any]]] = None,
    file_authorization_metadata: Optional[Mapping[str, Any]] = None,
    source: str = "manual",
    candidate: Any = None,
    status: str = "unverified",
    model: Optional[str] = None,
    user_query: Optional[str] = None,
    clear_query: bool = False,
    candidate_id: Optional[str] = None,
) -> None:
    """Publish one version of tool rules and trusted scopes."""
    prepared = deepcopy(rules)
    if prepared is not None:
        for name, tool_rules in prepared.items():
            prepared[name] = sorted(tool_rules, key=lambda rule: (rule[0], -rule[1]))
    with session._lock:
        previous = get_authorization_snapshot(session)
        if expected_version is not None and previous.policy_version != expected_version:
            raise PolicyVersionConflict("Policy changed while preparing the candidate.")
        if candidate is not None and candidate_id is None:
            raise ValueError("Model candidates require a validated lifecycle ticket.")
        if candidate_id is not None:
            events = [event for event in session.policy_events if event.candidate_id == candidate_id]
            if (session._candidate_states.get(candidate_id) != PolicyState.APPROVED
                    or not events or events[0].base_version != previous.policy_version):
                raise ValueError("Candidate validation/approval is missing or stale.")
            validated = next((event for event in events if event.state == PolicyState.VALIDATED), None)
            if validated is None or validated.details.get("candidate") != candidate:
                raise ValueError("Published candidate differs from validated candidate.")
            expected_rules = {
                name: [rule for rule in rules if rule[0] < 100]
                for name, rules in (previous.effective_rules or {}).items()
                if any(rule[0] < 100 for rule in rules)
            }
            for rule in candidate:
                expected_rules.setdefault(rule["name"], []).append((100, 0, rule["args"], 0))
            expected_rules = {name: sorted(rules, key=lambda rule: (rule[0], -rule[1]))
                              for name, rules in expected_rules.items()}
            if prepared != expected_rules or any(value is not None for value in (
                authorized_data_scopes, forbidden_data_scopes, required_data_scopes,
                authorized_file_scopes, forbidden_file_scopes, required_file_scopes, file_authorization_metadata,
            )):
                raise ValueError("Model publication differs from validated tool rules or trusted scopes.")
        scopes = previous.authorized_data_scopes
        if authorized_data_scopes is not None:
            scopes = tuple(
                DataScope.model_validate(scope.model_dump() if isinstance(scope, DataScope) else scope)
                for scope in authorized_data_scopes
            )
        def normalize(values, previous_values):
            if values is None:
                return previous_values
            return tuple(DataScope.model_validate(value.model_dump() if isinstance(value, DataScope) else value) for value in values)

        forbidden = normalize(forbidden_data_scopes, previous.forbidden_data_scopes)
        required = normalize(required_data_scopes, previous.required_data_scopes)
        initialized = (previous.forbidden_data_scopes_initialized
                       if forbidden_data_scopes is None else True)
        from .file_scope_check import validate_file_scopes

        def normalize_files(values, old_values, *, forbidden=False):
            if values is None:
                return old_values
            if isinstance(values, (str, bytes, Mapping)):
                raise ValueError("Expected a file scope collection.")
            copied = deepcopy(tuple(values))
            validate_file_scopes(copied, forbidden=forbidden)
            return copied

        file_fields = {
            "file_authorization_metadata": deepcopy(dict(file_authorization_metadata)) if file_authorization_metadata is not None else deepcopy(previous.file_authorization_metadata),
            "authorized_file_scopes": normalize_files(authorized_file_scopes, previous.authorized_file_scopes),
            "forbidden_file_scopes": normalize_files(forbidden_file_scopes, previous.forbidden_file_scopes, forbidden=True),
            "required_file_scopes": normalize_files(required_file_scopes, previous.required_file_scopes),
            "authorized_file_scopes_initialized": previous.authorized_file_scopes_initialized if authorized_file_scopes is None else True,
            "forbidden_file_scopes_initialized": previous.forbidden_file_scopes_initialized if forbidden_file_scopes is None else True,
            "required_file_scopes_initialized": previous.required_file_scopes_initialized if required_file_scopes is None else True,
        }
        snapshot = AuthorizationSnapshot(
            session.session_id, session.task_id, previous.policy_version + 1, prepared, scopes, forbidden, required,
            forbidden_data_scopes_initialized=initialized, **deepcopy(file_fields),
        )
        before = {
            "rules": previous.effective_rules,
            "authorized": [scope.model_dump(mode="json") for scope in previous.authorized_data_scopes],
            "forbidden": [scope.model_dump(mode="json") for scope in previous.forbidden_data_scopes],
            "required": [scope.model_dump(mode="json") for scope in previous.required_data_scopes],
            "forbidden_initialized": previous.forbidden_data_scopes_initialized,
        }
        after = {
            "rules": prepared,
            "authorized": [scope.model_dump(mode="json") for scope in scopes],
            "forbidden": [scope.model_dump(mode="json") for scope in forbidden],
            "required": [scope.model_dump(mode="json") for scope in required],
            "forbidden_initialized": initialized,
        }
        before.update({name: deepcopy(getattr(previous, name)) for name in file_fields})
        after.update(deepcopy(file_fields))
        if candidate_id is None:
            candidate_id = begin_candidate(session, prepared, previous.policy_version, source)
            append_policy_event(session, candidate_id, previous.policy_version,
                                PolicyState.VALIDATED, source, mode="trusted_host")
            append_policy_event(session, candidate_id, previous.policy_version,
                                PolicyState.APPROVED, source, mode="trusted_host")
        record = PolicyRecord(
            session_id=snapshot.session_id,
            task_id=snapshot.task_id,
            policy_version=snapshot.policy_version,
            effective_rules=deepcopy(prepared),
            data_scopes=deepcopy(scopes),
            forbidden_data_scopes=deepcopy(forbidden),
            required_data_scopes=deepcopy(required),
            forbidden_data_scopes_initialized=initialized,
            model_candidate=deepcopy(candidate),
            source=source,
            validation_status=status,
            model=model,
            candidate_id=candidate_id, lifecycle_state=PolicyState.PUBLISHED, **deepcopy(file_fields),
        )
        if clear_query or user_query is not None:
            session.user_query = user_query
        old_candidate = session._active_candidate_id
        session.records.append(record)
        session._snapshot = snapshot
        append_policy_event(session, candidate_id, previous.policy_version,
                            PolicyState.PUBLISHED, source, before=before, after=after)
        if old_candidate is not None:
            state = PolicyState.DISCARDED if prepared is None else PolicyState.SUPERSEDED
            append_policy_event(session, old_candidate, previous.policy_version, state,
                                source, replaced_by=candidate_id)
        session._active_candidate_id = candidate_id
