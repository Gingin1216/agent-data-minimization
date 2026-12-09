"""FileSession audit bridge checks; empty synthetic grants, no model calls."""
import json
import unittest
from experiments.filescope_integration import test_host as host_tests
from experiments.filescope_integration.host import register_full
from secagent import publish_policy

class FileLifecycleBridge(unittest.TestCase):
    def setUp(self):host_tests.HostTests.setUp(self)
    def session(self):return host_tests.HostTests.load(self)
    def test_policy_events_link_file_decision_and_io(self):
        session,provenance=self.session()
        reader,audit=register_full(task=self.task,root=self.root,files=self.files,session=session,provenance=provenance,audit_path=self.root/'audit.jsonl',tool_name='mock_fs_read')
        result=reader.read(path='work/project/project_plan.md')
        self.assertFalse(result.ok)
        row=json.loads(audit.path.read_text())
        self.assertEqual(row['execution']['session_id'],session.session_id)
        self.assertTrue(any(e.policy_version==row['execution']['policy_version'] and e.session_id==session.session_id and e.task_id==self.task['task_id'] for e in session.policy_events))
        self.assertEqual(row['bytes_read'],0)
    def test_file_revoke_preserves_history_version(self):
        session,_=self.session();old=session.records[-1]
        publish_policy(session,{},authorized_file_scopes=[])
        self.assertGreater(session.policy_version,old.policy_version)
        self.assertIn(old,session.records)
    def test_audit_failure_does_not_turn_denial_into_allow(self):
        session,provenance=self.session()
        reader,audit=register_full(task=self.task,root=self.root,files=self.files,session=session,provenance=provenance,audit_path=self.root/'audit.jsonl',tool_name='mock_fs_read')
        audit.path.mkdir()
        result=reader.read(path='work/project/project_plan.md')
        self.assertFalse(result.ok)
        self.assertEqual(reader.executor.traces[-1].code,'FILE_AUDIT_FAILED')

if __name__=='__main__':unittest.main()
