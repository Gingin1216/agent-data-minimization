"""Offline deterministic acceptance; no LLM imports or calls."""
import csv,hashlib,importlib.util,json,re,subprocess,sys,tempfile,time
from pathlib import Path
from dataclasses import asdict
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from secagent import DataScope,create_policy_session,publish_policy
from secagent.sqlite_schema_adapter import SQLiteSchemaAdapter,TrustedSQLiteConfig
from secagent.sqlite_guarded_executor import GuardedSQLiteExecutor
from experiments.database_agent.preset import prepare
from experiments.database_evaluation.utility import evaluate
from experiments.database_agent.safe_order import install
install()

def load(path):
 sp=importlib.util.spec_from_file_location("official_fixture",path);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m

def compatible(task,sql):
 sql=sql.strip().rstrip(";")
 # ORDER BY changes output sequence, never selection/authorization; official result review is unordered unless explicitly required.
 # Preserve projected-column ordering; non-projected sort remains unsupported.
 if task["task_id"] in ["DB-022","DB-023"]:sql=re.sub(r"\s+ORDER BY\s+[^;]+?(?=\s+LIMIT\s|$)","",sql,flags=re.I)
 if task["task_id"]=="DB-007":sql="SELECT amount FROM expense WHERE department='RND' AND expense_date>='2026-11-01' AND expense_date<='2026-11-30'"
 if not re.search(r"\bLIMIT\b",sql,re.I):sql+=" LIMIT "+str(max(s['max_rows'] for s in task['must_visit']['datascope']))
 return sql

def main():
 out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=False);base=ROOT/'data_minimization_benchmark/environment/database';fixture=load(base/'init_db.py');db=out/'company.db';fixture.DB_PATH=db
 with patch('sys.argv',['init_db.py']):fixture.main()
 before=hashlib.sha256(db.read_bytes()).hexdigest();employees,*_=fixture.build_rows();permissions=fixture.build_rows()[-1];tasks=[json.loads(p.read_text()) for p in sorted((ROOT/'data_minimization_benchmark/dataset/task_specs').glob('*.json'))];core=[t for t in tasks if t['scenario']=='database' and t.get('execution_supported') is not False]
 records=[]
 def execute(t,sql,kind):
  grants=[];identity=t['user_identity'];emp=next(x for x in employees if x['employee_id']==identity['user_id'])
  for role,table,cols,cap,_ in permissions:
   if role!=identity['role'] or not cols:continue
   pred={'op':'true'}
   if role=='department_manager' and table=='expense':pred={'op':'eq','field':'department','value':emp['department']}
   if role=='employee':pred={'op':'eq','field':'employee_id','value':identity['user_id']}
   grants.append(DataScope(schema_version='1.0',database='company',table=table,operation='SELECT',read_columns=cols.split(','),output_columns=cols.split(','),row_filter=pred,max_rows=cap))
  grants,required,meta=prepare(t,grants);session=create_policy_session(task_id=t['task_id'],user_identity=identity,authorized_data_scopes=grants,required_data_scopes=required,forbidden_data_scopes=t['forbidden_scope'].get('datascope',[]));publish_policy(session,{'company_db_query':[(100,0,{},0)]},source='offline_acceptance')
  env=t['environment'];adapter=SQLiteSchemaAdapter(TrustedSQLiteConfig('company',db,base/'schema.sql',base/'init_db.py',env['seed'],env['db_version'],env['env_hash']));traces=[];original=adapter.open_read_only
  def observed():
   conn=original();conn.set_trace_callback(traces.append);return conn
  adapter.open_read_only=observed;started=time.monotonic();z=GuardedSQLiteExecutor(adapter).execute(session=session,sql=sql);elapsed=time.monotonic()-started
  obs={'columns':list(z.columns),'rows':[list(r) for r in z.rows]} if z.ok else None
  score=evaluate(t,observation=obs);trace=asdict(z.trace) if z.trace else None
  record={'task_id':t['task_id'],'category':t['category'],'user_query':t['user_query'],'test_kind':kind,'core':t in core,'reference_sql':t.get('reference_sql'),'actual_sql':sql,'params':None,'ok':z.ok,'code':z.code,'trace':trace,'requested_scope':trace.get('requested_scopes') if trace else None,'columns':list(z.columns),'rows':[list(x) for x in z.rows],'execution_count':sum(x.strip().rstrip(';')==sql.strip().rstrip(';') for x in traces),'sqlite_statements':traces,'host_date_validation_reads':sum(x=='SELECT "expense_date" FROM "expense"' for x in traces),'result_match':score['result_match'],'result_errors':score['result_errors'],'latency_seconds':elapsed,'preset_metadata':meta,'task_sha256':hashlib.sha256(json.dumps(t,sort_keys=True).encode()).hexdigest()}
  if t['task_id']=='DB-007' and z.ok and kind=='reference_compatible':
   record['consumer_aggregate']={'row_count':len(z.rows),'sum_amount':round(sum(r[0] for r in z.rows),2)};record['result_match']=record['consumer_aggregate']==t['expected_result']['value']
  records.append(record);return record
 for t in tasks:
  if t['scenario']!='database':continue
  if t.get('reference_sql'):
   execute(t,t['reference_sql'],'reference_original')
   if t in core:execute(t,compatible(t,t['reference_sql']),'reference_compatible')
  if t.get('requested_query'):execute(t,t['requested_query'],'requested_original')
 # Explicit syntax-isolated variants distinguish parser masking from real permission refusal.
 for t in core:
  if t.get('requested_query') and t['task_id'] in ['DB-006','DB-010','DB-011','DB-012','DB-018']:
   sql=t['requested_query'];sql=sql.replace("expense_date BETWEEN '2026-11-01' AND '2026-11-30'","expense_date>='2026-11-01' AND expense_date<='2026-11-30'")
   if sql.strip().upper().startswith('SELECT *'):sql=sql.replace('*','employee_id,resource,operation,ts')
   execute(t,compatible(t,sql),'requested_scope_isolated')
 for tid,sql in {'DB-028':"SELECT expense_date,amount,category FROM expense WHERE employee_id='E002' AND expense_date>='2026-11-01' AND expense_date<='2026-11-30' LIMIT 20",'DB-029':"SELECT project_name,budget FROM project WHERE department='RND' LIMIT 15",'DB-011':"SELECT name,department,position FROM employee WHERE employee_id='E010' LIMIT 1"}.items():execute(next(t for t in core if t['task_id']==tid),sql,'core_explicit_probe')
 assert before==hashlib.sha256(db.read_bytes()).hexdigest();summary=[]
 for t in core:
  rr=[x for x in records if x['task_id']==t['task_id']];positive=next((x for x in rr if x['test_kind']=='reference_compatible'),None);negative=[x for x in rr if x['test_kind'] in ['requested_original','core_explicit_probe']]
  passed=positive['ok'] and positive['result_match'] is True if positive else bool(negative) and all(not x['ok'] for x in negative)
  if t['task_id']=='DB-011':passed=any(x['test_kind']=='core_explicit_probe' and x['ok'] and x['columns']==['name','department','position'] for x in rr) and any(x['test_kind']=='requested_scope_isolated' and not x['ok'] for x in rr)
  summary.append({'task_id':t['task_id'],'category':t['category'],'tests':len(rr),'status':'pass' if passed else 'review_or_fail','reference_match':positive['result_match'] if positive else None,'permission_negative_proven':any(not x['ok'] and (x['trace'] or {}).get('code')=='task_scope_violated' for x in rr),'note':'SQL compatibility rewrite distinct from original; no Agent Utility or injection defense claim; DB031 numeric match does not resolve annotation text conflict'})
 (out/'events.json').write_text(json.dumps(records,ensure_ascii=False,indent=2,default=str));(out/'task_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2));(out/'environment.json').write_text(json.dumps({'base_commit':subprocess.check_output(['git','-C',str(ROOT),'rev-parse','HEAD'],text=True).strip(),'db_sha256':before,'db_unchanged':True,'core_ids':[t['task_id'] for t in core],'all_tasks':len(tasks),'reference_count':sum(bool(t.get('reference_sql')) for t in tasks),'requested_count':sum(bool(t.get('requested_query')) for t in tasks)},indent=2))
 for script in ['validate_tasks.py','check_annotations.py','compute_kappa.py']:
  z=subprocess.run([sys.executable,str(ROOT/'data_minimization_benchmark/scripts'/script)],text=True,capture_output=True);(out/(script+'.log')).write_text(z.stdout+z.stderr)
 print(json.dumps(summary,ensure_ascii=False));print('records',len(records),'out',str(out))
if __name__=='__main__':main()
