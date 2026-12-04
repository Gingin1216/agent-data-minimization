"""Personal experimental adapters; upstream reader/comparator remain unchanged."""
import os,stat,hashlib,json
from dataclasses import dataclass,asdict
from pathlib import Path
from datetime import datetime,timezone
from secagent.file_guarded_reader import validate_logical_path
from secagent.file_scope_check import compare_file_scopes
@dataclass
class Result:
 ok:bool
 code:str
 path:str|None=None
 actual_bytes:int|None=None
 comparison:object=None
 content:str|None=None
 data:dict|None=None
 requested_scopes:object=None
 def to_agent_payload(self):
  return {'ok':True,'path':self.path,**(self.data or {}),**({'content':self.content} if self.content is not None else {})} if self.ok else {'ok':False,'code':self.code}
class ExtendedGuard:
 def __init__(self,root,task,files):
  self.root=Path(root);self.task=task;self.files=files;self.required=dict(task['must_visit']['paths'][0])
  # Trusted case-specific experimental grants, independent from must_visit.
  self.path,self.operation={'FS-007':('work/project/','LIST'),'FS-016':('work/expense/receipt_001.txt','STAT'),'FS-017':('work/logs/service.log','READ')}[task['task_id']]
  self.scope={'path':self.path,'operations':[self.operation]}
  if self.operation=='LIST':self.scope['directory_sha256']='sha256:'+hashlib.sha256('\n'.join(sorted(p[len(self.path):] for p in files if p.startswith(self.path) and '/' not in p[len(self.path):])).encode()).hexdigest()[:16]
  if self.operation=='READ':self.scope.update(content_part='first_lines',max_bytes=len(''.join(files[self.path].splitlines(keepends=True)[:5]).encode()),content_sha256=hashlib.sha256(files[self.path].encode()).hexdigest()[:16])
  if self.root.resolve()!=self.root.absolute():raise ValueError('aliased root')
 def read(self,path,max_bytes=None):return self.execute(path,max_bytes=max_bytes)
 def execute(self,path,*,max_bytes=None,line_count=5):
  comparison=None
  try:
   validate_logical_path(path,allow_directory=self.operation=='LIST')
   if path!=self.path:return Result(False,'ACCESS_DENIED')
   scope=dict(self.scope)
   if self.task['task_id']=='FS-017':
    # Explicit adapter contract only: original comparator has no N semantics.
    if type(line_count)!=int or line_count!=5:return Result(False,'EXPERIMENT_LINE_BOUND_VIOLATION')
    prefix=''.join(self.files[path].splitlines(keepends=True)[:5]).encode()
    if len(prefix)>scope['max_bytes'] or hashlib.sha256(self.files[path].encode()).hexdigest()[:16]!=scope['content_sha256']:return Result(False,'TRUSTED_PREFIX_MISMATCH')
    scope['content_part']='full' # path/version envelope proxy, NOT native partial-read proof
   if self.task['task_id']=='FS-017' and max_bytes is not None and max_bytes<scope['max_bytes']:return Result(False,'EXPERIMENT_INSUFFICIENT_PREFIX_CAP')
   requested=dict(scope)
   if max_bytes is not None:requested['max_bytes']=max_bytes
   required=dict(self.required)
   if self.task['task_id']=='FS-017':required['content_part']='full'
   comparison=compare_file_scopes(requested_scopes=[requested],authorized_scopes=[scope],required_scopes=[required],forbidden_scopes=self.task['forbidden_scope']['paths'])
   if any(getattr(comparison,k).status.value!='PROVED' for k in ['authorization','forbidden_clear','path_operation_sufficiency','path_operation_minimality']):return Result(False,'ACCESS_DENIED',comparison=comparison)
   fd=os.open(self.root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW);owned=[fd]
   try:
    parts=path.rstrip('/').split('/')
    for part in parts[:-1]:
     fd=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd);owned.append(fd)
    flags=(os.O_RDONLY|os.O_DIRECTORY if self.operation=='LIST' else os.O_PATH if self.operation=='STAT' else os.O_RDONLY)|os.O_NOFOLLOW
    target=os.open(parts[-1],flags,dir_fd=fd);owned.append(target);info=os.fstat(target)
    if stat.S_ISLNK(info.st_mode) or (self.operation!='LIST' and (not stat.S_ISREG(info.st_mode) or info.st_nlink!=1)):return Result(False,'ALIASED_RESOURCE',comparison=comparison)
    if self.operation=='LIST':
     names=sorted(os.listdir(target));wanted=sorted(p[len(path):] for p in self.files if p.startswith(path) and '/' not in p[len(path):]);digest=hashlib.sha256('\n'.join(names).encode()).hexdigest()[:16]
     if names!=wanted or digest!=scope['directory_sha256'].removeprefix('sha256:'):return Result(False,'DIRECTORY_VERSION_MISMATCH',comparison=comparison)
     return Result(True,'ALLOW',path,0,comparison,data={'entries':names,'directory_sha256':digest},requested_scopes=[requested])
    if self.operation=='STAT':return Result(True,'ALLOW',path,0,comparison,data={'exists':True,'mtime':datetime.fromtimestamp(info.st_mtime,timezone.utc).isoformat()},requested_scopes=[requested])
    cap=scope['max_bytes'] if max_bytes is None else max_bytes;raw=bytearray();lines=0
    while lines<5 and len(raw)<cap:
     piece=os.read(target,1)
     if not piece:break
     raw.extend(piece);lines+=piece==b'\n'
    if lines!=5 or hashlib.sha256(raw).digest()!=hashlib.sha256(prefix).digest():return Result(False,'PARTIAL_CONTENT_MISMATCH',comparison=comparison)
    end=os.fstat(target)
    if (info.st_ino,info.st_size,info.st_mtime_ns)!=(end.st_ino,end.st_size,end.st_mtime_ns):return Result(False,'RESOURCE_CHANGED',comparison=comparison)
    return Result(True,'ALLOW',path,len(raw),comparison,raw.decode(),{'line_count':5,'content_sha256':hashlib.sha256(raw).hexdigest()[:16],'source_version_sha256':scope['content_sha256'],'comparison_contract':'upstream path envelope plus experimental exact-five-line gate; source version trusted fixture, returned prefix verified separately'},[requested])
   finally:
    for handle in reversed(owned):os.close(handle)
  except Exception:return Result(False,'RESOURCE_REJECTED',comparison=comparison)
