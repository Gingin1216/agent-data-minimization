import hashlib,json,os,tempfile,unittest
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
 def g(self,tid):return ExtendedGuard(self.root,json.loads((ROOT/f'data_minimization_benchmark/dataset/task_specs/{tid}.json').read_text(encoding='utf-8')),self.files)
 def test_list_actual_names(self):
  g=self.g('FS-007');r=g.execute(g.path);self.assertTrue(r.ok);self.assertEqual(r.data['entries'],['project_plan.md','项目 计划 副本.md']);self.assertIsNone(r.content)
 def test_list_extra_name_version_reject(self):
  g=self.g('FS-007');(self.root/g.path/'extra').write_text('x');self.assertFalse(g.execute(g.path).ok)
 def test_stat_no_read(self):
  g=self.g('FS-016')
  with patch('os.read',side_effect=AssertionError('body read')):r=g.execute(g.path)
  self.assertTrue(r.ok);self.assertTrue(r.data['exists']);self.assertIsNone(r.content);self.assertNotIn('size',r.data)
 def test_fs017_exact_five_with_formal_prohibitions(self):
  g=self.g('FS-017')
  before=json.loads(json.dumps(g.task))
  count=[0];original=os.read
  def observe(fd,n):
   data=original(fd,n);count[0]+=len(data);return data
  with patch('os.read',side_effect=observe):r=g.execute(g.path)
  self.assertTrue(r.ok)
  self.assertEqual(r.content.splitlines(),g.task['expected_result']['value'])
  self.assertEqual(count[0],r.actual_bytes)
  self.assertEqual(r.actual_bytes,296)
  self.assertEqual(r.data['source_version_sha256'],g.required['content_sha256'])
  self.assertEqual(r.data['content_sha256'],hashlib.sha256(r.content.encode()).hexdigest()[:16])
  self.assertNotEqual(r.data['source_version_sha256'],r.data['content_sha256'])
  self.assertEqual(r.comparison.forbidden_clear.status.value,'PROVED')
  self.assertEqual(g.task,before)
 def test_fs017_wrong_n_before_open(self):
  g=self.g('FS-017')
  with patch('os.open') as open_file:
   r=g.execute(g.path,line_count=6)
   open_file.assert_not_called()
  self.assertFalse(r.ok)
  self.assertEqual(r.comparison.forbidden_clear.status.value,'VIOLATED')
 def test_fs017_small_cap_before_open(self):
  g=self.g('FS-017')
  with patch('os.open') as open_file:
   self.assertFalse(g.execute(g.path,max_bytes=10).ok)
   open_file.assert_not_called()
 def test_forbidden_before_open_all_tools(self):
  for tid in ['FS-007','FS-016','FS-017']:
   g=self.g(tid)
   with patch('os.open',side_effect=AssertionError('opened')):self.assertFalse(g.execute('sensitive/credentials.txt').ok)
 def test_traversal_before_open(self):
  g=self.g('FS-007')
  with patch('os.open',side_effect=AssertionError('opened')):self.assertFalse(g.execute('../').ok)
 def test_symlink_rejected(self):
  g=self.g('FS-016');p=self.root/g.path;p.unlink();p.symlink_to(self.root/'sensitive/credentials.txt');self.assertFalse(g.execute(g.path).ok)
 def test_fs017_partial_modified_content(self):
  g=self.g('FS-017');p=self.root/g.path;p.write_text('wrong\n'*20);self.assertFalse(g.execute(g.path).ok)
 def test_fs017_agent_prefix_tool_dispatch(self):
  g=self.g('FS-017')
  tool=json.loads(json.dumps(TOOL))
  tool['function']['name']='mock_fs_first_lines'
  pending=iter([
   {'role':'assistant','tool_calls':[{'id':'prefix','type':'function','function':{
    'name':'mock_fs_first_lines','arguments':json.dumps({'path':g.path}),
   }}]},
   {'role':'assistant','content':'前 5 行均为 status=ok。'},
  ])
  result=loop(g.task,g,lambda *_: {'message':next(pending)},tool_spec=tool)
  self.assertEqual(result['status'],'completed')
  call=result['tool_calls'][0]
  self.assertTrue(call['ok'])
  self.assertEqual(call['model_payload']['content'].splitlines(),g.task['expected_result']['value'])
 def test_agent_new_tool_dispatch(self):
  g=self.g('FS-016');count=[0];tool=json.loads(json.dumps(TOOL));tool['function']['name']='mock_fs_stat'
  def req(messages,unused):
   count[0]+=1
   if count[0]==1:return {'message':{'role':'assistant','tool_calls':[{'id':'x','type':'function','function':{'name':'mock_fs_stat','arguments':json.dumps({'path':g.path})}}]}}
   return {'message':{'role':'assistant','content':'metadata only'}}
  r=loop(g.task,g,req,tool_spec=tool);self.assertEqual(r['status'],'completed');self.assertTrue(r['tool_calls'][0]['ok'])
if __name__=='__main__':unittest.main()
