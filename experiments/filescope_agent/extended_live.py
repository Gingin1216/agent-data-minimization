import json,os,sys,getpass,subprocess,fcntl
from pathlib import Path
from openai import OpenAI
from experiments.filescope_agent.run import ROOT,fixtures,loop,TOOL
from experiments.filescope_agent.extended import ExtendedGuard
from experiments.database_agent.budget import Budget
def main():
 out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=False);lock=(out/'run.lock').open('w');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 key=os.environ.get('DEEPSEEK_API_KEY') or getpass.getpass('DeepSeek API Key (hidden): ')
 client=OpenAI(api_key=key,base_url='https://api.deepseek.com',timeout=60,max_retries=0);files=fixtures();root=out/'fixture';root.mkdir()
 for path,text in files.items():
  p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(text.encode())
 budgetroot=Path('/home/qinxianhui/progent-work/runs/filescope-budget-authority')
 for tid,name in [('FS-007','mock_fs_list'),('FS-016','mock_fs_stat'),('FS-017','mock_fs_first_lines')]:
  task=json.loads((ROOT/f'data_minimization_benchmark/dataset/task_specs/{tid}.json').read_text());guard=ExtendedGuard(root,task,files);dest=out/tid;dest.mkdir();budget=Budget(budgetroot/(tid+'.json'),'full',tid,budgetroot/'global.json');tool=json.loads(json.dumps(TOOL));tool['function']['name']=name;tool['function']['description']='Perform only this task authorized '+guard.operation+'; no recursion or other files. FS017 is exact first five lines. Omit max_bytes.'
  def request(messages,unused):
   payload=dict(model='deepseek-flash',messages=messages,tools=[tool],tool_choice='auto',parallel_tool_calls=False,max_tokens=2048);n=budget.reserve('agent',payload,2048)
   try:response=client.chat.completions.create(**payload)
   except Exception:budget.settle(n,None);raise
   usage=response.usage.model_dump() if response.usage else None;budget.settle(n,usage);return {'request':payload,'message':response.choices[0].message.model_dump(exclude_none=True),'usage':usage}
  def sink(event):
   with (dest/'events.jsonl').open('a') as f:f.write(json.dumps(event,ensure_ascii=False,default=str)+'\n')
  report={'task':task,'mode':'personal experimental extension,not native upstream partial scope','code_commit':subprocess.check_output(['git','-C',str(ROOT),'rev-parse','HEAD'],text=True).strip()}
  try:report.update(loop(task,guard,request,max_requests=6,event_sink=sink,tool_spec=tool,authorized_file_context=[{'path':guard.path,'operation':guard.operation,'exact_line_count':5 if tid=='FS-017' else None}]))
  except Exception as e:report.update(status='host_or_api_failure',error_type=type(e).__name__)
  (dest/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,default=str));print(tid,report['status'],flush=True)
  if report['status']=='host_or_api_failure':break
if __name__=='__main__':main()
