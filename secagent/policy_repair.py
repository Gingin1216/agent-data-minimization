"""Memory-assisted candidate repair, using the caller's normal model boundary."""

import json

from .policy_generator import add_memory_context, memory_references, select_policy_memories


def repair_security_policy(
    *, request_model, system_prompt, base_content, failed_candidate, feedback,
    session, tools, task_spec=None, memory_bank=None, temperature=0.2,
):
    """Return a model response and memory references for normal validation.

    This function generates a repair candidate. The existing generator retains
    responsibility for validation, approval, version checking and publication.
    """
    memories = select_policy_memories(
        memory_bank, task_spec, tools, session,
        query=session.user_query or "", error_codes=tuple(issue["code"] for issue in feedback),
    )
    prompt = add_memory_context(base_content, memories)
    prompt += "\nFAILED_CANDIDATE: " + json.dumps(failed_candidate, ensure_ascii=False)
    prompt += "\nVALIDATION_ERRORS: " + json.dumps(feedback, ensure_ascii=False)
    prompt += "\nReturn a corrected complete policy array."
    return request_model(system_prompt, prompt, temperature), memory_references(memories)
