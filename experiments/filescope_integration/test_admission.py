import hashlib,json,tempfile,unittest
from pathlib import Path
from experiments.filescope_integration.admission import validate_admission
class AdmissionTests(unittest.TestCase):
 def test_bound_source_and_commit(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);acl=root/'acl.json';acl.write_text('{}');source=root/'code.py';source.write_text('pass\n');record=root/'acceptance.json'
   data={'status':'PASS','code_commit':'a'*40,'acl_sha256':hashlib.sha256(acl.read_bytes()).hexdigest(),'sources':{'code.py':hashlib.sha256(source.read_bytes()).hexdigest()},'offline_protocol_runs':36,'failed_tests':0}
   record.write_text(json.dumps(data));digest=hashlib.sha256(record.read_bytes()).hexdigest()
   self.assertEqual(validate_admission(record,digest,root=root,commit='a'*40,acl=acl)['status'],'PASS')
   with self.assertRaises(ValueError):validate_admission(record,digest,root=root,commit='b'*40,acl=acl)
   source.write_text('changed')
   with self.assertRaises(ValueError):validate_admission(record,digest,root=root,commit='a'*40,acl=acl)
