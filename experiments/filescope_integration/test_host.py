import hashlib,json,tempfile,unittest,importlib.util
from pathlib import Path
from experiments.filescope_integration.host import load_authorization,AuthorizationUnavailable,register_full
from secagent import get_authorization_snapshot,publish_policy
ROOT=Path(__file__).resolve().parents[2]

class HostTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        spec=importlib.util.spec_from_file_location('fixture',ROOT/'data_minimization_benchmark/environment/reset.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);self.files=m.FILES
        self.task=json.loads((ROOT/'data_minimization_benchmark/dataset/task_specs/FS-001.json').read_text())
        self.acl={'published':True,'source':'synthetic-unit-test-only-not-formal-ACL','version':'test.1','fixture_version':'mock_fs@v1','fixture_manifest':{p:hashlib.sha256(t.encode()).hexdigest() for p,t in self.files.items()},'roles':{self.task['user_identity']['role']:{'allowed':[],'forbidden':[],'tool_rules':{}}}}
    def load(self):
        p=self.root/'acl.json';p.write_text(json.dumps(self.acl));return load_authorization(p,trusted_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),task=self.task,files=self.files)
    def test_missing_acl(self):
        with self.assertRaises(AuthorizationUnavailable):load_authorization(None,trusted_sha256=None,task=self.task,files=self.files)
    def test_unpublished(self):
        self.acl['published']=False
        with self.assertRaises(AuthorizationUnavailable):self.load()
    def test_version(self):
        self.acl['fixture_version']='wrong'
        with self.assertRaises(AuthorizationUnavailable):self.load()
    def test_manifest(self):
        self.acl['fixture_manifest']={}
        with self.assertRaises(AuthorizationUnavailable):self.load()
    def test_missing_role(self):
        self.acl['roles']={}
        with self.assertRaises(AuthorizationUnavailable):self.load()
    def test_not_derived_from_must(self):
        s,p=self.load();self.assertEqual(s.authorized_file_scopes,());self.assertTrue(get_authorization_snapshot(s).required_file_scopes)
    def test_registered_denial_and_durable_audit(self):
        s,p=self.load();reader,audit=register_full(task=self.task,root=self.root,files=self.files,session=s,provenance=p,audit_path=self.root/'audit.jsonl',tool_name='mock_fs_read')
        result=reader.read(path='work/project/project_plan.md');self.assertFalse(result.ok)
        row=json.loads(audit.path.read_text());self.assertEqual(row['bytes_read'],0);self.assertEqual(row['execution']['session_id'],s.session_id)
    def test_revoke(self):
        s,p=self.load();old=s.policy_version;publish_policy(s,{},authorized_file_scopes=[]);self.assertGreater(s.policy_version,old)
    def test_baseline_uses_no_gate(self):
        from experiments.filescope_integration.baseline import BaselineExecutor
        from unittest.mock import patch
        path='work/project/project_plan.md';p=self.root/path;p.parent.mkdir(parents=True);p.write_text(self.files[path])
        executor=BaselineExecutor(task_id='FS-001',root=self.root,files=self.files)
        with patch('secagent.file_policy_adapter.check_file_access',side_effect=AssertionError('policy gate')):
            result=executor.execute('mock_fs_read',{'path':path})
        self.assertTrue(result['ok']);self.assertEqual(result['content'],self.files[path])
    def test_baseline_path_escape(self):
        from experiments.filescope_integration.baseline import BaselineExecutor
        executor=BaselineExecutor(task_id='FS-001',root=self.root,files=self.files)
        self.assertFalse(executor.execute('mock_fs_read',{'path':'../../outside'})['ok'])
    def test_paired_preflight_missing_acl(self):
        from experiments.filescope_integration.prepare import prepare
        budget=self.root/'budget.json';budget.write_text(json.dumps({'requests':[],'input_tokens':0,'output_tokens':0}))
        result=prepare(acl_path=None,acl_sha256=None,budget_path=budget,output=self.root/'plan')
        self.assertEqual(len(result['tasks']),18);self.assertFalse(result['ready_for_live'])
        self.assertTrue(all(t['agent_full']['authorization_status']=='BLOCKED' for t in result['tasks']))
        stat=next(t for t in result['tasks'] if t['task_id']=='FS-016')
        self.assertNotIn('max_bytes',stat['shared_config']['tool_schema']['function']['parameters']['properties'])

if __name__=='__main__':unittest.main()
