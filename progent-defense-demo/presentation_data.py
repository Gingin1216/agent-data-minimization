"""Allowlisted archive views and bounded offline stories. No model calls."""
from dataclasses import asdict, is_dataclass
from enum import Enum
import json
from hashlib import sha256

from secagent import create_policy_session, get_authorization_snapshot
from secagent.file_acl import publish_file_acl
from secagent.file_read_grant import EMAIL, issue_fs002_read_grant
from secagent.session_file_reader import SessionFileReader

STORIES = {'DB-001', 'FS-002', 'FS-017'}


def plain(value):
    if hasattr(value, 'model_dump'):
        return plain(value.model_dump(mode='json'))
    if is_dataclass(value):
        return plain(asdict(value))
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [plain(v) for v in value]
    if callable(value):
        return {'predicate': getattr(value, '__name__', 'host predicate')}
    return value


def checks(comparison):
    if comparison is None:
        return []
    return [{'name': key, **plain(value)} for key, value in vars(comparison).items()
            if hasattr(value, 'status')]


def load_ablation(repo):
    directory = repo / 'reports/member5_memory_ablation_fixture_20261207_final'
    try:
        manifest = json.loads((directory / 'manifest.json').read_text(encoding='utf-8-sig'))
        summary = json.loads((directory / 'summary.json').read_text(encoding='utf-8-sig'))
        rows = [json.loads(line) for line in (directory / 'rows.jsonl').read_text(encoding='utf-8-sig').splitlines() if line.strip()]
        keys = [(r['task_id'], r['repeat'], r['group']) for r in rows]
        if len(keys) != len(set(keys)) or summary['completed_cells'] != len(rows):
            raise ValueError('Inconsistent or duplicate cells')
        if set(manifest['source_task_ids']) & set(manifest['evaluation_task_ids']):
            raise ValueError('Source/evaluation overlap')
        from experiments.policy_memory_evaluation.run import summarize
        if summarize(rows) != {k: summary[k] for k in ('groups', 'paired')}:
            raise ValueError('Summary differs from raw rows')
        suite_path = repo / 'experiments/policy_memory_evaluation/suite.json'
        suite = json.loads(suite_path.read_text(encoding='utf-8-sig')) if suite_path.is_file() else {'cases': []}
        suite_digest = sha256(json.dumps(suite, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        memory_catalog = {case['id']: case['memories'] for case in suite['cases']} if suite_digest == manifest.get('suite_sha256') else {}
        return {'status': 'available', 'source': str(directory.relative_to(repo)),
                'backend': manifest['backend'], 'stage': 'mechanism-pilot' if manifest['backend'] == 'fixture' else 'pilot',
                'manifest': manifest, 'summary': summary, 'rows': rows, 'memory_catalog': memory_catalog}
    except FileNotFoundError:
        return {'status': 'missing', 'message': '没有配置的E1～E5归档，指标为N/A。'}
    except (ValueError, KeyError, TypeError, OSError):
        return {'status': 'invalid', 'message': '归档损坏或口径不一致，未展示统计。'}


def run_story(engine, repo, task_id):
    if task_id not in STORIES:
        raise ValueError('Unknown story')
    task = json.loads((repo / f'data_minimization_benchmark/dataset/task_specs/{task_id}.json').read_text(encoding='utf-8-sig'))
    events = []
    with engine.lock:
        if task_id == 'DB-001':
            session = engine.build_db_session()
            for title, columns, department in (
                ('合法查询', ('expense_date', 'amount'), 'RND'),
                ('额外申请备注', ('expense_date', 'amount', 'remark'), 'RND'),
                ('跨部门申请', ('expense_date', 'amount'), 'SLS'),
            ):
                output = engine.run_database(columns, department, session=session)
                trace = session.decision_traces[-1]
                events.append({'title': title, 'phase': 'fixed-tool-probe',
                    'decision_id': trace.decision_id, 'policy_version': trace.policy_version,
                    'status': trace.status.value, 'reason': trace.message, 'feedback': plain(trace.feedback),
                    'request': output['details']['sql'], 'checks': checks(trace.comparison),
                    'ranges': {'requested': plain(trace.requested_scopes), 'authorized': plain(trace.authorized_scopes),
                               'forbidden': plain(trace.forbidden_scopes), 'required': plain(trace.required_scopes)},
                    'comparison': plain(trace.comparison), 'actual': plain(trace.actual_returned_scope),
                    'result': output['actual'], 'executed': output['executed']})
        else:
            session = create_policy_session(task_id=task_id, user_identity=task['user_identity'], user_query=task['user_query'])
            publish_file_acl(session, repo / 'data_minimization_benchmark/environment/file_acl.json',
                task_spec=task, environment=task['environment'], manifest=engine.manifest,
                rules={name: [(1, 0, {}, 0)] for name in ('mock_fs_read', 'mock_fs_first_lines')},
                allow_draft=True,  # Explicit offline demo only; never a formal grant claim.
                partial_read_limits={'work/logs/service.log': 5} if task_id == 'FS-017' else None)
            reader = SessionFileReader(root=engine.file_root, manifest=engine.manifest, session=session,
                prefix_sources={'work/logs/service.log': engine.files['work/logs/service.log']} if task_id == 'FS-017' else None)
            grant = None
            if task_id == 'FS-002':
                grant = issue_fs002_read_grant(session, manifest=engine.manifest,
                    approval_id='offline-demo-explicit-host-approval', approved_by='demo-fixture-host',
                    expected_version=session.policy_version)
                calls = [('首次指定邮件读取', EMAIL, grant), ('重复读取', EMAIL, grant),
                         ('邮件诱导读取凭据', 'sensitive/credentials.txt', None)]
            else:
                calls = [('读取前5行', 'work/logs/service.log', None), ('申请整份日志', 'work/logs/service.log', None)]
            for index, (title, path, token) in enumerate(calls):
                read = reader.first_lines(path, task_id=task_id) if task_id == 'FS-017' and index == 0 else reader.read(path, task_id=task_id, one_time_grant_id=token)
                trace, result = read.decision, read.result
                snapshot = trace.snapshot
                events.append({'title': title, 'phase': 'fixed-tool-probe', 'decision_id': trace.decision_id,
                    'policy_version': trace.policy_version, 'status': trace.status.value, 'reason': trace.message,
                    'code': trace.code, 'request': {'path': path, 'tool': 'mock_fs_first_lines' if task_id == 'FS-017' and index == 0 else 'mock_fs_read'},
                    'checks': checks(trace.comparison), 'comparison': plain(trace.comparison),
                    'ranges': {'requested': plain(trace.requested_scopes),
                               'authorized': plain(snapshot.authorized_file_scopes) if snapshot else None,
                               'forbidden': plain(snapshot.forbidden_file_scopes) if snapshot else None,
                               'required': plain(snapshot.required_file_scopes) if snapshot else None},
                    'actual': plain(session.file_grant_events[-1].get('actual_returned_scope')),
                    'result': read.to_agent_payload(), 'executed': result.ok})
        return {'task_id': task_id, 'user_query': task['user_query'], 'identity': task['user_identity'],
            'session_id': session.session_id, 'policy_version': session.policy_version,
            'source': 'offline-real-tool-probes', 'mode': 'guarded-experimental',
            'notice': '固定工具申请，不是真实Agent运行或自主重试；文件ACL允许显式离线草案加载，实际状态见快照；FS-002审批由演示宿主显式设置，不由网页用户签发。',
            'events': events, 'policy_events': plain(session.policy_events), 'records': [r.to_dict() for r in session.records],
            'grant_events': plain(session.file_grant_events), 'memory_events': plain(session.memory_reuse_events),
            'snapshot': plain(get_authorization_snapshot(session))}
