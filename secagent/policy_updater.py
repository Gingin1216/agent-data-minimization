"""Memory context for dynamic policy candidates; current permissions still bound updates."""

from .policy_generator import add_memory_context, memory_references, select_policy_memories


def prepare_update_context(content, *, memory_bank, task_spec, tools, session):
    memories = select_policy_memories(
        memory_bank, task_spec, tools, session, query=session.user_query or "",
    )
    return add_memory_context(content, memories), memory_references(memories)
