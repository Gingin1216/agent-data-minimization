import json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace as N
from unittest.mock import Mock
from experiments.database_agent.budget import Budget
from experiments.database_agent.safe_order import sql_to_scope
from experiments.database_agent.metrics import collect
from experiments.database_agent.agent_loop import run_database_agent
from openai.types.chat import ChatCompletionMessage as M
class DeliveryTests(unittest.TestCase):
 def test_budget_task_and_global(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td);g=p/"global.json"
   def b(t,m="agent-only"):return Budget(p/(t+".json"),m,t,g)
   for i in range(32):
    z=b("DB-001","full" if i>=20 else "agent-only");n=z.reserve("agent",{},2048);z.settle(n,{"prompt_tokens":1,"completion_tokens":1})
   with self.assertRaisesRegex(RuntimeError,"budget_exceeded"):b("DB-001").reserve("agent",{},2048)
   n=b("DB-005").reserve("agent",{},2048)
   with self.assertRaises(RuntimeError):b("DB-005").settle(n,None)
   self.assertEqual(json.loads((p/"DB-005.json").read_text())["total_requests"],1)
   s=json.loads(g.read_text());s["requests"]=[x for x in s["requests"] if x["status"]=="complete"];s["input_tokens"]=1000000;g.write_text(json.dumps(s))
   with self.assertRaisesRegex(RuntimeError,"global_token"):b("DB-019").reserve("agent",{},2048)
 def test_order_subset(self):
  schema={"project":{"project_name":"TEXT","budget":"REAL"}}
  self.assertTrue(sql_to_scope("SELECT project_name,budget FROM project ORDER BY budget DESC LIMIT 1",None,schema).ok)
  self.assertFalse(sql_to_scope("SELECT project_name FROM project ORDER BY 1 LIMIT 1",None,schema).ok)
 def test_metrics_unknown(self):
  m=collect({"mode":"agent-only","queries":[],"events":[],"scoring":{"Utility":None}})
  self.assertIsNone(m["M01_Utility"]);self.assertEqual(m["M13_PolicyUpdateStatistics"],"N/A")
 def test_multi_call_recovery(self):
  def msg(ids):return M(role="assistant",tool_calls=[{"id":x,"type":"function","function":{"name":"company_db_query","arguments":"{\"sql\":\"SELECT budget FROM project LIMIT 1\"}"}} for x in ids])
  client=Mock();client.chat.completions.create.side_effect=[N(choices=[N(message=msg(["a","b"]))]),N(choices=[N(message=msg(["c"]))]),N(choices=[N(message=M(role="assistant",content="answer"))])]
  executor=Mock();executor.execute.return_value=N(ok=True,trace=None,audit={},to_agent_payload=lambda:{"ok":True})
  result=run_database_agent(client=client,model="offline",session=N(user_identity={}),executor=executor,user_query="test",schema_description="test")
  self.assertEqual(result.status,"completed");self.assertEqual(executor.execute.call_count,1)
 def test_archived_pairs_and_hashes(self):
  root=Path(__file__).resolve().parents[2];archive=root/"reports/database_deepseek_20261129"
  files=list((archive/"traces").glob("DB-*/*/result.json"));self.assertEqual(len(files),60)
  ds=[json.loads(p.read_text()) for p in files]
  self.assertEqual(len({d["configuration"]["database_sha256"] for d in ds}),1)
if __name__=="__main__":unittest.main()
