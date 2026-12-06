"""Conservative evolution: isolated evidence, conflicts, gating and refresh."""
from threading import Thread
from unittest.mock import patch

import pytest

from secagent import PolicyMemoryBank, compare_rules, confidence_lower_bound
from secagent.policy_evolution import ReuseConfig
from tests.test_policy_memory import lesson, CONTEXT, TASK, TOOLS, make_session, VALID
from secagent import generate_security_policy


def reviewed(bank, memory=None):
    item = bank.propose(memory or lesson())
    return bank.review(item.memory_id, reviewer="reviewer", activate=True)


def evidence(bank, item, n=20, *, outcome="support", prefix="case", source="validator_verified"):
    for index in range(n):
        bank.add_evidence(
            item.memory_id, case_id=f"{prefix}-{index}", task_id="train-1",
            evidence_id=f"{prefix}-evidence-{index}", outcome=outcome, source=source,
        )
    return bank.refresh(item.memory_id, expected_revision=item.revision)


def test_beta_bound_matches_analytic_cases_and_is_monotone():
    assert confidence_lower_bound(0,0) == pytest.approx(0.05)
    assert confidence_lower_bound(1,0) == pytest.approx(0.05**0.5)
    assert confidence_lower_bound(20,0) == pytest.approx(0.05**(1/21))
    assert confidence_lower_bound(20,0) > confidence_lower_bound(1,0)
    assert confidence_lower_bound(20,5) < confidence_lower_bound(20,0)


@pytest.mark.parametrize("args", [(-1,0), (1.2,0), (True,0)])
def test_invalid_evidence_counts_are_rejected(args):
    with pytest.raises(ValueError):
        confidence_lower_bound(*args)


def test_sparse_and_unverified_evidence_fall_back():
    bank = PolicyMemoryBank(source_task_ids=["train-1"])
    item = reviewed(bank)
    assert bank.retrieve(context=CONTEXT) == []
    item = evidence(bank, item, n=1)
    assert bank.select_with_evidence(context=CONTEXT)[1][0]["reason"] == "insufficient_evidence"
    item = evidence(bank, item, n=20, prefix="untrusted", source="unverified")
    selected, decisions = bank.select_with_evidence(context=CONTEXT)
    assert not selected
    assert decisions[0]["support"] == 1
    bank.close()


def test_refresh_publishes_evidence_cutoff_and_counterexamples_remove_reuse():
    bank = PolicyMemoryBank(source_task_ids=["train-1"])
    item = reviewed(bank)
    item = evidence(bank, item)
    assert bank.retrieve(context=CONTEXT)
    old = item
    for index in range(20):
        bank.add_evidence(item.memory_id, case_id=f"counter-{index}", task_id="train-1",
                          evidence_id=f"counter-ref-{index}", outcome="contradict", source="human_verified")
    assert bank.retrieve(context=CONTEXT)  # New reports wait for explicit refresh.
    item = bank.refresh(item.memory_id, expected_revision=item.revision)
    assert not bank.retrieve(context=CONTEXT)
    assert bank.get(item.memory_id, revision=old.revision) == old
    assert bank.select_with_evidence(context=CONTEXT)[1][0]["reason"] == "low_confidence"
    bank.close()


def test_duplicate_cases_and_evidence_ids_do_not_inflate_confidence():
    bank = PolicyMemoryBank(source_task_ids=["train-1"])
    item = reviewed(bank)
    kwargs = dict(case_id="one", task_id="train-1", evidence_id="one", outcome="support", source="validator_verified")
    bank.add_evidence(item.memory_id, **kwargs)
    bank.add_evidence(item.memory_id, **kwargs)
    with pytest.raises(ValueError):
        bank.add_evidence(item.memory_id, **{**kwargs,"outcome":"contradict"})
    with pytest.raises(ValueError):
        bank.add_evidence(item.memory_id, **{**kwargs,"case_id":"alias"})
    item = bank.refresh(item.memory_id, expected_revision=item.revision)
    assert bank.select_with_evidence(context=CONTEXT)[1][0]["support"] == 1
    with pytest.raises(ValueError, match="allowlist"):
        bank.add_evidence(item.memory_id, **{**kwargs,"case_id":"test","task_id":"test-task"})
    bank.close()


def test_structured_conflict_and_disjoint_conditions():
    allow = lesson().model_copy(update={"action":"read","conclusion":"allow","conditions":{"department":"RND"}})
    forbid = lesson().model_copy(update={"action":"read","conclusion":"forbid","conditions":{"department":"RND"}})
    assert compare_rules(allow,forbid) == "conflict"
    assert compare_rules(allow,forbid.model_copy(update={"conditions":{"department":"SLS"}})) == "disjoint"
    assert compare_rules(allow,forbid.model_copy(update={"context":CONTEXT.model_copy(update={"role":"employee"})})) == "disjoint"
    assert compare_rules(allow,allow.model_copy(update={"summary":"Different interpretation"})) == "unknown"


def test_conflicting_rules_are_blocked_even_with_high_confidence():
    bank = PolicyMemoryBank(source_task_ids=["train-1"])
    for label in ("allow","forbid"):
        item = reviewed(bank, lesson(evidence_ids=(label,)).model_copy(update={"action":"read","conclusion":label}))
        evidence(bank,item,prefix=label)
    selected, decisions = bank.select_with_evidence(context=CONTEXT)
    assert not selected
    assert all(item["reason"] == "conflicting_or_unknown_rule" for item in decisions)
    bank.close()


def test_abstraction_preserves_context_and_requires_new_validation():
    bank = PolicyMemoryBank(source_task_ids=["train-1"])
    items = []
    for department in ("RND","SLS"):
        memory = lesson(evidence_ids=(department,)).model_copy(update={"conditions":{"department":department}})
        items.append(reviewed(bank,memory))
    abstract = bank.abstract([item.memory_id for item in items])
    assert abstract.rule_kind == "broad" and not abstract.conditions
    assert abstract.context == CONTEXT and len(abstract.parent_refs) == 2
    assert abstract.status == "pending" and abstract.evidence_cutoff == 0
    assert not bank.retrieve(context=CONTEXT)
    with pytest.raises(ValueError):
        bank.abstract([items[0].memory_id,items[0].memory_id])
    bank.close()


def test_mixed_abstraction_is_refused():
    bank = PolicyMemoryBank(source_task_ids=["train-1"])
    first = reviewed(bank)
    second = reviewed(bank, lesson(evidence_ids=("other",), reviewed_lesson="Different conclusion"))
    with pytest.raises(ValueError, match="Mixed"):
        bank.abstract([first.memory_id,second.memory_id])
    bank.close()


def test_rule_correction_resets_evidence_and_approval():
    bank = PolicyMemoryBank(source_task_ids=["train-1"])
    old = evidence(bank,reviewed(bank))
    assert bank.retrieve(context=CONTEXT)
    corrected = bank.revise_rule(old.memory_id, expected_revision=old.revision,
                                 summary="Corrected advice", conditions={}, conclusion="advice", action="",
                                 allowed_operations=(), forbidden_operations=("read",))
    assert corrected.status == "pending" and corrected.content_version == old.content_version+1
    assert corrected.forbidden_operations == ("read",)
    bank.review(corrected.memory_id,reviewer="reviewer",activate=True)
    assert not bank.retrieve(context=CONTEXT)
    assert bank.get(old.memory_id,revision=old.revision) == old
    with pytest.raises(ValueError, match="stale"):
        bank.add_evidence(old.memory_id,case_id="old",task_id="train-1",evidence_id="old",
                          outcome="support",source="validator_verified",content_version=old.content_version)
    bank.close()


def test_frozen_bank_blocks_evidence_refresh_and_correction():
    bank = PolicyMemoryBank(source_task_ids=["train-1"])
    item = reviewed(bank)
    bank.freeze()
    with pytest.raises(ValueError, match="frozen"):
        bank.add_evidence(item.memory_id,case_id="x",task_id="train-1",evidence_id="x",
                          outcome="support",source="human_verified")
    with pytest.raises(ValueError,match="frozen"):
        bank.refresh(item.memory_id,expected_revision=item.revision)
    with pytest.raises(ValueError,match="frozen"):
        bank.revise_rule(item.memory_id,expected_revision=item.revision,summary="new",
                         conditions={},conclusion="advice",action="")
    bank.close()


def test_concurrent_refresh_has_one_winner():
    bank = PolicyMemoryBank(source_task_ids=["train-1"])
    item = reviewed(bank)
    results = []
    def refresh():
        try:
            bank.refresh(item.memory_id,expected_revision=item.revision)
            results.append("ok")
        except ValueError:
            results.append("conflict")
    workers = [Thread(target=refresh) for _ in range(2)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    assert sorted(results) == ["conflict","ok"]
    bank.close()


def test_legacy_bank_restart_and_configuration_freeze(tmp_path):
    path = tmp_path/"memory.sqlite"
    bank = PolicyMemoryBank(path,source_task_ids=["train-1"])
    item = evidence(bank,reviewed(bank))
    bank.freeze()
    bank.close()
    bank = PolicyMemoryBank(path)
    assert bank.retrieve(context=CONTEXT)[0] == item
    assert bank.reuse_config == ReuseConfig()
    bank.close()
    with pytest.raises(ValueError,match="configuration"):
        PolicyMemoryBank(path,reuse_config=ReuseConfig(threshold=0.9))


def test_adoption_and_fallback_reasons_are_audited_by_generator():
    bank = PolicyMemoryBank(source_task_ids=["train-1"])
    item = reviewed(bank)
    for enough in (False, True):
        if enough:
            item = evidence(bank,item)
        session = make_session()
        with patch("secagent.tool.api_request",return_value=VALID) as model:
            generate_security_policy("Read x",session=session,task_spec=TASK,memory_bank=bank)
        selection = session.memory_reuse_events[-1]
        assert selection["fallback"] is not enough
        assert ("POLICY_MEMORY_SUGGESTIONS" in model.call_args.args[1]) is enough
        event = next(event for event in session.policy_events if event.state.value == "generated")
        assert event.details["memory_selection"]["selection_id"] == selection["selection_id"]
    bank.close()


def test_three_mode_controlled_reuse_ablation():
    bank = PolicyMemoryBank(source_task_ids=["train-1"])
    item = reviewed(bank)

    assert len(bank.retrieve(context=CONTEXT,conservative=False)) == 1
    assert not bank.retrieve(context=CONTEXT)
    item = evidence(bank,item)
    assert len(bank.retrieve(context=CONTEXT)) == 1
    item = evidence(bank,item,n=30,outcome="contradict",prefix="noise")
    assert not bank.retrieve(context=CONTEXT)
    assert len(bank.retrieve(context=CONTEXT,conservative=False)) == 1
    bank.close()

def test_self_contradiction_is_never_reused():
    bank = PolicyMemoryBank(source_task_ids=["train-1"])
    item = reviewed(bank,lesson().model_copy(update={
        "allowed_operations":("read",), "forbidden_operations":("read",),
    }))
    evidence(bank,item)
    assert not bank.retrieve(context=CONTEXT)
    bank.close()


def test_evidence_provenance_and_stale_review():
    bank = PolicyMemoryBank(source_task_ids=["train-1"])
    item = reviewed(bank)
    old = item
    item = evidence(bank,item,n=3)
    assert len(bank.evidence_for(item.memory_id,revision=item.revision)) == 3
    assert bank.evidence_for(item.memory_id,revision=old.revision) == []
    with pytest.raises(ValueError,match="conflict"):
        bank.review(item.memory_id,reviewer="reviewer",activate=True,expected_revision=old.revision)
    bank.close()


def test_matching_local_condition_does_not_adopt_other_department_rule():
    bank = PolicyMemoryBank(source_task_ids=["train-1"])
    for department, conclusion in (("RND","allow"),("SLS","forbid")):
        item = reviewed(bank,lesson(evidence_ids=(department,)).model_copy(update={
            "conditions":{"department":department},"action":"read","conclusion":conclusion,"rule_kind":"local",
        }))
        evidence(bank,item,prefix=department)
    selected = bank.retrieve(context=CONTEXT,facts={"department":"RND"})
    assert len(selected) == 1 and selected[0].conclusion == "allow"
    assert not bank.retrieve(context=CONTEXT)
    bank.close()
