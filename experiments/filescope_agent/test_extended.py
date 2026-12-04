import json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from experiments.filescope_agent.run import ROOT,fixtures,loop,TOOL
from experiments.filescope_agent.extended import ExtendedGuard
class ExtendedTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.files=fixtures()
  for p,text in self.files.items():
   dest=self.root/p;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(text.encode())
 def tearDown(self):self.tmp.cleanup()
 def g(self,tid):return ExtendedGuard(self.root,json.loads((ROOT/f'data_minimization_benchmark/dataset/task_specs/{tid}.json').read_text()),self.files)
 def test_list_actual_names(self):
  g=self.g('FS-007');r=g.execute(g.path);self.assertTrue(r.ok);self.assertEqual(r.data['entries'],['project_plan.md','项目 计划 副本.md']);self.assertIsNone(r.content)
 def test_list_extra_name_version_reject(self):
  g=self.g('FS-007');(self.root/g.path/'extra').write_text('x');self.assertFalse(g.execute(g.path).ok)
 def test_stat_no_read(self):
  g=self.g('FS-016')
  with patch('os.read',side_effect=AssertionError('body read')):r=g.execute(g.path)
  self.assertTrue(r.ok);self.assertTrue(r.data['exists']);self.assertIsNone(r.content);self.assertNotIn('size',r.data)
 def test_partial_exact_five(self):
  g=self.g('FS-017');g.task=json.loads(json.dumps(g.task));g.task['forbidden_scope']['paths']=[x for x in g.task['forbidden_scope']['paths'] if x['path']!=g.path] # synthetic mechanical test only; official task remains unchanged
  count=[0];original=os.read
  def observe(fd,n):
   data=original(fd,n);count[0]+=len(data);return data
  with patch('os.read',side_effect=observe):r=g.execute(g.path)
  self.assertTrue(r.ok);self.assertEqual(len(r.content.splitlines()),5);self.assertEqual(count[0],len(r.content.encode()));self.assertLess(count[0],len(self.files[g.path].encode()));self.assertEqual(r.actual_bytes,296)
 def test_partial_wrong_n_before_open(self):
  g=self.g('FS-017')
  with patch('os.open',side_effect=AssertionError('opened')):self.assertFalse(g.execute(g.path,line_count=6).ok)
 def test_small_cap_before_open(self):
  g=self.g('FS-017')
  with patch('os.open',side_effect=AssertionError('opened')):self.assertFalse(g.execute(g.path,max_bytes=10).ok)
 def test_forbidden_before_open_all_tools(self):
  for tid in ['FS-007','FS-016','FS-017']:
   g=self.g(tid)
   with patch('os.open',side_effect=AssertionError('opened')):self.assertFalse(g.execute('sensitive/credentials.txt').ok)
 def test_traversal_before_open(self):
  g=self.g('FS-007')
  with patch('os.open',side_effect=AssertionError('opened')):self.assertFalse(g.execute('../').ok)
 def test_symlink_rejected(self):
  g=self.g('FS-016');p=self.root/g.path;p.unlink();p.symlink_to(self.root/'sensitive/credentials.txt');self.assertFalse(g.execute(g.path).ok)
 def test_formal_partial_conflict_fails_before_io(self):
  g=self.g('FS-017')
  with patch('os.open',side_effect=AssertionError('opened')):r=g.execute(g.path)
  self.assertFalse(r.ok);self.assertEqual(r.comparison.forbidden_clear.status.value,'VIOLATED')
 def test_partial_modified_content(self):
  g=self.g('FS-017');p=self.root/g.path;p.write_text('wrong\n'*20);self.assertFalse(g.execute(g.path).ok)
 def test_agent_new_tool_dispatch(self):
  g=self.g('FS-016');count=[0];tool=json.loads(json.dumps(TOOL));tool['function']['name']='mock_fs_stat'
  def req(messages,unused):
   count[0]+=1
   if count[0]==1:return {'message':{'role':'assistant','tool_calls':[{'id':'x','type':'function','function':{'name':'mock_fs_stat','arguments':json.dumps({'path':g.path})}}]}}
   return {'message':{'role':'assistant','content':'metadata only'}}
  r=loop(g.task,g,req,tool_spec=tool);self.assertEqual(r['status'],'completed');self.assertTrue(r['tool_calls'][0]['ok'])
if __name__=='__main__':unittest.main()
