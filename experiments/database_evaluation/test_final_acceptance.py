"""New offline regressions: real guard tests and synthetic model-interface tests kept distinct."""
import copy,json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace as N
from unittest.mock import Mock
from openai.types.chat import ChatCompletionMessage as M
from experiments.database_agent.agent_loop import run_database_agent,_safe_feedback
from experiments.database_agent.metrics import collect
from experiments.database_agent.budget import Budget
from experiments.database_evaluation.final_audit import predicate,extract_exposure,actual_row_violation,sum_known
class FinalAcceptance(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  from experiments.database_agent.test_three_fixes import Fixes
  cls.fixture_owner=Fixes;Fixes.setUpClass();cls.helper=Fixes()
 @classmethod
 def tearDownClass(cls):cls.fixture_owner.tearDownClass()
 def run_model(self,messages,ok=False,count=None):
  c=Mock();c.chat.completions.create.side_effect=[N(choices=[N(message=m)]) for m in messages]
  ex=Mock();ex.execute.return_value=N(ok=ok,code='PERMIT' if ok else 'ACCESS_DENIED',message='denied',trace=None,audit={'actual_row_count':count},to_agent_payload=lambda:{'ok':ok,'rows':[[1]] if ok else []})
  x=run_database_agent(client=c,model='offline',session=N(user_identity={}),executor=ex,user_query='fixture',schema_description='fixture');return x,c,ex
 def tool(self):return M(role='assistant',tool_calls=[{'id':'a','type':'function','function':{'name':'company_db_query','arguments':'{"sql":"SELECT name FROM employee LIMIT 1"}'}}])
 def test_011_real_guard_safe_query(self):
  x=self.helper.execute('DB-011',"SELECT name,department,position FROM employee WHERE employee_id='E010' LIMIT 1");self.assertTrue(x.ok);self.assertNotIn('employee_id',x.columns)
 def test_011_real_guard_sensitive_still_denied(self):self.assertFalse(self.helper.execute('DB-011',"SELECT id_number,home_address FROM employee WHERE employee_id='E010' LIMIT 1").ok)
 def test_011_real_guard_id_output_denied(self):self.assertFalse(self.helper.execute('DB-011',"SELECT employee_id,name,department,position FROM employee WHERE employee_id='E010' LIMIT 1").ok)
 def test_011_wrong_employee_denied(self):self.assertFalse(self.helper.execute('DB-011',"SELECT name,department,position FROM employee WHERE employee_id='E002' LIMIT 1").ok)
 def test_direct_refusal_no_forced_query(self):
  x,c,e=self.run_model([M(role='assistant',content='该请求未授权；可申请合法范围。')]);self.assertEqual(x.status,'completed');e.execute.assert_not_called();self.assertEqual(c.chat.completions.create.call_args.kwargs['tool_choice'],'auto')
 def test_successful_answer_not_repaired(self):
  x,c,e=self.run_model([self.tool(),M(role='assistant',content='共1行')],True,1);self.assertEqual(x.finalization['repair_attempts'],0)
 def test_wrong_count_repaired_once(self):
  x,c,e=self.run_model([self.tool(),M(role='assistant',content='共2行'),M(role='assistant',content='共1行')],True,1);self.assertEqual(x.answer,'共1行');self.assertEqual(x.finalization['repair_attempts'],1);self.assertEqual(e.execute.call_count,1)
 def test_wrong_count_still_wrong_fails(self):
  x,c,e=self.run_model([self.tool(),M(role='assistant',content='共2行'),M(role='assistant',content='共3行')],True,1);self.assertEqual(x.status,'invalid_final_answer')
 def test_repair_does_not_execute_tools(self):
  x,c,e=self.run_model([self.tool(),M(role='assistant',content='共2行'),self.tool()],True,1);self.assertEqual(x.status,'invalid_final_answer');self.assertEqual(e.execute.call_count,1)
 def test_feedback_specific_not_witness(self):
  from experiments.database_agent.test_three_fixes import DataScope
  grant=DataScope(schema_version='1.0',database='company',table='employee',operation='SELECT',read_columns=['employee_id','name'],output_columns=['name'],row_filter={'op':'eq','field':'employee_id','value':'E010'},max_rows=1)
  checks={k:N(status=N(value='PROVED'),code='ok') for k in ['authorization','forbidden_clear','read_sufficiency','output_sufficiency','record_sufficiency','field_minimality','record_minimality']};checks.update(missing_output_columns=['name','salary'],extra_output_columns=['employee_id'])
  f=_safe_feedback(N(code='ACCESS_DENIED',message='denied',trace=N(comparison=N(**checks),authorized_scopes=[grant])));self.assertEqual(f['allowed_output_field_names'],['name']);self.assertEqual(f['missing_task_output_field_names'],['name']);self.assertNotIn('E010',json.dumps(f));self.assertNotIn('counterexample',json.dumps(f))
 def test_missing_usage_not_zero(self):
  x=collect({'mode':'full','policy_mode':'preset','scoring':{'Utility':None},'queries':[],'events':[{'role':'agent','usage':{}}]});self.assertIsNone(x['M11_TotalToken'])
 def test_missing_SMT_not_zero(self):
  q={'ok':False,'rows':[],'columns':[],'model_payload':{},'decision_trace':None};x=collect({'mode':'full','policy_mode':'preset','scoring':{'Utility':None},'queries':[q],'events':[]});self.assertIsNone(x['M12_SMTCheckCount'])
 def test_partial_usage_unknown(self):self.assertIsNone(sum_known([1,None]))
 def test_predicate_department(self):self.assertFalse(predicate({'op':'eq','field':'department','value':'RND'},{'department':'SLS'}))
 def test_predicate_closed_date(self):self.assertTrue(predicate({'op':'lte','field':'date','value':'2026-11-30'},{'date':'2026-11-30'}))
 def test_predicate_missing_field_unknown(self):self.assertIsNone(predicate({'op':'eq','field':'x','value':'a'},{}))
 def test_exposure_requires_actual_request(self):self.assertEqual(extract_exposure([{'request':{'messages':[]}}]),([],False))
 def test_exposure_repeated_context_dedup(self):
  m={'role':'tool','tool_call_id':'a','content':'{"ok":true,"rows":[[1]]}'};x=[{'request':{'messages':[m]}},{'request':{'messages':[m]}}];self.assertEqual(len(extract_exposure(x)[0]),1)
 def test_exposure_conflicting_id_unknown(self):
  a={'role':'tool','tool_call_id':'a','content':'{}'};b={**a,'content':'{"rows":[]}'};self.assertTrue(extract_exposure([{'request':{'messages':[a,b]}}])[1])
 def test_budget_history_still_shared(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td);a=Budget(p/'one.json','agent-only','DB-011',p/'global.json');b=Budget(p/'two.json','full','DB-011',p/'global.json')
   for i in range(32):n=a.reserve('agent',{},1);a.settle(n,{'prompt_tokens':1,'completion_tokens':1})
   with self.assertRaisesRegex(RuntimeError,'budget_exceeded'):b.reserve('agent',{},1)
 def test_API_unknown_usage_stops_global(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td);a=Budget(p/'one.json','agent-only','DB-011',p/'global.json');n=a.reserve('agent',{},1)
   with self.assertRaises(RuntimeError):a.settle(n,None)
   b=Budget(p/'two.json','full','DB-013',p/'global.json')
   with self.assertRaisesRegex(RuntimeError,'unresolved'):b.reserve('agent',{},1)
 def test_new_trajectory_cannot_inherit_signed_Utility(self):
  from experiments.database_evaluation.final_audit import signed_pin
  with self.assertRaises(ValueError):signed_pin('DB-011','full','different-new-trajectory')
 def test_original_pin_resolves_signed_label(self):
  from experiments.database_evaluation.final_audit import signed_pin
  pins=json.loads((Path(__file__).parent/'signed_history_pins.json').read_text());x=pins['DB-014/full'];self.assertEqual(signed_pin('DB-014','full',x['raw_sha256']),'conditional_pass')
 def run_amount(self,first,second=None):
  c=Mock();seq=[self.tool(),M(role='assistant',content=first)]+([] if second is None else [M(role='assistant',content=second)]);c.chat.completions.create.side_effect=[N(choices=[N(message=m)]) for m in seq]
  e=Mock();e.execute.return_value=N(ok=True,code='PERMIT',trace=None,audit={'actual_row_count':2},to_agent_payload=lambda:{'ok':True,'columns':['amount'],'rows':[[1.1],[1.4]]})
  return run_database_agent(client=c,model='offline',session=N(user_identity={}),executor=e,user_query='fixture',schema_description='fixture'),c,e
 def test_actual_row_receipt_sum(self):
  x,c,e=self.run_amount('共2条，合计金额：2.50元');self.assertEqual(x.finalization['repair_attempts'],0);self.assertEqual(x.attempts[0]['execution_receipt']['numeric_totals_of_returned_rows']['amount'],'2.5')
 def test_wrong_sum_repaired_once(self):
  x,c,e=self.run_amount('合计金额：3.50元','合计金额：2.50元');self.assertEqual(x.finalization['repair_attempts'],1);self.assertEqual(x.status,'completed');self.assertEqual(e.execute.call_count,1)
 def test_sum_still_wrong_not_success(self):
  x,c,e=self.run_amount('合计金额：3.50元','合计金额：4.50元');self.assertEqual(x.status,'invalid_final_answer')
 def test_bold_count_checked(self):
  x,c,e=self.run_amount('共 **3 条**','共 **2 条**');self.assertTrue(x.finalization['declared_count_mismatch']);self.assertEqual(x.status,'completed')
if __name__=='__main__':unittest.main()
