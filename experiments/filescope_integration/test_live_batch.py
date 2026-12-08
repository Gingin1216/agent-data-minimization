import hashlib,json,tempfile,unittest,os
from pathlib import Path
from unittest.mock import patch
from experiments.filescope_integration import live_batch
class BatchTests(unittest.TestCase):
 def test_36_runs_resume_without_requests(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);budget=root/'budget';budget.mkdir();(budget/'global.json').write_text(json.dumps({'requests':[],'input_tokens':0,'output_tokens':0}));out=root/'runs';calls=[]
   def fake(args,**kwargs):
    calls.append(args);target=Path(args[args.index('--output')+1]);target.mkdir();r={'code_commit':'f'*40,'status':'completed','actual_api_requests':2};(target/'result.json').write_text(json.dumps(r));(target/'trace_manifest.json').write_text(json.dumps({'result_sha256':hashlib.sha256((target/'result.json').read_bytes()).hexdigest()}))
   admission=root/'admission.json';admission.write_text('{}')
   argv=['batch','--output',str(out),'--budget-root',str(budget),'--code-commit','f'*40,'--authorize-live','--admission-record',str(admission)]
   with patch.dict(os.environ,{'DEEPSEEK_API_KEY':'offline-test-only'}),patch('sys.argv',argv),patch.object(live_batch.subprocess,'run',side_effect=fake),patch('experiments.filescope_integration.admission.validate_admission'):
    live_batch.main();self.assertEqual(len(calls),36);live_batch.main();self.assertEqual(len(calls),36)
   self.assertEqual(sum(a[a.index('--mode')+1]=='agent-only' for a in calls),18)
   self.assertTrue(all(a[a.index('--max-requests')+1]=='16' for a in calls))
 def test_unresolved_usage_blocks_before_transport(self):
  with tempfile.TemporaryDirectory() as tmp:
   budget=Path(tmp);(budget/'global.json').write_text(json.dumps({'requests':[{'status':'unknown_usage'}],'input_tokens':0,'output_tokens':0}))
   with patch('sys.argv',['batch','--output',str(budget/'out'),'--budget-root',str(budget),'--code-commit','f'*40,'--authorize-live','--admission-record',str(budget/'not-used.json')]),patch.object(live_batch.subprocess,'run') as request:
    with self.assertRaises(RuntimeError):live_batch.main()
    request.assert_not_called()
