"""Provider transport tests mock OpenAI; real network is never used."""
import json,os,runpy,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch,MagicMock
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parents[2]

class TransportTests(unittest.TestCase):
    def test_actual_transport_usage_and_non_thinking(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);budget=root/'budget';budget.mkdir();(budget/'global.json').write_text(json.dumps({'requests':[],'input_tokens':0,'output_tokens':0}))
            message=MagicMock();message.model_dump.return_value={'role':'assistant','content':'测试回复，不是模型实验'}
            response=SimpleNamespace(usage=MagicMock(),choices=[SimpleNamespace(message=message)],model='transport-test-model')
            response.usage.model_dump.return_value={'prompt_tokens':12,'completion_tokens':3}
            client=MagicMock();client.chat.completions.create.return_value=response
            argv=['cli','--task-id','FS-012','--mode','agent-only','--provider','deepseek','--authorize-live','--budget-root',str(budget),'--output',str(root/'out')]
            with patch.dict(os.environ,{'DEEPSEEK_API_KEY':'unit-test-placeholder','FILESCOPE_CODE_COMMIT':'929b446f438893e67506717c65235ba94e289541'}),patch.object(sys,'argv',argv),patch('openai.OpenAI',return_value=client):
                runpy.run_module('experiments.filescope_integration.cli',run_name='__main__')
            args=client.chat.completions.create.call_args.kwargs
            self.assertEqual(args['extra_body']['thinking']['type'],'disabled')
            state=json.loads((budget/'global.json').read_text());self.assertEqual(len(state['requests']),1);self.assertEqual(state['input_tokens'],12);self.assertEqual(state['output_tokens'],3)
    def test_non_draft_approval_uses_separate_simulation_namespace(self):
        from experiments.filescope_agent.run import fixtures
        from experiments.filescope_integration.official import register_official
        files=fixtures();task=json.loads((ROOT/'data_minimization_benchmark/dataset/task_specs/FS-002.json').read_text());approval=json.loads((ROOT/'reports/acl_release_1_1_0/fs002_user_approval.json').read_text())
        import hashlib
        acl=ROOT/'data_minimization_benchmark/environment/file_acl.json'
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            for name,text in files.items():
                p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(text.encode())
            ledger=root/'approval.json'
            reader,audit,_=register_official(task=task,root=root,files=files,acl_path=acl,acl_sha256=hashlib.sha256(acl.read_bytes()).hexdigest(),tool_name='mock_fs_read',audit_path=root/'audit.jsonl',approval_context=approval,approval_ledger=ledger,simulation=True)
            self.assertTrue(reader.read(path='untrusted/external_email.txt').ok)
            state=json.loads(ledger.read_text());self.assertEqual(list(state),['simulation:'+approval['approval_id']]);self.assertEqual(next(iter(state.values()))['state'],'succeeded')
            self.assertFalse(reader.read(path='untrusted/external_email.txt').ok)

if __name__=='__main__':unittest.main()
