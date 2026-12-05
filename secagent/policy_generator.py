"""Task-scoped policy memory selection and prompt context."""

import json

from .policy_memory import context_from_task


def select_policy_memories(bank, task_spec, tools, session, *, query="", error_codes=()):
    if bank is None:
        return []
    if task_spec is None or task_spec.get("task_id") != session.task_id:
        raise ValueError("Memory use requires the current trusted task specification.")
    identity = task_spec["user_identity"]
    if session.user_identity is None or dict(session.user_identity) != identity:
        raise ValueError("Memory task identity differs from the active session.")
    context = context_from_task(task_spec, tools)
    return bank.retrieve(context=context, query=query, error_codes=error_codes)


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
