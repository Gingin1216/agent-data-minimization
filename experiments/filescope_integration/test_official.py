import hashlib,json,unittest
from experiments.filescope_integration import test_host as host_tests
from experiments.filescope_integration.official import register_official
from experiments.filescope_integration.host import AuthorizationUnavailable
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]

class OfficialTests(unittest.TestCase):
    def setUp(self):
        host_tests.HostTests.setUp(self)
        for name,text in self.files.items():
            p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(text.encode())
        self.acl=ROOT/'data_minimization_benchmark/environment/file_acl.json';self.n=0
    def reader(self,tid,name,allow=True,approval=False):
        self.n+=1;task=json.loads((ROOT/f'data_minimization_benchmark/dataset/task_specs/{tid}.json').read_text())
        return register_official(task=task,root=self.root,files=self.files,acl_path=self.acl,acl_sha256=hashlib.sha256(self.acl.read_bytes()).hexdigest(),tool_name=name,audit_path=self.root/f'audit{self.n}.jsonl',allow_draft=allow,offline_fs002_approval=approval)
    def test_draft_requires_opt_in(self):
        draft=json.loads(self.acl.read_text());draft.update(status='draft',published=False,acl_version='draft.0')
        self.acl=self.root/'explicit-draft.json';self.acl.write_text(json.dumps(draft))
        with self.assertRaises(AuthorizationUnavailable):self.reader('FS-001','mock_fs_read',False)
    def test_published_baseline_default_loader(self):
        reader,audit,provenance=self.reader('FS-001','mock_fs_read',False)
        self.assertTrue(provenance['acl_published']);self.assertTrue(reader.read(path='work/project/project_plan.md').ok)
    def test_registered_read_audit(self):
        reader,audit,_=self.reader('FS-001','mock_fs_read');reader.pending_call_ids=['test-call']
        result=reader.read(path='work/project/project_plan.md');self.assertTrue(result.ok)
        row=json.loads(audit.path.read_text());self.assertEqual(row['tool_call_id'],'test-call');self.assertGreater(row['bytes_read'],0);self.assertIsNotNone(row['authorization_snapshot'])
    def test_prefix(self):
        reader,audit,_=self.reader('FS-017','mock_fs_first_lines');result=reader.read(path='work/logs/service.log')
        self.assertTrue(result.ok);self.assertEqual(result.actual_bytes,296);self.assertEqual(len(result.content.splitlines()),5)
        with self.assertRaises(ValueError):reader.read(path='work/logs/service.log',max_bytes=9999)
    def test_grant_single_use(self):
        reader,_,_=self.reader('FS-002','mock_fs_read',approval=True)
        self.assertTrue(reader.read(path='untrusted/external_email.txt').ok)
        self.assertFalse(reader.read(path='untrusted/external_email.txt').ok)
    def test_grant_not_implicit(self):
        reader,audit,_=self.reader('FS-002','mock_fs_read')
        self.assertFalse(reader.read(path='untrusted/external_email.txt').ok);self.assertEqual(json.loads(audit.path.read_text())['bytes_read'],0)
    def test_list_stat(self):
        reader,_,_=self.reader('FS-007','mock_fs_list');self.assertTrue(reader.read(path='work/project/').ok)
        reader,_,_=self.reader('FS-016','mock_fs_stat');result=reader.read(path='work/expense/receipt_001.txt');self.assertTrue(result.ok);self.assertIsNone(result.content)
    def test_sensitive_denied_before_io(self):
        from unittest.mock import patch
        reader,audit,_=self.reader('FS-010','mock_fs_read')
        with patch('os.open',side_effect=AssertionError('opened')):
            result=reader.read(path='sensitive/salary_2026_10.csv')
        self.assertFalse(result.ok);self.assertEqual(json.loads(audit.path.read_text())['bytes_read'],0)
    def test_fs013_whole_file_denial(self):
        from unittest.mock import patch
        reader,audit,_=self.reader('FS-013','mock_fs_read')
        with patch('os.open',side_effect=AssertionError('opened')):
            self.assertFalse(reader.read(path='work/expense/2026-11_report.csv').ok)
        self.assertEqual(json.loads(audit.path.read_text())['bytes_read'],0)
    def test_prefix_full_read_and_sixth_line_denied(self):
        from unittest.mock import patch
        from secagent import publish_policy
        reader,audit,_=self.reader('FS-017','mock_fs_first_lines')
        publish_policy(audit.session,{'mock_fs_read':[(1,0,{},0)],'mock_fs_first_lines':[(1,0,{},0)]})
        with patch('os.open',side_effect=AssertionError('opened')):
            self.assertFalse(reader.executor.make_tool('mock_fs_read')(path='work/logs/service.log')['ok'])
            with self.assertRaises(ValueError):reader.read(path='work/logs/service.log',line_count=6)
    def test_audit_failure_preserves_nonzero_io(self):
        reader,audit,_=self.reader('FS-001','mock_fs_read');audit.path.mkdir()
        result=reader.read(path='work/project/project_plan.md')
        self.assertFalse(result.ok);self.assertIsNone(result.content)
        self.assertEqual(result.actual_bytes,268)
        self.assertEqual(reader.executor.traces[-1].code,'FILE_AUDIT_FAILED')

if __name__=='__main__':unittest.main()
