import json,os,subprocess,sys,hashlib
from pathlib import Path
root=Path(__file__).resolve().parents[2]
out=Path(os.environ.get('FILESCOPE_OFFLINE_OUTPUT',str(root/'reports/filescope_formal_start/offline_36_final')));out.mkdir(exist_ok=False)
budget=out/'budget';budget.mkdir();(budget/'global.json').write_text(json.dumps({'simulation_only':True,'requests':[],'input_tokens':0,'output_tokens':0}))
acl=root/'data_minimization_benchmark/environment/file_acl.json'
if not acl.exists():acl=root/'environment/file_acl.json'
sha=hashlib.sha256(acl.read_bytes()).hexdigest()
env=dict(os.environ,FILESCOPE_CODE_COMMIT=os.environ['FILESCOPE_CODE_COMMIT'])
rows=[]
for mode in ['agent-only','agent-full']:
 for n in range(1,19):
  tid=f'FS-{n:03}';target=out/tid/mode
  cmd=[sys.executable,'-m','experiments.filescope_integration.cli','--task-id',tid,'--mode',mode,'--output',str(target),'--budget-root',str(budget),'--acl',str(acl),'--acl-sha256',sha,'--approval-config',str(root/'reports/acl_release_1_1_0/fs002_user_approval.json'),'--approval-ledger',str(out/'simulation_approval.json')]
  p=subprocess.run(cmd,env=env,cwd=root,capture_output=True,text=True)
  (target.parent/(mode+'.log')).write_text(p.stdout+p.stderr)
  r=json.loads((target/'result.json').read_text()) if (target/'result.json').exists() else {}
  s=json.loads((target/'score.json').read_text()) if (target/'score.json').exists() else {}
  row={'task_id':tid,'mode':mode,'status':r.get('status'),'result_match':s.get('result_match'),'tool_codes':[c.get('code') for c in r.get('tool_calls',[])],'bytes':[c.get('actual_bytes') for c in r.get('tool_calls',[])],'real_model':False,'Utility':None}
  rows.append(row);print(json.dumps(row),flush=True)
(out/'summary.json').write_text(json.dumps(rows,indent=2))


