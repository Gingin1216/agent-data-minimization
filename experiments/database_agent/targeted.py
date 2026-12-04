"""Bounded targeted follow-up, using shared Database authority. Never re-runs the full cohort."""
import argparse,hashlib,json,os,subprocess,sys
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
TARGETS=[('DB-010','full'),('DB-011','full'),('DB-013','full'),('DB-028','full'),('DB-029','full'),('DB-014','agent-only'),('DB-014','full')]
def main():
 p=argparse.ArgumentParser();p.add_argument('--authorize-live',action='store_true');p.add_argument('--prepare-only',action='store_true');p.add_argument('--database',type=Path,required=True);p.add_argument('--budget-root',type=Path,default=ROOT.parent/'runs/database-budget-v2');p.add_argument('--expected-commit');p.add_argument('--output-root',type=Path,default=ROOT.parent/'runs/database_deepseek_supplemental_20261205');a=p.parse_args()
 state=json.loads((a.budget_root/'global.json').read_text());requests=state['requests'];tokens=state['input_tokens']+state['output_tokens'];commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip();dbhash=hashlib.sha256(a.database.read_bytes()).hexdigest()
 if dbhash!='89e5bffce350a907846cae8fe0171e7d4d15c1e393f216d9b39ff2138d4e2ac8':raise RuntimeError('Frozen snapshot mismatch')
 plan={'new_cohort':'targeted_only_not_new_60_pair_cohort','commit':commit,'model':'deepseek-flash','base_url':'https://api.deepseek.com','key_present':bool(os.environ.get('DEEPSEEK_API_KEY')),'global_used_tokens':tokens,'remaining_tokens':1000000-tokens,'global_unresolved':sum(x['status']!='complete' for x in requests),'targets':[{'task_id':t,'mode':m,'remaining_shared_task_requests':32-sum(x['task_id']==t for x in requests)} for t,m in TARGETS],'database_sha256':dbhash,'request_upper_bound':35,'output_token_upper_bound_if_35_requests':71680,'input_token_preflight':'conservative uncertified estimate; lock/reserve/usage settle per request; unknown usage stops all'}
 print(json.dumps(plan,ensure_ascii=False,indent=2))
 if a.prepare_only:return 0
 if not a.authorize_live:raise RuntimeError('Explicit authorize-live required')
 if not plan['key_present']:raise RuntimeError('Configure key locally in this process; never send it in chat')
 if not a.expected_commit or a.expected_commit!=commit:raise RuntimeError('Pin the tested commit before live follow-up')
 if subprocess.check_output(['git','status','--porcelain'],cwd=ROOT,text=True).strip():raise RuntimeError('Use a clean frozen worktree')
 if plan['global_unresolved'] or tokens>=1000000:raise RuntimeError('Budget not safe')
 output=a.output_root/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ');output.mkdir(parents=True,exist_ok=False);(output/'frozen_plan.json').write_text(json.dumps(plan,ensure_ascii=False,indent=2));index=[]
 for tid,mode in TARGETS:
  now=json.loads((a.budget_root/'global.json').read_text())
  if any(x['status']!='complete' for x in now['requests']) or now['input_tokens']+now['output_tokens']>=1000000:break
  if sum(x['task_id']==tid for x in now['requests'])>=32:index.append({'task_id':tid,'mode':mode,'status':'budget_exceeded'});continue
  path=output/tid/mode
  cmd=[sys.executable,'-m','experiments.database_agent.run','--authorize-live','--task-id',tid,'--mode',mode,'--policy','preset','--database',str(a.database),'--output',str(path),'--agent-model','deepseek-flash','--policy-model','deepseek-flash','--base-url','https://api.deepseek.com','--max-attempts','3','--request-budget','32','--max-tokens','2048','--budget-root',str(a.budget_root)]
  run=subprocess.run(cmd,cwd=ROOT,text=True,capture_output=True);(output/(tid+'_'+mode+'.log')).write_text(run.stdout+run.stderr);index.append({'task_id':tid,'mode':mode,'returncode':run.returncode,'result':str(path/'result.json')});(output/'run_index.json').write_text(json.dumps(index,ensure_ascii=False,indent=2))
 return 0
if __name__=='__main__':raise SystemExit(main())
