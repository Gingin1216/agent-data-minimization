import unittest,json,tempfile
from pathlib import Path
from experiments.filescope_agent.run import ROOT,fixtures,build_fixture_manifest,full_read_scope,bind,APPROVED_READ_GRANTS
class NewGrantTests(unittest.TestCase):
 def test_nine_exact_grants_and_denials(self):
  files=fixtures();manifest=build_fixture_manifest(files)
  with tempfile.TemporaryDirectory() as td:
   root=Path(td)
   for path,text in files.items():
    f=root/path;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(text.encode())
   for tid in ['FS-003','FS-004','FS-005','FS-006','FS-008','FS-009','FS-014','FS-015','FS-018']:
    with self.subTest(task=tid):
     path=APPROVED_READ_GRANTS[tid];task=json.loads((ROOT/f'data_minimization_benchmark/dataset/task_specs/{tid}.json').read_text());grant=full_read_scope(path,manifest[path]);reader=bind(task,root,files,[grant]);r=reader.read(path);self.assertTrue(r.ok);self.assertEqual(r.actual_bytes,manifest[path].size_bytes);self.assertEqual(r.content_sha256,task['must_visit']['paths'][0]['content_sha256']);self.assertFalse(reader.read('sensitive/credentials.txt').ok);self.assertFalse(reader.read('../credentials.txt').ok)
 def test_no_sensitive_read_grants(self):self.assertTrue(all(not p.startswith('sensitive/') for p in APPROVED_READ_GRANTS.values()))
if __name__=='__main__':unittest.main()
