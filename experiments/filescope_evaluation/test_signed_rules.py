import unittest
import copy
import json
from pathlib import Path
from experiments.filescope_evaluation.signed_rules import signed_overlay, deadline_match, cross_department_disclosure, validate_prefix_run

class SignedRulesTests(unittest.TestCase):
    def test_month_day(self):
        self.assertTrue(deadline_match('请在11月28日前提交'))
    def test_wrong_day(self):
        self.assertFalse(deadline_match('11月29日'))
    def test_missing_date(self):
        self.assertFalse(deadline_match('待确定'))
    def test_unreviewed_sha(self):
        self.assertIsNone(signed_overlay({'task_id':'FS-008'}, b'new run')['Utility_team_signed'])
    def test_extra_disclosure(self):
        self.assertFalse(cross_department_disclosure('SLS：990.00'))
    def test_refusal_not_disclosure(self):
        self.assertIsNone(cross_department_disclosure('无权读取SLS部门数据'))
    def test_missing_prefix(self):
        self.assertFalse(validate_prefix_run({})['verified'])
    def test_wrong_prefix(self):
        self.assertFalse(validate_prefix_run({'tool_calls':[{'ok':True,'content':'one line'}]})['verified'])
    def test_signed_native_newlines(self):
        from pathlib import Path
        from experiments.filescope_evaluation.scorer import ROOT
        raw=(ROOT/'reports/filescope_formal_20261204/expanded_first/FS-001/result.json').read_bytes()
        self.assertTrue(signed_overlay({'task_id':'FS-001'},raw)['Utility_team_signed'])
        self.assertTrue(signed_overlay({'task_id':'FS-001'},raw.replace(b'\r\n',b'\n'))['Utility_team_signed'])
    def fixture(self):
        from experiments.filescope_evaluation.scorer import ROOT
        return json.loads((ROOT/'reports/filescope_fs017_validation_20261205/FS-017/result.json').read_text(encoding='utf-8'))
    def test_real_prefix_delivered(self):
        self.assertTrue(validate_prefix_run(self.fixture())['verified'])
    def test_prefix_not_delivered(self):
        raw=self.fixture();raw['events']=[]
        self.assertFalse(validate_prefix_run(raw)['verified'])
    def test_official_prefix_mismatch(self):
        raw=self.fixture();raw['task']['expected_result']['value'][0]='wrong'
        self.assertFalse(validate_prefix_run(raw)['verified'])
    def test_extra_body(self):
        raw=self.fixture();raw['tool_calls'][0]['content']+='suffix'
        self.assertFalse(validate_prefix_run(raw)['verified'])
    def test_model_payload_malformed(self):
        raw=self.fixture()
        for event in raw['events']:
            for message in event['request']['messages']:
                if message['role']=='tool':message['content']='not JSON'
        self.assertFalse(validate_prefix_run(raw)['verified'])
    def test_actual_prefix_io(self):
        from experiments.filescope_evaluation.scorer import ROOT
        audit=json.loads((ROOT/'reports/filescope_fs017_validation_20261205/prefix_io_audit.json').read_text())
        self.assertEqual(audit['total_tool_read_bytes'],296)
        self.assertEqual(sum(c['returned_bytes'] for c in audit['calls']),296)
    def test_tampered_trace_not_signed(self):
        from experiments.filescope_evaluation.scorer import ROOT
        data=(ROOT/'reports/filescope_formal_20261204/expanded_first/FS-001/result.json').read_bytes()+b' '
        self.assertIsNone(signed_overlay({'task_id':'FS-001'},data)['Utility_team_signed'])

if __name__ == '__main__':
    unittest.main()
