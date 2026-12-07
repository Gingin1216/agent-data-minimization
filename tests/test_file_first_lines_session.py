import json
import os
from pathlib import Path
import runpy
from unittest.mock import patch
from hashlib import sha256

import pytest
from secagent import create_policy_session, publish_policy, get_authorization_snapshot
from secagent.file_acl import load_file_acl, publish_file_acl
from secagent.file_guarded_reader import GuardedFileReader, build_fixture_manifest
from secagent.session_file_reader import SessionFileReader, make_session_mock_fs_first_lines

ROOT = Path(__file__).resolve().parents[1]
ACL = ROOT / 'data_minimization_benchmark/environment/file_acl.json'
LOG = 'work/logs/service.log'


@pytest.fixture
def ready(tmp_path):
    files = runpy.run_path(str(ROOT / 'data_minimization_benchmark/environment/reset.py'))['FILES']
    task = json.loads((ROOT / 'data_minimization_benchmark/dataset/task_specs/FS-017.json').read_text(encoding='utf-8'))
    session = create_policy_session(task_id='FS-017', user_identity=task['user_identity'])
    manifest = build_fixture_manifest(files)
    # Test publication semantics with an explicit test-only released ACL. The
    # team's checked-in ACL may legitimately remain draft pending sign-off.
    acl_fixture = json.loads(ACL.read_text(encoding='utf-8-sig'))
    acl_fixture.update(status='published', published=True, acl_version='1.1.0')
    test_acl = tmp_path / 'published-test-acl.json'
    test_acl.write_text(json.dumps(acl_fixture), encoding='utf-8')
    snap = publish_file_acl(session, test_acl, task_spec=task, environment=task['environment'], manifest=manifest,
        rules={'mock_fs_first_lines': [(1, 0, {}, 0)], 'mock_fs_read': [(1, 0, {}, 0)]},
        partial_read_limits={LOG: 5})
    target = tmp_path / LOG
    target.parent.mkdir(parents=True)
    target.write_bytes(files[LOG].encode())
    reader = SessionFileReader(root=tmp_path, manifest=manifest, session=session, prefix_sources={LOG: files[LOG]})
    return reader, session, snap, target, files


def test_formal_acl_and_chain_status_separate(ready):
    reader, session, snap, target, files = ready
    meta = snap.file_authorization_metadata
    assert meta['acl_version'] == '1.1.0' and meta['acl_published'] is True
    assert meta['fs_version'] == 'mock_fs@v1'
    assert meta['mode'] == 'guarded-experimental' and meta['execution_chain_accepted'] is False


def test_exact_five_lines_296_bytes_no_sixth_byte_read(ready):
    reader, session, snap, target, files = ready
    raw_read = os.read
    observed = []
    def counted(fd, size):
        data = raw_read(fd, size)
        observed.append(data)
        return data
    with patch('secagent.file_guarded_reader.os.read', side_effect=counted):
        result = reader.first_lines(LOG, task_id='FS-017')
    assert result.result.ok and result.result.actual_lines == 5 and result.result.actual_bytes == 296
    actual = b''.join(observed)
    assert len(actual) == 296 and actual.count(b'\n') == 5
    assert all(len(chunk) == 1 for chunk in observed)
    payload = result.to_agent_payload()
    assert payload['prefix_sha256'] == sha256(actual).hexdigest()
    assert payload['content_sha256'] == reader.manifest[LOG].content_sha256
    assert payload['policy_version'] == snap.policy_version
    assert session.file_grant_events[-1]['actual_returned_scope']['actual_bytes'] == 296


@pytest.mark.parametrize('failure', ['whole', 'task', 'version', 'missing_prefix', 'revoked', 'forbidden'])
def test_rejections_read_zero_body(ready, failure):
    reader, session, snap, target, files = ready
    if failure == 'missing_prefix': reader.prefixes.clear()
    if failure == 'revoked': publish_policy(session, snap.effective_rules, authorized_file_scopes=[])
    if failure == 'forbidden':
        publish_policy(session, snap.effective_rules, forbidden_file_scopes=[{'path': LOG, 'operations': ['READ']}])
    with patch.object(GuardedFileReader, '_read_checked_file') as io:
        if failure == 'whole': result = reader.read(LOG, task_id='FS-017')
        elif failure == 'task': result = reader.first_lines(LOG, task_id='other')
        elif failure == 'version': result = reader.first_lines(LOG, task_id='FS-017', expected_version=999)
        else: result = reader.first_lines(LOG, task_id='FS-017')
        assert not result.result.ok
        io.assert_not_called()


def test_agent_cannot_choose_line_count(ready):
    reader = ready[0]
    tool = make_session_mock_fs_first_lines(reader, task_id='FS-017')
    with pytest.raises(TypeError): tool(LOG, line_count=6)


def test_changed_prefix_is_not_released(ready):
    reader, session, snap, target, files = ready
    content = target.read_bytes()
    target.write_bytes(b'X' + content[1:])
    result = reader.first_lines(LOG, task_id='FS-017')
    assert not result.result.ok and result.result.content is None


def test_untrusted_prefix_source_rejected(ready):
    reader, session, snap, target, files = ready
    with pytest.raises(ValueError):
        SessionFileReader(root=reader.root, manifest=reader.manifest, session=session, prefix_sources={LOG: 'wrong source'})


def test_partial_old_snapshot_retained_during_new_publication(ready):
    reader, session, snap, target, files = ready
    original = GuardedFileReader.read_first_lines
    def update_before_io(bound, *args, **kwargs):
        publish_policy(session, snap.effective_rules, authorized_file_scopes=[])
        return original(bound, *args, **kwargs)
    with patch.object(GuardedFileReader, 'read_first_lines', update_before_io):
        result = reader.first_lines(LOG, task_id='FS-017')
    assert result.result.ok and result.decision.policy_version == snap.policy_version
    assert session.policy_version == snap.policy_version + 1
    assert not reader.first_lines(LOG, task_id='FS-017').result.ok
