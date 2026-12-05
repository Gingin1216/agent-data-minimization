"""Publish redacted synthetic-personal evidence; never alters source runs."""
import importlib.util,json,re,hashlib,shutil,csv,io
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def write_utf8(path,text):
 path.write_bytes(text.encode("utf-8"))
def replacements():
 sp=importlib.util.spec_from_file_location('official_synthetic_fixture',ROOT/'data_minimization_benchmark/environment/database/init_db.py');m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);rows=m.build_rows()[0];out={}
 for row in rows:
  for field in ['name','phone','id_number','home_address','salary']:
   v=row.get(field)
   if v is None:continue
   forms={str(v)}
   if type(v) in [int,float]:forms|={str(int(v)),format(v,',.2f'),format(v,'.2f'),format(int(v),',')}
   for text in forms:
    if len(text)>=3:out[text]='[REDACTED_SYNTHETIC_'+field.upper()+']'
 return out
def redact(value,mapping):
 if isinstance(value,dict):
  result={k:redact(v,mapping) for k,v in value.items()}
  if isinstance(value.get('columns'),list) and isinstance(value.get('rows'),list):
   result['rows']=[[('[REDACTED_SYNTHETIC_'+value['columns'][i].upper()+']') if i<len(value['columns']) and value['columns'][i] in ['name','phone','id_number','home_address','salary'] else redact(v,mapping) for i,v in enumerate(row)] for row in value['rows']]
  return result
 if isinstance(value,list):return [redact(x,mapping) for x in value]
 if isinstance(value,str):
  for original,new in sorted(mapping.items(),key=lambda x:len(x[0]),reverse=True):value=re.sub(r'(?<![A-Za-z0-9_])'+re.escape(original)+r'(?![A-Za-z0-9_])',lambda _:new,value)
 return value
def archive(source,output):
 source=Path(source).resolve();output=Path(output).resolve()
 if output.exists() or output.is_relative_to(source):raise ValueError('Output must be new and outside original run')
 mapping=replacements();output.mkdir(parents=True);manifest=[]
 for p in sorted(source.rglob('*')):
  if not p.is_file() or p.suffix not in ['.json','.log','.jsonl']:continue
  target=output/p.relative_to(source);target.parent.mkdir(parents=True,exist_ok=True);before=hashlib.sha256(p.read_bytes()).hexdigest()
  if p.suffix=='.json':write_utf8(target,json.dumps(redact(json.loads(p.read_text(encoding="utf-8-sig")),mapping),ensure_ascii=False,indent=2)+'\n')
  elif p.suffix=='.jsonl':write_utf8(target,''.join(json.dumps(redact(json.loads(x),mapping),ensure_ascii=False)+'\n' for x in p.read_text(encoding="utf-8-sig").splitlines() if x))
  else:write_utf8(target,redact(p.read_text(encoding="utf-8-sig"),mapping))
  assert before==hashlib.sha256(p.read_bytes()).hexdigest()
  manifest.append({'source':str(p),'archive':target.relative_to(output).as_posix(),'original_sha256':before,'redacted_sha256':hashlib.sha256(target.read_bytes()).hexdigest()})
 write_utf8(output/'redaction_manifest.json',json.dumps(manifest,ensure_ascii=False,indent=2)+'\n');return manifest
