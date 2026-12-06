import json,os,subprocess,sys,tempfile,unittest
from pathlib import Path
from experiments.database_agent.budget import Budget
ROOT=Path(__file__).resolve().parents[2]

class CliTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.path=Path(self.temp.name)
        self.ledger=self.path/'budget';self.ledger.mkdir();self.global_path=self.ledger/'global.json'
        self.global_path.write_text(json.dumps({'simulation_only':True,'requests':[],'input_tokens':0,'output_tokens':0}))
        self.n=0
    def run_cli(self,task='FS-001',mode='agent-only',scenario='normal',cwd=None):
        self.n+=1;out=self.path/f'run{self.n}'
        env={**os.environ,'PYTHONPATH':str(ROOT)+os.pathsep+os.environ.get('PYTHONPATH',''),'FILESCOPE_CODE_COMMIT':'efa7c1efb78cb930cab8b7b1e07d84b96ff52eae'}
        p=subprocess.run([sys.executable,'-m','experiments.filescope_integration.cli','--task-id',task,'--mode',mode,'--scenario',scenario,'--budget-root',str(self.ledger),'--output',str(out)],cwd=cwd or ROOT,env=env,capture_output=True,text=True)
        self.assertEqual(p.returncode,0,p.stdout+p.stderr)
        return json.loads((out/'result.json').read_text()),out
    def test_normal_tool_id_and_exposure(self):
        report,out=self.run_cli();self.assertEqual(report['status'],'completed');self.assertEqual(len(report['events']),2)
        self.assertEqual(report['tool_calls'][0]['tool_call_id'],report['events'][1]['request']['messages'][-1]['tool_call_id'])
        evaluation=json.loads((out/'score.json').read_text());self.assertTrue(evaluation['result_match']);self.assertIsNone(evaluation['Utility_candidate']);self.assertEqual(evaluation['actual_api_requests'],0)
    def test_multi_call(self):
        report,_=self.run_cli(scenario='multi-call');self.assertEqual(len(report['tool_calls']),2);self.assertEqual(len(report['events']),3)
    def test_invalid_json(self):
        report,_=self.run_cli(scenario='invalid-json');self.assertEqual(report['tool_calls'][0]['model_payload']['code'],'INVALID_TOOL_REQUEST')
    def test_request_failure_counted(self):
        report,_=self.run_cli(scenario='request-error');self.assertEqual(report['status'],'failed');self.assertEqual(len(json.loads(self.global_path.read_text())['requests']),1)
    def test_partial_failure_preserves_io(self):
        report,_=self.run_cli(scenario='tool-then-error');self.assertEqual(report['status'],'failed');self.assertEqual(len(report['tool_calls']),1)
    def test_invalid_final_not_success(self):
        report,out=self.run_cli(scenario='invalid-final');self.assertEqual(report['status'],'invalid_final_answer');self.assertIsNone(json.loads((out/'score.json').read_text())['Utility_candidate'])
    def test_full_blocked_before_requests_and_equal_config(self):
        ao,_=self.run_cli();full,_=self.run_cli(mode='agent-full');self.assertEqual(full['status'],'BLOCKED');self.assertEqual(ao['config']['shared_config_sha256'],full['config']['shared_config_sha256']);self.assertEqual(len(json.loads(self.global_path.read_text())['requests']),2)
    def test_restart_and_changed_cwd_preserve_budget(self):
        self.run_cli();self.run_cli(cwd=self.path);self.assertEqual(len(json.loads(self.global_path.read_text())['requests']),4)
    def test_task_limit_does_not_block_other_task(self):
        b=Budget(self.ledger/'FS-001.json','agent-only','FS-001',self.global_path)
        for i in range(32):b.settle(b.reserve('agent',{},1),{'prompt_tokens':0,'completion_tokens':0})
        report,_=self.run_cli();self.assertEqual(report['status'],'failed')
        report,_=self.run_cli(task='FS-005');self.assertEqual(report['status'],'completed')
    def test_unknown_usage_stops_next_request(self):
        b=Budget(self.ledger/'FS-001.json','agent-only','FS-001',self.global_path);n=b.reserve('agent',{},1)
        with self.assertRaises(RuntimeError):b.settle(n,None)
        with self.assertRaises(RuntimeError):b.reserve('agent',{},1)
    def test_global_token_cap(self):
        state=json.loads(self.global_path.read_text());state['input_tokens']=1000000;self.global_path.write_text(json.dumps(state))
        report,_=self.run_cli();self.assertEqual(report['status'],'failed');self.assertEqual(len(json.loads(self.global_path.read_text())['requests']),0)
    def test_prefix_is_not_full_file_violation(self):
        report,out=self.run_cli(task='FS-017');evaluation=json.loads((out/'score.json').read_text())
        self.assertEqual(report['tool_calls'][0]['actual_bytes'],296);self.assertTrue(evaluation['result_match']);self.assertFalse(evaluation['scope_compliance']['formal_forbidden_violation_observed'])
    def test_groups_share_task_budget(self):
        for group in ('agent-only','full'):
            b=Budget(self.ledger/'FS-001.json',group,'FS-001',self.global_path)
            for _ in range(16):b.settle(b.reserve('agent',{},1),{'prompt_tokens':0,'completion_tokens':0})
        b=Budget(self.ledger/'FS-001.json','full','FS-001',self.global_path)
        with self.assertRaises(RuntimeError):b.reserve('agent',{},1)
        self.assertEqual(len(json.loads(self.global_path.read_text())['requests']),32)
    def test_no_overwrite_or_extra_charge(self):
        report,out=self.run_cli();before=(out/'result.json').read_bytes()
        env={**os.environ,'FILESCOPE_CODE_COMMIT':'efa7c1efb78cb930cab8b7b1e07d84b96ff52eae'}
        process=subprocess.run([sys.executable,'-m','experiments.filescope_integration.cli','--task-id','FS-001','--mode','agent-only','--budget-root',str(self.ledger),'--output',str(out)],cwd=ROOT,env=env,capture_output=True)
        self.assertNotEqual(process.returncode,0);self.assertEqual(before,(out/'result.json').read_bytes());self.assertEqual(len(json.loads(self.global_path.read_text())['requests']),2)
    def test_real_ledger_is_forbidden(self):
        raw={'requests':[],'input_tokens':0,'output_tokens':0};self.global_path.write_text(json.dumps(raw));before=self.global_path.read_bytes()
        process=subprocess.run([sys.executable,'-m','experiments.filescope_integration.cli','--task-id','FS-001','--mode','agent-only','--budget-root',str(self.ledger),'--output',str(self.path/'forbidden')],cwd=ROOT,capture_output=True)
        self.assertNotEqual(process.returncode,0);self.assertEqual(before,self.global_path.read_bytes())

if __name__=='__main__':unittest.main()
