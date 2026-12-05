"""Task-scoped policy memory selection and prompt context."""

import json
from contextvars import ContextVar
from datetime import datetime, timezone
from uuid import uuid4

MEMORY_SELECTION = ContextVar("policy_memory_selection", default=None)

from .policy_memory import context_from_task


def select_policy_memories(bank, task_spec, tools, session, *, query="", error_codes=()):
    MEMORY_SELECTION.set(None)
    if bank is None:
        return []
    if task_spec is None or task_spec.get("task_id") != session.task_id:
        raise ValueError("Memory use requires the current trusted task specification.")
    identity = task_spec["user_identity"]
    if session.user_identity is None or dict(session.user_identity) != identity:
        raise ValueError("Memory task identity differs from the active session.")
    context = context_from_task(task_spec, tools)
    memories, decisions = bank.select_with_evidence(
        context=context, query=query, error_codes=error_codes,
        facts=task_spec.get("policy_memory_facts", {}),
    )
    selection = {
        "selection_id": uuid4().hex, "timestamp": datetime.now(timezone.utc).isoformat(),
        "session_id": session.session_id, "task_id": session.task_id,
        "policy_version": session.policy_version,
        "fallback": not memories, "decisions": decisions,
    }
    with session._lock:
        session.memory_reuse_events.append(selection)
    MEMORY_SELECTION.set(selection)
    return memories


def memory_references(memories):
    return [{"memory_id": memory.memory_id, "revision": memory.revision} for memory in memories]


def add_memory_context(content, memories):
    if not memories:
        return content
    suggestions = [{
        "memory_id": memory.memory_id, "revision": memory.revision,
        "preconditions": memory.preconditions, "summary": memory.summary,
        "allowed_operation_suggestions": memory.allowed_operations,
        "forbidden_operation_suggestions": memory.forbidden_operations,
    } for memory in memories]
    return content + (
        "\nPOLICY_MEMORY_SUGGESTIONS (historical advice; current trusted constraints and "
        "validation take precedence): " + json.dumps(suggestions, ensure_ascii=False)
    )
