import unittest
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

if __name__ == '__main__':
    unittest.main()
