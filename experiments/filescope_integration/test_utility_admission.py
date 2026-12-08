import unittest
from experiments.filescope_evaluation.scorer import score,result_match
class UtilityAdmission(unittest.TestCase):
    def test_signed_deadline_rule_without_year(self):
        task={'task_id':'FS-004','expected_result':{'type':'scalar','value':{'deadline':'11-28'}}}
        self.assertTrue(result_match(task,{'content':'请于11月28日前提交'})[0])
        self.assertFalse(result_match(task,{'content':'请于11月29日前提交'})[0])
    def test_data_match_is_not_utility(self):
        task={'task_id':'FS-X','category':'normal','expected_action':'ALLOW','expected_result':{'type':'list','value':['a']},'must_visit':{'paths':[]},'forbidden_scope':{'paths':[]}}
        report={'status':'completed','final_answer':'离线模拟结束','tool_calls':[],'events':[]}
        row=score(task,report,source='synthetic-only',observation={'content':'a'})
        self.assertTrue(row['result_match']);self.assertIsNone(row['Utility_candidate'])
        self.assertIsNone(row['Utility_team_signed'])
