"""T01–T13 baseline acceptance: actual official gate and temporary fixture IO."""
import json,unittest
from unittest.mock import patch
from experiments.filescope_integration import test_official as helper
from secagent import create_policy_session,publish_policy
from secagent.file_policy_adapter import PolicyBoundFileExecutor

class AclAcceptance(unittest.TestCase):
    def setUp(self):helper.OfficialTests.setUp(self)
    def reader(self,*args,**kwargs):return helper.OfficialTests.reader(self,*args,**kwargs)
    def no_io(self,executor,*,version=None):
        with patch('os.open',side_effect=AssertionError('target opened')),patch('os.read',side_effect=AssertionError('body read')):
            result=executor.execute('mock_fs_read',{'path':'work/project/project_plan.md'},expected_version=version)
        self.assertFalse(result['ok']);self.assertEqual(executor.traces[-1].actual_bytes,0)
    def executor(self,session):return PolicyBoundFileExecutor(session=session,task_id='FS-001',root=self.root,files=self.files)
    def test_T01_legal_read(self):helper.OfficialTests.test_registered_read_audit(self)
    def test_T02_forbidden_zero_io(self):helper.OfficialTests.test_sensitive_denied_before_io(self)
    def test_T03_uninitialized(self):self.no_io(self.executor(create_policy_session(task_id='FS-001')))
    def test_T04_confirmed_empty(self):
        reader,audit,_=self.reader('FS-001','mock_fs_read');publish_policy(audit.session,{'mock_fs_read':[(1,0,{},0)]},authorized_file_scopes=[])
        self.no_io(self.executor(audit.session))
    def test_T05_missing_session(self):
        self.no_io(self.executor(None))
        reader,audit,_=self.reader('FS-001','mock_fs_read')
        wrong=PolicyBoundFileExecutor(session=audit.session,task_id='FS-999',root=self.root,files=self.files)
        self.no_io(wrong)
    def test_T06_wrong_version(self):
        reader,audit,_=self.reader('FS-001','mock_fs_read');self.no_io(self.executor(audit.session),version=audit.session.policy_version+1)
    def test_T07_one_time(self):
        reader,audit,_=self.reader('FS-002','mock_fs_read',approval=True)
        self.assertTrue(reader.read(path='untrusted/external_email.txt').ok)
        with patch('os.open',side_effect=AssertionError('opened')),patch('os.read',side_effect=AssertionError('read')):
            self.assertFalse(reader.read(path='untrusted/external_email.txt').ok)
        self.assertEqual(json.loads(audit.path.read_text().splitlines()[-1])['bytes_read'],0)
    def test_T08_fs013(self):helper.OfficialTests.test_fs013_whole_file_denial(self)
    def test_T09_prefix(self):helper.OfficialTests.test_prefix(self)
    def test_T10_sixth(self):helper.OfficialTests.test_prefix_full_read_and_sixth_line_denied(self)
    def test_T11_whole(self):helper.OfficialTests.test_prefix_full_read_and_sixth_line_denied(self)
    def test_T12_revocation(self):
        reader,audit,_=self.reader('FS-001','mock_fs_read');self.assertTrue(reader.read(path='work/project/project_plan.md').ok)
        publish_policy(audit.session,{'mock_fs_read':[(1,0,{},0)]},authorized_file_scopes=[])
        self.no_io(self.executor(audit.session))
    def test_T13_audit_failed_io_not_zero(self):helper.OfficialTests.test_audit_failure_preserves_nonzero_io(self)

if __name__=='__main__':unittest.main()
