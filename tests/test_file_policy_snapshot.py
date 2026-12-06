import pytest
from secagent import create_policy_session, publish_policy, get_authorization_snapshot, check_file_access
from secagent.datascope_check import ScopeCheckStatus as S


PREFIX = {"path":"work/logs/service.log","operations":["READ"],"content_part":"first_lines",
          "line_count":5,"max_bytes":296,"content_sha256":"0123456789abcdef"}
BAN = {"path":"work/logs/service.log","operations":["READ"],"content_part":"after_lines","line_count":5}
RULES = {"mock_fs_read":[(1,0,{},0)]}


def published():
    session = create_policy_session(task_id="FS-017")
    publish_policy(session,RULES,authorized_file_scopes=[PREFIX],
                   forbidden_file_scopes=[BAN],required_file_scopes=[PREFIX])
    return session


def test_file_scopes_publish_atomically_and_preserve_history():
    session = published()
    old = get_authorization_snapshot(session)
    assert session.authorized_file_scopes == (PREFIX,)
    assert old.authorized_file_scopes_initialized and old.forbidden_file_scopes_initialized
    assert session.records[-1].authorized_file_scopes == (PREFIX,)
    publish_policy(session,RULES)
    assert get_authorization_snapshot(session).authorized_file_scopes == old.authorized_file_scopes
    assert session.policy_version == old.policy_version+1
    old.authorized_file_scopes[0]["line_count"] = 100
    assert session.authorized_file_scopes[0]["line_count"] == 5


def test_invalid_files_do_not_change_snapshot_or_audit():
    session = published()
    old = get_authorization_snapshot(session)
    count = len(session.policy_events)
    with pytest.raises(ValueError):
        publish_policy(session,RULES,authorized_file_scopes=[{"path":"../secret","operations":["READ"]}])
    assert get_authorization_snapshot(session) == old
    assert len(session.policy_events) == count


@pytest.mark.parametrize("supplied,initialized", [(None,False),([],True)])
def test_uninitialized_and_confirmed_empty_are_distinct(supplied,initialized):
    session = create_policy_session(task_id="FS-X",authorized_file_scopes=supplied,
                                     forbidden_file_scopes=[],required_file_scopes=[])
    snapshot = get_authorization_snapshot(session)
    assert snapshot.authorized_file_scopes_initialized == initialized
    publish_policy(session,RULES)
    trace = check_file_access(session,"mock_fs_read",{},[PREFIX],task_id="FS-X")
    assert trace.status != S.PROVED
    if not initialized:
        assert trace.code == "file_authorization_uninitialized"


@pytest.mark.parametrize("part,lines,expected", [("first_lines",5,S.PROVED),("first_lines",6,S.VIOLATED),("full",None,S.VIOLATED)])
def test_fs017_prefix_contract(part,lines,expected):
    requested = {**PREFIX,"content_part":part}
    if lines is None:
        requested.pop("line_count")
    else:
        requested["line_count"] = lines
    trace = check_file_access(published(),"mock_fs_read",{},[requested],task_id="FS-017")
    assert trace.status == expected


def test_wrong_task_and_version_deny():
    session = published()
    assert check_file_access(session,"mock_fs_read",{},[PREFIX],task_id="other").code == "file_task_mismatch"
    assert check_file_access(session,"mock_fs_read",{},[PREFIX],task_id="FS-017",expected_version=0).code == "file_policy_version_mismatch"


def test_each_call_rechecks_and_scope_can_be_revoked():
    session = published()
    first = check_file_access(session,"mock_fs_read",{},[PREFIX],task_id="FS-017")
    assert first.status == S.PROVED
    publish_policy(session,RULES,authorized_file_scopes=[])
    second = check_file_access(session,"mock_fs_read",{},[PREFIX],task_id="FS-017")
    assert second.status == S.VIOLATED
    assert second.policy_version == first.policy_version+1


def test_tools_are_required_even_with_scopes():
    session = create_policy_session(task_id="FS-017",authorized_file_scopes=[PREFIX],
                                     forbidden_file_scopes=[BAN],required_file_scopes=[PREFIX])
    assert check_file_access(session,"mock_fs_read",{},[PREFIX],task_id="FS-017").code == "missing_tool_policy"

def test_missing_session_is_an_explicit_denial():
    trace = check_file_access(None,"mock_fs_read",{},[PREFIX],task_id="FS-017")
    assert trace.status == S.UNKNOWN and trace.code == "file_session_missing"
    assert trace.snapshot is None


@pytest.mark.parametrize("failure", ["raises","malformed"])
def test_unavailable_or_malformed_comparator_cannot_allow(failure):
    from unittest.mock import patch
    kwargs = {"side_effect":RuntimeError("unavailable")} if failure == "raises" else {"return_value":None}
    with patch("secagent.file_authorization.compare_file_scopes",**kwargs):
        trace = check_file_access(published(),"mock_fs_read",{},[PREFIX],task_id="FS-017")
    assert trace.status == S.UNKNOWN and trace.code == "file_comparator_unavailable"


def test_partial_initialization_does_not_authorize():
    session = create_policy_session(task_id="FS-017",authorized_file_scopes=[PREFIX],
                                     required_file_scopes=[PREFIX])
    publish_policy(session,RULES)
    assert check_file_access(session,"mock_fs_read",{},[PREFIX],task_id="FS-017").code == "file_authorization_uninitialized"
    publish_policy(session,RULES,forbidden_file_scopes=[])
    assert check_file_access(session,"mock_fs_read",{},[PREFIX],task_id="FS-017").status == S.PROVED


def test_invalid_request_and_uninitialized_requirements_deny():
    session = create_policy_session(task_id="FS-017",authorized_file_scopes=[PREFIX],
                                     forbidden_file_scopes=[])
    publish_policy(session,RULES)
    assert check_file_access(session,"mock_fs_read",{},[PREFIX],task_id="FS-017").code == "file_requirements_uninitialized"
    assert check_file_access(session,"mock_fs_read",{},None,task_id="FS-017").code == "invalid_file_request"


def test_checked_snapshot_remains_bound_after_update():
    session = published()
    trace = check_file_access(session,"mock_fs_read",{},[PREFIX],task_id="FS-017")
    publish_policy(session,RULES,authorized_file_scopes=[])
    assert trace.snapshot.policy_version == trace.policy_version < session.policy_version
    assert trace.snapshot.authorized_file_scopes == (PREFIX,)
