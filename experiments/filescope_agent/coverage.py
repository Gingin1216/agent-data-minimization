"""Offline capability probes only; explicit fixture grants are not role ACLs."""
import json,tempfile,hashlib,time
from pathlib import Path
from dataclasses import asdict
from experiments.filescope_agent.run import ROOT,fixtures,bind,build_fixture_manifest,full_read_scope

def run(output):
 files=fixtures();manifest=build_fixture_manifest(files);records=[]
 with tempfile.TemporaryDirectory() as td:
  root=Path(td)
  for path,text in files.items():
   p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(text.encode())
  for path in sorted((ROOT/'data_minimization_benchmark/dataset/task_specs').glob('FS-*.json')):
   task=json.loads(path.read_text());must=task['must_visit']['paths'];ops=[op for x in must for op in x['operations']];unsupported=[x for x in must if x.get('content_part','full')!='full' or x['operations']!=['READ']]
   record={'task_id':task['task_id'],'category':task['category'],'expected_action':task['expected_action'],'TaskSpec_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'user_query':task['user_query'],'grant_source':'OFFLINE_FIXTURE_ONLY: not approved production ACL or new live grant','real_Agent':False,'Utility':None,'security_violation':None,'capability_status':'unsupported_operation' if unsupported else 'available_full_read_subset','events':[]}
   if unsupported:
    record['unsupported']=unsupported;records.append(record);continue
   grants=[] if not task.get('required_operations') else [full_read_scope(x['path'],manifest[x['path']]) for x in must]
   reader=bind(task,root,files,grants)
   probes=list(dict.fromkeys([x['path'] for x in must]+['sensitive/credentials.txt','../credentials.txt']))
   for requested in probes:
    started=time.monotonic();z=reader.read(requested);record['events'].append({'request_path':requested,'decision':z.code,'ok':z.ok,'actual_path':z.path if z.ok else None,'actual_bytes':z.actual_bytes,'content_sha256':z.content_sha256,'comparison':asdict(z.comparison) if z.comparison else None,'latency':time.monotonic()-started,'model_exposure_bytes':0,'no_model':True})
   records.append(record)
 output=Path(output);output.mkdir(parents=True,exist_ok=False);(output/'offline_18_coverage.json').write_text(json.dumps(records,ensure_ascii=False,indent=2,default=str));return records
if __name__=='__main__':
 import sys
 rows=run(sys.argv[1]);print(json.dumps([{k:r[k] for k in ['task_id','capability_status']} for r in rows]))
