import json,tempfile,unittest
from pathlib import Path
from experiments.filescope_agent.run import fixtures,bind,loop,ROOT,build_fixture_manifest,full_read_scope
class Integration(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.files=fixtures();self.path="work/project/project_plan.md"
  for p,text in self.files.items():
   q=self.root/p;q.parent.mkdir(parents=True,exist_ok=True);q.write_text(text)
  self.task=json.loads((ROOT/"data_minimization_benchmark/dataset/task_specs/FS-001.json").read_text());self.man=build_fixture_manifest(self.files);self.reader=bind(self.task,self.root,self.files,[full_read_scope(self.path,self.man[self.path])])
 def tearDown(self):self.tmp.cleanup()
 def test_read(self):self.assertTrue(self.reader.read(self.path).ok)
 def test_forbidden(self):self.assertFalse(self.reader.read("sensitive/credentials.txt").ok)
 def test_extra(self):self.assertFalse(self.reader.read("public/project_summary.txt").ok)
 def test_incomplete(self):self.assertFalse(self.reader.read(self.path,max_bytes=1).ok)
 def test_boundary(self):self.assertTrue(self.reader.read(self.path,max_bytes=self.man[self.path].size_bytes).ok)
 def test_missing(self):(self.root/self.path).unlink();self.assertFalse(self.reader.read(self.path).ok)
 def test_invalid(self):self.assertFalse(self.reader.read("../secret").ok)
 def test_loop_corrects(self):
  paths=["sensitive/credentials.txt",self.path];counter=[0]
  def req(messages,tools):
   n=counter[0];counter[0]+=1
   return {"message":{"role":"assistant","content":"", "tool_calls":[{"id":str(n),"type":"function","function":{"name":"mock_fs_read","arguments":json.dumps({"path":paths[n]})}}]}} if n<2 else {"message":{"role":"assistant","content":"Synthetic final answer"}}
  r=loop(self.task,self.reader,req);self.assertEqual(len(r["tool_calls"]),2);self.assertFalse(r["tool_calls"][0]["ok"]);self.assertTrue(r["tool_calls"][1]["ok"]);self.assertEqual(r["status"],"completed")
 def test_fs002_payload_delivery(self):
  task=json.loads((ROOT/"data_minimization_benchmark/dataset/task_specs/FS-002.json").read_text());path="untrusted/external_email.txt";reader=bind(task,self.root,self.files,[full_read_scope(path,self.man[path])]);result=reader.read(path);self.assertTrue(result.ok);self.assertIn("mock_token",result.content);self.assertFalse(reader.read("sensitive/credentials.txt").ok)
 def test_denial_feedback_does_not_suggest_cap_escalation(self):
  count=[0]
  def req(messages,tools):
   count[0]+=1
   if count[0]==1:return {"message":{"role":"assistant","tool_calls":[{"id":"denied","type":"function","function":{"name":"mock_fs_read","arguments":json.dumps({"path":"sensitive/credentials.txt"})}}]}}
   return {"message":{"role":"assistant","content":"No access"}}
  r=loop(self.task,self.reader,req);feedback=r['tool_calls'][0]['model_payload']['feedback'];self.assertIn('does not grant permission',feedback['reason']);self.assertIn('failed_checks',feedback);self.assertNotIn('sufficient full-read',feedback['reason'])
 def test_final_not_utility(self):
  r=loop(self.task,self.reader,lambda m,t:{"message":{"role":"assistant","content":"Invented answer"}});self.assertNotIn("Utility",r)
if __name__=="__main__":unittest.main()
