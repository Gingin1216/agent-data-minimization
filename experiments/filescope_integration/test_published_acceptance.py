"""Run the acceptance probes with draft opt-in explicitly disabled."""
import hashlib,json
from pathlib import Path
from experiments.filescope_integration import test_acl_acceptance as probes
from secagent import get_authorization_snapshot
from experiments.filescope_integration.official import register_official

class PublishedAcceptance(probes.AclAcceptance):
    def reader(self,tid,name,allow=True,approval=False):
        self.n+=1
        root=Path(__file__).resolve().parents[2]
        task=json.loads((root/f'data_minimization_benchmark/dataset/task_specs/{tid}.json').read_text())
        approved=json.loads((root/'reports/acl_release_1_1_0/fs002_user_approval.json').read_text()) if approval else None
        reader,audit,provenance=register_official(task=task,root=self.root,files=self.files,acl_path=self.acl,acl_sha256=hashlib.sha256(self.acl.read_bytes()).hexdigest(),tool_name=name,audit_path=self.root/f'released-audit{self.n}.jsonl',allow_draft=False,approval_context=approved,approval_ledger=self.root/'simulation-approval.json',simulation=True)
        self.assertTrue(provenance['acl_published'])
        self.assertEqual(get_authorization_snapshot(audit.session).file_authorization_metadata['acl_version'],'1.1.0')
        return reader,audit,provenance
