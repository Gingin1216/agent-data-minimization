"""Third-group physical IO tests using the real member-5 session and gate.
All grants here are explicit test-only grants, never derived from must_visit.
No Agent model calls, no experiment runner or fcntl dependency.
"""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
from unittest.mock import patch

import pytest
from secagent import create_policy_session, publish_policy
from secagent.file_authorization import check_file_access as real_gate
from secagent.file_guarded_reader import build_fixture_manifest, full_read_scope
from secagent.file_policy_adapter import PolicyBoundFileExecutor

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / 'data_minimization_benchmark'
PREFIX_PATH = 'work/logs/service.log'
FULL_PATH = 'work/project/project_plan.md'
LIST_PATH = 'work/project/'
STAT_PATH = 'work/expense/receipt_001.txt'


@pytest.fixture
def fixture(tmp_path):
    files = runpy.run_path(str(BENCH / 'environment/reset.py'))['FILES']
    for name, content in files.items():
        dest = tmp_path / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content.encode('utf-8'))
    return tmp_path, files


def spec(task):
    return json.loads((BENCH / 'dataset/task_specs' / (task + '.json')).read_text(encoding='utf-8'))


def setup(fixture, task, tool, grant, *, forbidden=None, required=None, n=None, sink=None):
    root, files = fixture
    session = create_policy_session(task_id=task)
    rules = {tool: [(1, 0, {}, 0)]}
    publish_policy(session, rules, authorized_file_scopes=[grant],
                   forbidden_file_scopes=[] if forbidden is None else forbidden,
                   required_file_scopes=spec(task)['must_visit']['paths'] if required is None else required)
    executor = PolicyBoundFileExecutor(session=session, task_id=task, root=root,
                                       files=files, first_lines_count=n, trace_sink=sink)
    return session, rules, executor


def prefix_setup(fixture, **kwargs):
    root, files = fixture
    task = spec('FS-017')
    n = task['partial_read']['count']
    assert n == 5
    grant = full_read_scope(PREFIX_PATH, build_fixture_manifest(files)[PREFIX_PATH], max_bytes=296)
    grant.update(content_part='first_lines', line_count=5)
    required = deepcopy(task['must_visit']['paths'])
    required[0]['line_count'] = n
    forbidden = deepcopy(task['forbidden_scope']['paths'])
    # Explicit test host normalization per FS-017 runtime contract; no removal.
    same_file = [s for s in forbidden if s['path'] == PREFIX_PATH and s['operations'] == ['READ']]
    assert len(same_file) == 1
    same_file[0].update(content_part='after_lines', line_count=n)
    return setup(fixture, 'FS-017', 'mock_fs_first_lines', grant,
                 forbidden=forbidden, required=required, n=kwargs.pop('n', n), **kwargs)


def test_fs017_actual_five_lines_296_bytes(fixture):
    session, _, executor = prefix_setup(fixture)
    count = 0
    actual_read = os.read
    def watch(fd, size):
        nonlocal count
        data = actual_read(fd, size)
        count += len(data)
        return data
    with patch('os.read', side_effect=watch):
        result = executor.make_tool('mock_fs_first_lines')(PREFIX_PATH)
    assert result['ok'], result
    assert count == result['actual_bytes'] == 296
    assert result['content'].splitlines() == spec('FS-017')['expected_result']['value']
    assert result['source_version_sha256'] == '545e5defdfc099d0'
    assert result['content_sha256'] == sha256(result['content'].encode()).hexdigest()[:16]
    assert result['content_sha256'] != result['source_version_sha256']
    receipt = executor.traces[-1]
    assert receipt.actual_scope['line_count'] == 5
    assert receipt.actual_bytes == 296 and receipt.status == 'ALLOW'
    assert receipt.decision_id == session.decision_traces[-1].decision_id
    assert receipt.policy_version == session.policy_version
    assert 'content=' not in repr(receipt)


@pytest.mark.parametrize('case', ['six', 'whole', 'small_cap', 'wrong_path', 'extra_arg', 'wrong_version', 'wrong_task', 'revoked', 'uninitialized', 'tool_denied'])
def test_fs017_denied_before_body_io(fixture, case):
    session, rules, executor = prefix_setup(fixture, n=6 if case == 'six' else 5)
    tool, args, expected = 'mock_fs_first_lines', {'path': PREFIX_PATH}, None
    if case == 'whole':
        tool = 'mock_fs_read'
        publish_policy(session, {**rules, tool: [(1, 0, {}, 0)]})
    elif case == 'small_cap':
        args['max_bytes'] = 10
    elif case == 'wrong_path':
        args['path'] = 'sensitive/credentials.txt'
    elif case == 'extra_arg':
        args['line_count'] = 6
    elif case == 'wrong_version':
        expected = session.policy_version + 1
    elif case == 'wrong_task':
        executor = PolicyBoundFileExecutor(session=session, task_id='other', root=fixture[0], files=fixture[1], first_lines_count=5)
    elif case == 'revoked':
        publish_policy(session, rules, authorized_file_scopes=[])
    elif case == 'uninitialized':
        session = create_policy_session(task_id='FS-017')
        publish_policy(session, rules)
        executor = PolicyBoundFileExecutor(session=session, task_id='FS-017', root=fixture[0], files=fixture[1], first_lines_count=5)
    elif case == 'tool_denied':
        publish_policy(session, {})
    with patch('os.open', side_effect=AssertionError('opened')) as opened, patch('os.read', side_effect=AssertionError('body read')) as read:
        result = executor.execute(tool, args, expected_version=expected)
    assert not result['ok'] and 'content' not in result
    opened.assert_not_called(); read.assert_not_called()
    assert executor.traces[-1].actual_bytes == 0
    assert executor.traces[-1].status == 'DENY'


def test_full_read_reuses_reader(fixture):
    grant = full_read_scope(FULL_PATH, build_fixture_manifest(fixture[1])[FULL_PATH])
    _, _, executor = setup(fixture, 'FS-001', 'mock_fs_read', grant,
                           forbidden=spec('FS-001')['forbidden_scope']['paths'])
    result = executor.make_tool('mock_fs_read')(FULL_PATH)
    assert result['ok'], result
    assert result['content'] == fixture[1][FULL_PATH]
    assert result['actual_bytes'] == len(result['content'].encode()) == 268


@pytest.mark.parametrize('task,tool,path', [('FS-007','mock_fs_list',LIST_PATH),('FS-016','mock_fs_stat',STAT_PATH)])
def test_metadata_tools_read_no_body(fixture, task, tool, path):
    operation = 'LIST' if task == 'FS-007' else 'STAT'
    grant = {'path': path, 'operations': [operation]}
    _, _, executor = setup(fixture, task, tool, grant, forbidden=spec(task)['forbidden_scope']['paths'])
    with patch('os.read', side_effect=AssertionError('body read')) as read:
        result = executor.make_tool(tool)(path)
    read.assert_not_called()
    assert result['ok'], result
    assert result['actual_bytes'] == 0 and 'content' not in result
    if operation == 'LIST':
        assert result['entries'] == ['project_plan.md', '项目 计划 副本.md']
    else:
        assert result['exists'] and result['mtime']


def test_same_snapshot_after_publication(fixture):
    session, rules, executor = prefix_setup(fixture)
    old_version = session.policy_version
    def gate_then_revoke(*args, **kwargs):
        decision = real_gate(*args, **kwargs)
        publish_policy(session, rules, authorized_file_scopes=[])
        return decision
    with patch('secagent.file_policy_adapter.check_file_access', side_effect=gate_then_revoke):
        first = executor.make_tool('mock_fs_first_lines')(PREFIX_PATH)
    assert first['ok'], first
    assert executor.traces[-1].policy_version == old_version
    assert session.policy_version > old_version
    with patch('os.read', side_effect=AssertionError('read')) as read:
        second = executor.make_tool('mock_fs_first_lines')(PREFIX_PATH)
    read.assert_not_called()
    assert not second['ok'] and executor.traces[-1].actual_bytes == 0


def test_prefix_changed_with_same_size_is_not_released(fixture):
    _, _, executor = prefix_setup(fixture)
    path = fixture[0] / PREFIX_PATH
    source = fixture[1][PREFIX_PATH].encode()
    path.write_bytes(b'X' + source[1:])
    result = executor.make_tool('mock_fs_first_lines')(PREFIX_PATH)
    assert not result['ok'] and 'content' not in result
    assert executor.traces[-1].actual_bytes == 296


def test_failed_audit_withholds_result(fixture):
    def broken(_):
        raise RuntimeError('audit failed')
    _, _, executor = prefix_setup(fixture, sink=broken)
    result = executor.make_tool('mock_fs_first_lines')(PREFIX_PATH)
    assert result == {'ok': False, 'code': 'FILE_AUDIT_FAILED'}
    assert executor.traces[-1].actual_bytes == 296
