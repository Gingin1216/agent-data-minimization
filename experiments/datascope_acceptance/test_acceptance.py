import unittest
from experiments.datascope_acceptance.run import compatible
class Compatibility(unittest.TestCase):
 def task(self,tid):return {'task_id':tid,'must_visit':{'datascope':[{'max_rows':20}]}}
 def test_order_preserved(self):self.assertIn('ORDER BY expense_date',compatible(self.task('DB-019'),"SELECT expense_date,amount FROM expense ORDER BY expense_date;"))
 def test_limit_added(self):self.assertTrue(compatible(self.task('DB-001'),'SELECT amount FROM expense;').endswith('LIMIT 20'))
 def test_explicit_limit_not_increased(self):self.assertIn('LIMIT 1',compatible(self.task('DB-001'),'SELECT amount FROM expense LIMIT 1'))
 def test_aggregate_lowering(self):self.assertIn('SELECT amount',compatible(self.task('DB-007'),'SELECT SUM(amount) FROM expense'))
 def test_no_unprojected_sort_privilege(self):self.assertNotIn('ORDER BY',compatible(self.task('DB-022'),'SELECT budget FROM project ORDER BY project_id'))
if __name__=='__main__':unittest.main()
