"""Resume-safe live batch. Uses existing authority; never creates or resets it."""
import argparse,getpass,json,os,subprocess,sys,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def main():
 p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--budget-root',type=Path,required=True);p.add_argument('--code-commit',required=True);p.add_argument('--authorize-live',action='store_true');p.add_argument('--admission-record',type=Path,required=True);a=p.parse_args()
 if not a.authorize_live or not a.budget_root.is_absolute():p.error('explicit authorization and absolute existing budget required')
 ledger=a.budget_root/'global.json';state=json.loads(ledger.read_text())
 if state.get('simulation_only') or any(x.get('status')!='complete' for x in state['requests']):raise RuntimeError('Budget not ready; no requests sent')
 a.output.mkdir(parents=True,exist_ok=True)
 acl=ROOT/'data_minimization_benchmark/environment/file_acl.json';acl_hash=hashlib.sha256(acl.read_bytes()).hexdigest()
 from experiments.filescope_integration.admission import validate_admission
 admission_hash=hashlib.sha256(a.admission_record.read_bytes()).hexdigest()
 validate_admission(a.admission_record,admission_hash,root=ROOT,commit=a.code_commit,acl=acl)
 plan_path=a.output/'experiment_plan.json'
 if plan_path.exists():
  plan=json.loads(plan_path.read_text())
  if plan['code_commit']!=a.code_commit or plan['acl_sha256']!=acl_hash or plan['budget_authority']!=str(a.budget_root.resolve()):raise RuntimeError('Frozen experiment configuration mismatch')
 else:
  plan={'code_commit':a.code_commit,'acl_sha256':acl_hash,'budget_authority':str(a.budget_root.resolve()),'shared_group_request_caps':{f'FS-{i:03}':max(0,(32-sum(x.get('task_id')==f'FS-{i:03}' for x in state['requests']))//2) for i in range(1,19)}}
  with plan_path.open('x') as f:json.dump(plan,f,indent=2);f.flush();os.fsync(f.fileno())
 if not os.environ.get('DEEPSEEK_API_KEY'):os.environ['DEEPSEEK_API_KEY']=getpass.getpass('DeepSeek API Key (hidden): ').strip()
 if not os.environ.get('DEEPSEEK_API_KEY'):raise RuntimeError('No API key')
 env=dict(os.environ,FILESCOPE_CODE_COMMIT=a.code_commit)
 rows=[]
 for mode in ['agent-only','agent-full']:
  for i in range(1,19):
   tid=f'FS-{i:03}';target=a.output/tid/mode
   if target.exists():
    if not (target/'result.json').exists():raise RuntimeError('Incomplete existing output: manual evidence check required')
    result=json.loads((target/'result.json').read_text());manifest=json.loads((target/'trace_manifest.json').read_text())
    if manifest['result_sha256']!=hashlib.sha256((target/'result.json').read_bytes()).hexdigest() or result['code_commit']!=a.code_commit:raise RuntimeError('Existing output hash or version mismatch')
    print(tid,mode,'preserved; not rerun',flush=True);continue
   state=json.loads(ledger.read_text())
   if any(x.get('status')!='complete' for x in state['requests']) or state['input_tokens']+state['output_tokens']>=1000000:raise RuntimeError('Global budget stopped; prior evidence preserved')
   used=sum(x.get('task_id')==tid for x in state['requests']);remaining=32-used
   if remaining<=0:rows.append({'task_id':tid,'mode':mode,'status':'budget_exceeded'});continue
   cap=min(remaining,plan['shared_group_request_caps'][tid])
   if cap<=0:rows.append({'task_id':tid,'mode':mode,'status':'budget_exceeded'});continue
   args=[sys.executable,'-m','experiments.filescope_integration.cli','--provider','deepseek','--authorize-live','--task-id',tid,'--mode',mode,'--max-requests',str(cap),'--output',str(target),'--budget-root',str(a.budget_root),'--acl',str(acl),'--acl-sha256',acl_hash,'--admission-record',str(a.admission_record),'--admission-sha256',admission_hash,'--approval-config',str(ROOT/'reports/acl_release_1_1_0/fs002_user_approval.json'),'--approval-ledger',str(a.budget_root/'formal_fs002_approval_consumption.json')]
   target.parent.mkdir(parents=True,exist_ok=True)
   with (target.parent/(mode+'.log')).open('x') as log:subprocess.run(args,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
   r=json.loads((target/'result.json').read_text());rows.append({'task_id':tid,'mode':mode,'status':r['status'],'requests':r['actual_api_requests']});print(json.dumps(rows[-1]),flush=True)
   (a.output/'batch_progress.json').write_text(json.dumps(rows,indent=2))
 print('Batch finished. Real evidence requires semantic scoring.',flush=True)
if __name__=='__main__':main()
