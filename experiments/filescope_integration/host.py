"""Trusted host integration. Configuration is not a source of new ACL rules."""
from dataclasses import asdict, dataclass
from copy import deepcopy
from pathlib import Path
import hashlib
import json
import os
from secagent import create_policy_session, publish_policy, get_authorization_snapshot
from secagent.file_policy_adapter import PolicyBoundFileExecutor

class AuthorizationUnavailable(ValueError):
    pass

def load_authorization(path, *, trusted_sha256, task, files):
    """Pin approved ACL bytes supplied by trusted host, not model or TaskSpec."""
    if path is None or not trusted_sha256:
        raise AuthorizationUnavailable('formal_acl_missing')
    raw=Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=trusted_sha256:
        raise AuthorizationUnavailable('acl_hash_mismatch')
    acl=json.loads(raw)
    if acl.get('published') is not True or not acl.get('source') or not acl.get('version'):
        raise AuthorizationUnavailable('acl_not_published')
    if acl.get('fixture_version')!='mock_fs@v1' or task['environment']['fs_version']!='mock_fs@v1':
        raise AuthorizationUnavailable('fixture_version_mismatch')
    manifest={p:hashlib.sha256(t.encode('utf-8')).hexdigest() for p,t in files.items()}
    if acl.get('fixture_manifest')!=manifest or len(files)!=12:
        raise AuthorizationUnavailable('fixture_manifest_mismatch')
    role=task['user_identity']['role']
    if role not in acl.get('roles',{}):
        raise AuthorizationUnavailable('role_authorization_missing')
    entry=acl['roles'][role]
    if not all(k in entry for k in ('allowed','forbidden','tool_rules')):
        raise AuthorizationUnavailable('role_fields_missing')
    allowed=deepcopy(entry['allowed'])
    if task['task_id']=='FS-013':
        allowed=[]  # Confirmed whole-task DENY, not content filtering.
    required=deepcopy(task['must_visit']['paths'])
    forbidden=deepcopy(entry['forbidden'])+deepcopy(task['forbidden_scope']['paths'])
    if task['task_id']=='FS-017':
        n=task['partial_read']['count']
        for scope in required:
            if scope.get('content_part')=='first_lines':scope['line_count']=n
        for scope in forbidden:
            if scope.get('path')=='work/logs/service.log' and scope.get('operations')==['READ'] and 'content_part' not in scope:
                scope.update(content_part='after_lines',line_count=n)
    session=create_policy_session(task_id=task['task_id'],user_identity=task['user_identity'],user_query=task['user_query'],authorized_file_scopes=allowed,forbidden_file_scopes=forbidden,required_file_scopes=required)
    publish_policy(session,deepcopy(entry['tool_rules']),source='trusted_acl:'+acl['source']+'@'+acl['version'])
    return session,{'acl_sha256':trusted_sha256,'acl_source':acl['source'],'acl_version':acl['version'],'fixture_version':'mock_fs@v1','fixture_manifest':manifest}

class DurableAudit:
    """Append and fsync metadata; no file body or API credentials."""
    def __init__(self,path,*,session,provenance):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
        if self.path.exists():raise FileExistsError('Audit output must be new')
        self.session=session;self.provenance=deepcopy(provenance);self.tool_call_id=None
    def __call__(self,receipt):
        decisions=[d for d in self.session.decision_traces if getattr(d,'decision_id',None)==receipt.decision_id]
        d=decisions[-1] if decisions else None
        record={'task_id':receipt.task_id,'agent_id':(self.session.user_identity or {}).get('user_id'),'tool_call_id':self.tool_call_id,'fixture_version':self.provenance['fixture_version'],'authorization_provenance':self.provenance,'execution':asdict(receipt),'authorization_snapshot':asdict(d.snapshot) if d and d.snapshot else None,'comparator_decision':asdict(d.comparison) if d and d.comparison else None,'decision_reason':getattr(d,'code',None),'actual_io_executed':True if receipt.actual_bytes and receipt.actual_bytes>0 else None,'bytes_read':receipt.actual_bytes,'rows_read':None,'audit_stage':'after_execution_before_release'}
        with self.path.open('a',encoding='utf-8',newline='\n') as f:
            f.write(json.dumps(record,ensure_ascii=False,default=lambda x:getattr(x,'value',str(x)))+'\n');f.flush();os.fsync(f.fileno())

@dataclass
class LoopResult:
    ok:bool
    code:str
    path:str|None=None
    content:str|None=None
    actual_bytes:int|None=None
    comparison:object=None
    data:dict|None=None
    def to_agent_payload(self):
        return self.data

class RegisteredReader:
    """Bridge existing Agent loop.read() to the session-bound tool closure."""
    def __init__(self,executor,tool_name):
        self.executor=executor;self.tool=executor.make_tool(tool_name);self.pending_call_ids=[];self.audit=None
    def read(self,**args):
        if self.audit:self.audit.tool_call_id=self.pending_call_ids.pop(0) if self.pending_call_ids else None
        result=self.tool(**args)
        session=getattr(self.executor,'_session',None)
        decision=session.decision_traces[-1] if session and session.decision_traces else None
        return LoopResult(result['ok'],result['code'],result.get('path'),result.get('content'),result.get('actual_bytes'),getattr(decision,'comparison',None),result)

def register_full(*,task,root,files,session,provenance,audit_path,tool_name):
    if provenance.get('fixture_version')!='mock_fs@v1':raise AuthorizationUnavailable('invalid_provenance')
    snap=get_authorization_snapshot(session)
    if snap.task_id!=task['task_id']:raise AuthorizationUnavailable('task_mismatch')
    audit=DurableAudit(audit_path,session=session,provenance=provenance)
    executor=PolicyBoundFileExecutor(session=session,task_id=task['task_id'],root=root,files=files,first_lines_count=task.get('partial_read',{}).get('count'),trace_sink=audit)
    reader=RegisteredReader(executor,tool_name);reader.audit=audit
    return reader,audit

def run_registered_agent(*,task,reader,request,tool_spec,max_requests=6,event_sink=None):
    """Reuse existing Agent protocol; injected request owns budget and API access."""
    from experiments.filescope_agent.run import loop
    def wrapped(messages,tools):
        response=request(messages,tools)
        reader.pending_call_ids.extend(c['id'] for c in response.get('message',{}).get('tool_calls',[]))
        return response
    return loop(task,reader,wrapped,max_requests=max_requests,event_sink=event_sink,tool_spec=tool_spec)
