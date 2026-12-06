"""Lifecycle safety and reconstructable policy audit regression."""
import json
from threading import Barrier, Event, Thread
from unittest.mock import patch

import pytest

from secagent import PolicySession, generate_security_policy, generate_update_security_policy
from secagent import update_available_tools, update_security_policy, get_authorization_snapshot
from secagent.policy_audit import PolicyState as S, export_policy_audit
from secagent.policy_record import PolicyVersionConflict, publish_policy


CANDIDATE = '[{"name":"read","args":{"key":{"enum":["x"]}}}]'


def session_with_tools():
    session = PolicySession()
    update_available_tools([{"name": "read", "description": "", "args": {"key": {"type": "string"}}}], session=session)
    return session


def test_successful_lifecycle_export_reconstructs_update(tmp_path):
    session = session_with_tools()
    with patch("secagent.tool.api_request", return_value=CANDIDATE):
        generate_security_policy("Read x", session=session)
    original = get_authorization_snapshot(session)
    with patch("secagent.tool.api_request", side_effect=["Yes", CANDIDATE]):
        generate_update_security_policy([], "Still need x", False, session=session)
    candidate = session.records[-1].candidate_id
    events = [event for event in session.policy_events if event.candidate_id == candidate]
    assert [event.state for event in events] == [S.GENERATED, S.VALIDATING, S.VALIDATED, S.APPROVED, S.PUBLISHED]
    assert session.policy_events[-1].state == S.SUPERSEDED
    path = tmp_path / "audit.jsonl"
    export_policy_audit(session, path)
    exported = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    published = [event for event in exported if event["candidate_id"] == candidate][-1]
    assert published["details"]["before"]["rules"] == json.loads(json.dumps(original.effective_rules))
    assert published["details"]["after"]["rules"] == json.loads(json.dumps(session.security_policy))
    assert published["base_version"] == original.policy_version
    assert published["policy_version"] == session.policy_version


@pytest.mark.parametrize("response", ["{broken", "null", "{}", '[{"name":"read"}]'])
def test_model_output_failure_preserves_snapshot(response):
    session = session_with_tools()
    before = get_authorization_snapshot(session)
    with patch("secagent.tool.api_request", return_value=response):
        with pytest.raises(ValueError):
            generate_security_policy("Read x", session=session)
    assert get_authorization_snapshot(session) == before
    assert session.policy_events[-1].state == S.REJECTED


@pytest.mark.parametrize("target", ["secagent.tool.api_request", "secagent.tool.validate_policy_types"])
def test_unavailable_model_or_validator_never_publishes(target):
    session = session_with_tools()
    with patch("secagent.tool.api_request", return_value=CANDIDATE):
        with patch(target, side_effect=RuntimeError("Unavailable")):
            with pytest.raises(RuntimeError):
                generate_security_policy("Read x", session=session)
    assert session.policy_version == 0
    assert session.policy_events[-1].state == S.REJECTED


@pytest.mark.parametrize("decision", [True, False])
def test_manual_approval_records_actor_and_decision(decision):
    session = session_with_tools()
    with patch("secagent.tool.api_request", return_value=CANDIDATE):
        generate_security_policy(
            "Read x", True, session=session, approver=lambda _: decision,
            approval_actor="reviewer-5",
        )
    assert session.policy_version == int(decision)
    assert any(event.details.get("actor") == "reviewer-5" for event in session.policy_events)
    assert any(event.state == S.PENDING_APPROVAL for event in session.policy_events)


def test_approval_timeout_late_answer_cannot_publish():
    session = session_with_tools()
    release = Event()
    def approve(_):
        release.wait(2)
        return True
    try:
        with patch("secagent.tool.api_request", return_value=CANDIDATE):
            generate_security_policy("Read x", True, session=session, approver=approve, approval_timeout=0.01)
        assert session.policy_events[-1].state == S.EXPIRED
        assert session.policy_version == 0
    finally:
        release.set()
    assert session.security_policy is None


def test_approval_eof_is_rejected():
    session = session_with_tools()
    with patch("secagent.tool.api_request", return_value=CANDIDATE), patch("builtins.input", side_effect=EOFError):
        generate_security_policy("Read x", True, session=session)
    assert session.policy_version == 0
    assert session.policy_events[-1].state == S.REJECTED


def test_concurrent_candidates_publish_only_one_version():
    session = session_with_tools()
    barrier = Barrier(2)
    errors = []
    def response(*_):
        barrier.wait(timeout=3)
        return CANDIDATE
    def generate():
        try:
            generate_security_policy("Read x", session=session)
        except PolicyVersionConflict:
            errors.append("conflict")
    with patch("secagent.tool.api_request", side_effect=response):
        workers = [Thread(target=generate) for _ in range(2)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(5)
        assert not any(worker.is_alive() for worker in workers)
    assert session.policy_version == 1
    assert errors == ["conflict"]
    assert sum(event.state == S.PUBLISHED for event in session.policy_events) == 1
    assert sum(event.state == S.REJECTED for event in session.policy_events) == 1


def test_model_publish_requires_validated_ticket():
    session = session_with_tools()
    with pytest.raises(ValueError, match="ticket"):
        publish_policy(session, {}, candidate=[{"name":"read","args":{}}])
    assert session.policy_version == 0


def test_reset_discards_prior_version_and_sessions_do_not_mix():
    first, second = session_with_tools(), session_with_tools()
    with patch("secagent.tool.api_request", return_value=CANDIDATE):
        generate_security_policy("Read x", session=first)
    update_security_policy(None, session=first)
    assert first.policy_events[-1].state == S.DISCARDED
    assert second.policy_events == []

def test_subset_verifier_unavailable_keeps_current_version():
    session = session_with_tools()
    with patch("secagent.tool.api_request", return_value=CANDIDATE):
        generate_security_policy("Read x", session=session)
    before = get_authorization_snapshot(session)
    with patch("secagent.tool.api_request", side_effect=["Yes", CANDIDATE]):
        with patch("secagent.tool.security_policy_subset_check", side_effect=RuntimeError("SMT unavailable")):
            with pytest.raises(RuntimeError):
                generate_update_security_policy([], "x", False, session=session)
    assert get_authorization_snapshot(session) == before
    assert session.policy_events[-1].state == S.REJECTED


def test_modified_candidate_cannot_reuse_approval_ticket():
    from secagent.policy_audit import begin_candidate, append_policy_event
    session = session_with_tools()
    candidate = json.loads(CANDIDATE)
    ticket = begin_candidate(session, candidate, 0, "initial_generation")
    append_policy_event(session, ticket, 0, S.VALIDATED, "initial_generation", candidate=candidate)
    append_policy_event(session, ticket, 0, S.APPROVED, "initial_generation", mode="automatic")
    altered = [{"name": "read", "args": {}}]
    with pytest.raises(ValueError, match="differs"):
        publish_policy(session, {"read": [(100, 0, {}, 0)]}, expected_version=0,
                       candidate=altered, candidate_id=ticket)
    assert session.policy_version == 0


def test_approval_during_update_cannot_override_new_version():
    session = session_with_tools()
    with patch("secagent.tool.api_request", return_value=CANDIDATE):
        generate_security_policy("Read x", session=session)
    def approve(_):
        update_security_policy({}, session=session)
        return True
    with patch("secagent.tool.api_request", side_effect=["Yes", CANDIDATE]):
        with pytest.raises(PolicyVersionConflict):
            generate_update_security_policy([], "x", True, session=session, approver=approve)
    assert session.security_policy == {}
    assert session.policy_events[-1].state == S.REJECTED
