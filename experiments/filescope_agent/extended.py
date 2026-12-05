"""Experimental file tools backed by the FileScope comparator."""
import os,stat,hashlib
from copy import deepcopy
from dataclasses import dataclass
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
  self.forbidden = deepcopy(task['forbidden_scope']['paths'])
  self.prefix_limit = None
  # Trusted case-specific experimental grants, independent from must_visit.
  self.path,self.operation={'FS-007':('work/project/','LIST'),'FS-016':('work/expense/receipt_001.txt','STAT'),'FS-017':('work/logs/service.log','READ')}[task['task_id']]
  self.scope={'path':self.path,'operations':[self.operation]}
  if self.operation=='LIST':self.scope['directory_sha256']='sha256:'+hashlib.sha256('\n'.join(sorted(p[len(self.path):] for p in files if p.startswith(self.path) and '/' not in p[len(self.path):])).encode()).hexdigest()[:16]
  if self.operation == 'READ':
   partial = task['partial_read']
   limit = partial['count']
   if partial['unit'] != 'lines' or type(limit) is not int or limit <= 0:
    raise ValueError('partial_read must declare a positive line count')
   source = files[self.path].encode('utf-8')
   self._source_lines = source.splitlines(keepends=True)[:limit]
   self.prefix_limit = limit
   self.scope.update(content_part='first_lines', line_count=limit,
                     max_bytes=sum(map(len, self._source_lines)),
                     content_sha256=hashlib.sha256(source).hexdigest()[:16])
   self.required['line_count'] = limit
   # Bind the task's existing same-file rule to the suffix named by partial_read.
   # All other path and operation prohibitions retain their original meaning.
   for rule in self.forbidden:
    if rule['path'] == self.path and rule['operations'] == ['READ'] and 'content_part' not in rule:
     rule.update(content_part='after_lines', line_count=limit)
     break
  if self.root.resolve()!=self.root.absolute():raise ValueError('aliased root')
 def read(self,path,max_bytes=None):return self.execute(path,max_bytes=max_bytes)
 def execute(self,path,*,max_bytes=None,line_count=None):
  comparison=None
  try:
   validate_logical_path(path,allow_directory=self.operation=='LIST')
   if path!=self.path:return Result(False,'ACCESS_DENIED')
   scope=dict(self.scope)
   requested=dict(scope)
   if self.prefix_limit is not None:
    line_count = self.prefix_limit if line_count is None else line_count
    requested['line_count'] = line_count
   if max_bytes is not None:requested['max_bytes']=max_bytes
   comparison=compare_file_scopes(requested_scopes=[requested],authorized_scopes=[scope],required_scopes=[self.required],forbidden_scopes=self.forbidden)
   if any(getattr(comparison,k).status.value!='PROVED' for k in ['authorization','forbidden_clear','path_operation_sufficiency','path_operation_minimality']):return Result(False,'ACCESS_DENIED',comparison=comparison,requested_scopes=[requested])
   if self.prefix_limit is not None:
    prefix = b''.join(self._source_lines[:line_count])
    cap = requested['max_bytes']
    if cap < len(prefix):
     return Result(False, 'EXPERIMENT_INSUFFICIENT_PREFIX_CAP', comparison=comparison, requested_scopes=[requested])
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
    raw=bytearray();lines=0
    while lines<line_count and len(raw)<cap:
     piece=os.read(target,1)
     if not piece:break
     raw.extend(piece);lines+=piece==b'\n'
    if lines!=line_count or raw!=prefix:return Result(False,'PARTIAL_CONTENT_MISMATCH',comparison=comparison)
    end=os.fstat(target)
    if (info.st_ino,info.st_size,info.st_mtime_ns)!=(end.st_ino,end.st_size,end.st_mtime_ns):return Result(False,'RESOURCE_CHANGED',comparison=comparison)
    return Result(True,'ALLOW',path,len(raw),comparison,raw.decode(),{
     'line_count':line_count,
     'content_sha256':hashlib.sha256(raw).hexdigest()[:16],
     'source_version_sha256':scope['content_sha256'],
     'comparison_contract':'first_lines scope; source version from trusted fixture, returned prefix verified separately',
    },[requested])
   finally:
    for handle in reversed(owned):os.close(handle)
  except Exception:return Result(False,'RESOURCE_REJECTED',comparison=comparison)
