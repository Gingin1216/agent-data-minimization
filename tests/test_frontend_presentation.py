import importlib
import json
from pathlib import Path
import shutil
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def demo(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'progent-defense-demo'))
    engine_module = importlib.import_module('demo_engine')
    library_module = importlib.import_module('task_library')
    server = importlib.import_module('app')
    engine = engine_module.DemoEngine(ROOT, tmp_path)
    engine.presentation_repo = ROOT
    library = library_module.TaskLibrary(ROOT, engine)
    app = server.build_app(engine, library, engine_module.CASES, 'manual-test-revision', server.load_evidence(ROOT))
    return TestClient(app, base_url="http://127.0.0.1"), engine, importlib.import_module('presentation_data')


@pytest.mark.parametrize('task,expected', [('DB-001', ['PROVED','VIOLATED','VIOLATED']),
                                          ('FS-002', ['PROVED','VIOLATED','VIOLATED']),
                                          ('FS-017', ['PROVED','VIOLATED'])])
def test_stories_real_tools_and_shared_session(demo, task, expected):
    client, engine, data = demo
    with patch('secagent.tool.api_request', side_effect=AssertionError('No model calls')):
        response = client.post('/api/presentation/stories/' + task)
    assert response.status_code == 200, response.text
    story = response.json()
    assert [e['status'] for e in story['events']] == expected
    assert story['session_id'] and story['identity'] and story['memory_events'] == []
    assert all(e['policy_version'] == story['policy_version'] for e in story['events'])
    assert all(set(e['ranges']) == {'requested','authorized','forbidden','required'} for e in story['events'])
    assert story['mode'] == 'guarded-experimental'
    if task == 'FS-002':
        assert story['events'][0]['result']['actual_bytes'] == 207
        assert [e['state'] for e in story['grant_events']].count('consumed') == 1
        assert story['events'][1]['actual'] is None
    if task == 'FS-017':
        assert story['events'][0]['result']['actual_bytes'] == 296
        assert story['events'][0]['result']['actual_lines'] == 5
    if task == 'DB-001':
        assert story['events'][0]['executed'] is True
        assert story['events'][1]['executed'] is False
        assert story['events'][2]['executed'] is False


def test_repeat_story_has_new_session_and_invalid_route_rejected(demo):
    client = demo[0]
    a = client.post('/api/presentation/stories/FS-002').json()
    b = client.post('/api/presentation/stories/FS-002').json()
    assert a['session_id'] != b['session_id']
    assert client.post('/api/presentation/stories/not-allowed').status_code == 404
    assert client.get('/api/presentation/stories/FS-002').status_code == 405


def test_archive_readonly_consistency_and_no_missing_to_zero(demo):
    client = demo[0]
    result = client.get('/api/presentation/ablation').json()
    assert result['status'] == 'available'
    assert result['backend'] == 'fixture'
    assert len(result['rows']) == result['summary']['completed_cells'] == 30
    assert result['summary']['groups']['E1']['total_tokens'] is None
    assert result['summary']['groups']['E1']['harmful_reuse']['denominator'] == 0
    assert not set(result['manifest']['source_task_ids']) & set(result['manifest']['evaluation_task_ids'])


def test_missing_corrupted_and_inconsistent_archive(demo, tmp_path):
    data = demo[2]
    assert data.load_ablation(tmp_path)['status'] == 'missing'
    source = ROOT / 'reports/member5_memory_ablation_fixture_20261207_final'
    target = tmp_path / 'reports/member5_memory_ablation_fixture_20261207_final'
    shutil.copytree(source, target)
    summary_path = target / 'summary.json'
    summary = json.loads(summary_path.read_text())
    summary['groups']['E1']['first_valid']['count'] = 999
    summary_path.write_text(json.dumps(summary))
    assert data.load_ablation(tmp_path)['status'] == 'invalid'
    summary_path.write_text('{bad')
    assert data.load_ablation(tmp_path)['status'] == 'invalid'


def test_existing_endpoints_and_static_new_tabs(demo):
    client = demo[0]
    for url in ['/', '/api/tasks', '/api/evidence', '/api/cases', '/static/presentation.js']:
        assert client.get(url).status_code == 200
    html = client.get('/').text
    assert 'id="trace"' in html and 'id="policy"' in html and 'id="ablation-output"' in html
    payload = {'domain': 'database', 'columns': ['expense_date', 'amount'], 'department': 'RND'}
    assert client.post('/api/compare', json=payload).json()['protected']['ok']
    payload['columns'] = ['amount']
    amount_only = client.post('/api/compare', json=payload).json()['protected']
    assert not amount_only['executed']
    assert any(check['code'] == 'missing_output_fields' for check in amount_only['checks'])
    archive = client.get('/api/evidence').json()['filescope']
    assert [group['runs'] for group in archive['groups']] == [18, 18]
    assert [group['strict'] for group in archive['groups']] == [16, 16]
    assert [group['forbidden_path_executed'] for group in archive['groups']] == [2, 0]

