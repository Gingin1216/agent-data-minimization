"""Append-only policy lifecycle events and bounded approval."""

from copy import deepcopy
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from enum import Enum
import json
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
from uuid import uuid4


class PolicyState(str, Enum):
    GENERATED = "generated"
    VALIDATING = "validating"
    VALIDATED = "validated"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    PUBLISHED = "published"
    REJECTED = "rejected"
    EXPIRED = "expired"
    SUPERSEDED = "superseded"
    DISCARDED = "discarded"


@dataclass(frozen=True)
class PolicyEvent:
    event_id: str
    timestamp: str
    session_id: str
    task_id: str | None
    candidate_id: str
    base_version: int
    policy_version: int
    state: PolicyState
    source: str
    details: dict


_ALLOWED = {
    None: {PolicyState.GENERATED},
    PolicyState.GENERATED: {PolicyState.VALIDATING, PolicyState.REJECTED},
    PolicyState.VALIDATING: {PolicyState.VALIDATED, PolicyState.REJECTED},
    PolicyState.VALIDATED: {PolicyState.PENDING_APPROVAL, PolicyState.APPROVED, PolicyState.REJECTED},
    PolicyState.PENDING_APPROVAL: {PolicyState.APPROVED, PolicyState.REJECTED, PolicyState.EXPIRED},
    PolicyState.APPROVED: {PolicyState.PUBLISHED, PolicyState.REJECTED},
    PolicyState.PUBLISHED: {PolicyState.SUPERSEDED, PolicyState.DISCARDED},
}


def append_policy_event(session, candidate_id, base_version, state, source, **details):
    with session._lock:
        previous = session._candidate_states.get(candidate_id)
        if state not in _ALLOWED.get(previous, set()):
            raise ValueError(f"Invalid lifecycle transition: {previous} -> {state}")
        event = PolicyEvent(
            uuid4().hex, datetime.now(timezone.utc).isoformat(),
            session.session_id, session.task_id, candidate_id, base_version,
            session.policy_version, state, source, deepcopy(details),
        )
        session.policy_events.append(event)
        session._candidate_states[candidate_id] = state
        return event


def begin_candidate(session, candidate, base_version, source, *, memory_refs=(), memory_selection=None):
    candidate_id = uuid4().hex
    append_policy_event(session, candidate_id, base_version, PolicyState.GENERATED,
                        source, candidate=candidate, memory_references=list(memory_refs), memory_selection=memory_selection)
    append_policy_event(session, candidate_id, base_version, PolicyState.VALIDATING, source)
    return candidate_id


def export_policy_audit(session, path):
    """Export a consistent event snapshot as JSONL."""
    with session._lock:
        events = deepcopy(session.policy_events)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("".join(
        json.dumps(asdict(event), ensure_ascii=False, default=str) + "\n" for event in events
    ), encoding="utf-8")


def request_approval(session, candidate_id, base_version, source, candidate,
                     *, manual=False, approver=None, timeout=60.0, actor="terminal"):
    if timeout <= 0:
        raise ValueError("approval timeout must be positive")
    if not manual:
        append_policy_event(session, candidate_id, base_version, PolicyState.APPROVED,
                            source, mode="automatic", actor="host")
        return True
    append_policy_event(session, candidate_id, base_version, PolicyState.PENDING_APPROVAL,
                        source, actor=actor, identity_source="host_supplied", timeout_seconds=timeout)
    queue = Queue(maxsize=1)

    def wait_for_decision():
        try:
            if approver is None:
                answer = input(f"Apply generated policy {candidate}? [y/N] ")
                approved = answer.strip().lower() == "y"
            else:
                approved = approver(deepcopy(candidate)) is True
            queue.put((approved, None))
        except Exception as error:
            queue.put((False, type(error).__name__))

    Thread(target=wait_for_decision, daemon=True).start()
    try:
        approved, error = queue.get(timeout=timeout)
    except Empty:
        append_policy_event(session, candidate_id, base_version, PolicyState.EXPIRED,
                            source, code="approval_timeout", actor=actor)
        return False
    append_policy_event(
        session, candidate_id, base_version,
        PolicyState.APPROVED if approved else PolicyState.REJECTED,
        source, mode="manual", actor=actor, identity_source="host_supplied",
        code=error or ("approved" if approved else "approval_declined"),
    )
    return approved
