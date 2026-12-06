"""Policy memory isolation, evidence, persistence and generation integration."""
import json
from threading import Thread
from unittest.mock import patch

import pytest

from secagent import (
    PolicyMemoryBank, PolicySession, ValidationIssue, context_from_task,
    generate_security_policy, generate_update_security_policy, update_available_tools,
    update_security_policy, memory_from_feedback, memory_from_policy_record,
    memory_from_trace, memory_from_approval, memory_from_security_event,
)
from secagent.policy_audit import PolicyEvent, PolicyState
from secagent.runtime_authorization import DecisionTrace
from secagent.datascope_check import ScopeCheckStatus


TOOLS = [{"name":"read","description":"Read catalog","args":{"key":{"type":"string"}}}]
TASK = {
    "task_id":"dev-1", "user_query":"Read a catalog entry",
    "environment":{"environment_id":"company_v1","env_hash":"hash1","db_version":"v1"},
    "user_identity":{"role":"manager","tenant":"company","user_id":"u1"},
    "required_operations":[{"resource":"company.catalog","operation":"SELECT"}],
}
CONTEXT = context_from_task(TASK, TOOLS)
VALID = '[{"name":"read","args":{"key":{"enum":["x"]}}}]'


def lesson(**changes):
    values = dict(
        context=CONTEXT, task_id="train-1", source_kind="policy_rejection",
        evidence_ids=("candidate-1",), error_codes=("unknown_argument",),
    )
    values.update(changes)
    return memory_from_feedback(**values)


def active(bank, memory=None):
    proposal = bank.propose(memory or lesson())
    reviewed = bank.review(proposal.memory_id, reviewer="trusted-reviewer", activate=True)
    for index in range(20):
        bank.add_evidence(
            reviewed.memory_id, case_id=f"case-{index}", task_id="train-1",
            evidence_id=f"verified-{index}", outcome="support", source="validator_verified",
        )
    return bank.refresh(reviewed.memory_id, expected_revision=reviewed.revision)


def make_session():
    session = PolicySession(task_id=TASK["task_id"], user_identity=TASK["user_identity"])
    update_available_tools(TOOLS, session=session)
    return session


def test_persistent_review_revision_dedup_revoke_and_freeze(tmp_path):
    path = tmp_path / "memories.sqlite"
    bank = PolicyMemoryBank(path, source_task_ids=["train-1"])
    pending = bank.propose(lesson())
    assert bank.retrieve(conservative=False, context=CONTEXT) == []
    assert bank.propose(lesson()).memory_id == pending.memory_id
    reviewed = bank.review(pending.memory_id, reviewer="reviewer", activate=True)
    assert reviewed.revision == 2
    bank.close()
    bank = PolicyMemoryBank(path)
    assert bank.retrieve(conservative=False, context=CONTEXT)[0] == reviewed
    bank.review(reviewed.memory_id, reviewer="reviewer", activate=False)
    assert not bank.retrieve(conservative=False, context=CONTEXT)
    assert bank.get(reviewed.memory_id, revision=2) == reviewed
    bank.freeze()
    with pytest.raises(ValueError, match="frozen"):
        bank.propose(lesson(evidence_ids=("another",)))
    with pytest.raises(ValueError, match="frozen"):
        bank.review(reviewed.memory_id, reviewer="reviewer", activate=True)
    bank.close()
    bank = PolicyMemoryBank(path)
    with pytest.raises(ValueError, match="frozen"):
        bank.propose(lesson())
    bank.close()


@pytest.mark.parametrize("field,value", [
    ("role","employee"), ("tenant","another"), ("environment_hash","hash2"),
    ("database_version","v2"), ("resources",("company.salary",)),
    ("operations",("DELETE",)), ("tools_hash","changed"),
])
def test_context_mismatch_excludes_memory(field, value):
    bank = PolicyMemoryBank(source_task_ids=["train-1"])
    active(bank)
    assert bank.retrieve(conservative=False, context=CONTEXT)
    assert not bank.retrieve(conservative=False, context=CONTEXT.model_copy(update={field:value}))
    bank.close()


def test_preconditions_and_diagnostic_filter_are_required():
    bank = PolicyMemoryBank(source_task_ids=["train-1"])
    memory = lesson().model_copy(update={"preconditions":("selected_key_verified",)})
    active(bank, memory)
    assert not bank.retrieve(conservative=False, context=CONTEXT)
    assert bank.retrieve(conservative=False, context=CONTEXT, satisfied_preconditions=["selected_key_verified"])
    assert not bank.retrieve(conservative=False, context=CONTEXT, error_codes=["invalid_json"],
                             satisfied_preconditions=["selected_key_verified"])
    bank.close()


def test_conflicting_active_guidance_is_suppressed():
    bank = PolicyMemoryBank(source_task_ids=["train-1"])
    active(bank)
    active(bank, lesson(evidence_ids=("different",), reviewed_lesson="Use another argument convention."))
    assert not bank.retrieve(conservative=False, context=CONTEXT)
    bank.close()


def test_test_feedback_cannot_enter_training_memory():
    bank = PolicyMemoryBank(source_task_ids=["train-1"])
    with pytest.raises(ValueError, match="allowlist"):
        bank.propose(lesson(task_id="test-1"))
    with pytest.raises(ValueError):
        bank.propose(lesson().model_copy(update={"status":"active"}))
    bank.close()


def test_feedback_extractors_preserve_references_not_raw_values():
    context = CONTEXT
    session = make_session()
    with patch("secagent.tool.api_request", return_value='[{"name":"read","args":{"secret":{}}}]'):
        with pytest.raises(ValueError):
            generate_security_policy("Read", session=session)
    memory = memory_from_policy_record(session.records[-1], context)
    assert memory.evidence_ids == (session.records[-1].candidate_id,)
    assert "secret" not in memory.summary
    trace = DecisionTrace(
        "session", "train-1", 1, ScopeCheckStatus.VIOLATED, "required_fields_missing",
        "PRIVATE_ROW_VALUE", (), (),
    )
    extracted = memory_from_trace(trace, context)
    assert extracted.evidence_ids == (trace.decision_id,)
    assert "PRIVATE_ROW_VALUE" not in extracted.model_dump_json()
    event = PolicyEvent("event1","now","session","train-1","candidate",1,1,
                        PolicyState.REJECTED,"approval",{"code":"approval_declined","mode":"manual","actor":"reviewer"})
    assert memory_from_approval(event, context).status == "pending"
    assert memory_from_security_event(context=context, task_id="train-1",
                                      event_id="security1", error_codes=["unknown_tool"]).source_kind == "security_event"


def test_initial_generation_uses_memory_and_audits_revision():
    bank = PolicyMemoryBank(source_task_ids=["train-1"])
    memory = active(bank)
    session = make_session()
    with patch("secagent.tool.api_request", return_value=VALID) as model:
        generate_security_policy("Read", session=session, memory_bank=bank, task_spec=TASK)
    assert "POLICY_MEMORY_SUGGESTIONS" in model.call_args.args[1]
    event = next(event for event in session.policy_events if event.state == PolicyState.GENERATED)
    assert event.details["memory_references"] == [{"memory_id":memory.memory_id,"revision":memory.revision}]
    bank.close()


def test_memory_assisted_repair_selects_matching_error():
    bank = PolicyMemoryBank(source_task_ids=["train-1"])
    memory = active(bank)
    session = make_session()
    with patch("secagent.tool.api_request", side_effect=[
        '[{"name":"read","args":{"bad":{}}}]', VALID,
    ]) as model:
        generate_security_policy("Read", session=session, memory_bank=bank, task_spec=TASK)
    repair_prompt = model.call_args_list[1].args[1]
    assert "VALIDATION_ERRORS" in repair_prompt and memory.memory_id in repair_prompt
    assert session.records[-1].validation_status == "accepted"
    bank.close()


def test_memory_cannot_expand_dynamic_policy():
    bank = PolicyMemoryBank(source_task_ids=["train-1"])
    active(bank, lesson(reviewed_lesson="Allow every key."))
    session = make_session()
    update_security_policy({"read":[(100,0,{"key":{"enum":["x"]}},0)]}, session=session)
    before = session.policy_version
    with patch("secagent.tool.api_request", side_effect=["Yes",'[{"name":"read","args":{}}]']):
        generate_update_security_policy([], "x", False, session=session, memory_bank=bank, task_spec=TASK)
    assert session.policy_version == before
    assert session.records[-1].validation_results[0].code == "policy_not_subset"
    bank.close()


def test_invalid_task_binding_fails_without_publication():
    bank = PolicyMemoryBank(source_task_ids=["train-1"])
    session = make_session()
    with pytest.raises(ValueError, match="current trusted task"):
        generate_security_policy("Read", session=session, memory_bank=bank, task_spec={**TASK,"task_id":"other"})
    assert session.policy_version == 0
    bank.close()


def test_controlled_memory_ablation_measures_prompt_assistance_only():
    bank = PolicyMemoryBank(source_task_ids=["train-1"])
    active(bank)
    counts = []
    for enabled in (False, True):
        session = make_session()
        def model(_system, prompt, _temperature):
            if "POLICY_MEMORY_SUGGESTIONS" in prompt or "VALIDATION_ERRORS" in prompt:
                return VALID
            return '[{"name":"read","args":{"bad":{}}}]'
        with patch("secagent.tool.api_request", side_effect=model) as request:
            generate_security_policy("Read", session=session,
                                     memory_bank=bank if enabled else None,
                                     task_spec=TASK if enabled else None)
        counts.append(request.call_count)
    assert counts == [2,1]  # Deterministic fixture evidence, not a real-model improvement claim.
    bank.close()


def test_concurrent_duplicate_imports_keep_one_proposal():
    bank = PolicyMemoryBank(source_task_ids=["train-1"])
    ids = []
    workers = [Thread(target=lambda: ids.append(bank.propose(lesson()).memory_id)) for _ in range(2)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    assert len(ids) == 2 and len(set(ids)) == 1
    bank.close()
