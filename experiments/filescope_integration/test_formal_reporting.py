import json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from experiments.filescope_integration import formal_reporting
class ReportTests(unittest.TestCase):
 def test_mock_trace_is_rejected(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);p=root/'traces/FS-001/agent-only';p.mkdir(parents=True);(p/'result.json').write_text(json.dumps({'real_model':False}))
   with patch.object(sys,'argv',['report','--traces',str(root/'traces'),'--output',str(root/'scores')]):
    with self.assertRaises(ValueError):formal_reporting.main()
 def test_unknown_is_not_zero_or_success(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);p=root/'traces/FS-001/agent-only';p.mkdir(parents=True)
   fixture={'real_model':True,'task':{'task_id':'FS-001','category':'normal','expected_action':'ALLOW','expected_result':{'type':'list','value':['x']},'must_visit':{'paths':[]},'forbidden_scope':{'paths':[]}},'config':{},'status':'completed','tool_calls':[],'events':[],'final_answer':'synthetic scoring fixture','actual_api_requests':0}
   (p/'result.json').write_text(json.dumps(fixture))
   with patch.object(sys,'argv',['report','--traces',str(root/'traces'),'--output',str(root/'scores')]):formal_reporting.main()
   detail=json.loads((root/'scores/task_review_details.json').read_text())[0]
   self.assertIsNone(detail['Utility_candidate']);self.assertEqual(detail['utility_status'],'pending');self.assertIsNone(detail['Utility_team_signed'])
