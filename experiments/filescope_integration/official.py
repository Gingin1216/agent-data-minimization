"""Personal registration adapter for official ACL, read bridge and executor."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import hashlib,json
from secagent import create_policy_session
from secagent.file_acl import publish_file_acl
from secagent.file_guarded_reader import build_fixture_manifest
from secagent.file_policy_adapter import PolicyBoundFileExecutor,FileExecutionReceipt
from secagent.file_read_grant import issue_fs002_read_grant
from secagent.session_file_reader import SessionFileReader
from secagent.datascope_check import ScopeCheckStatus
from experiments.filescope_integration.host import DurableAudit,RegisteredReader,AuthorizationUnavailable

def register_official(*,task,root,files,acl_path,acl_sha256,tool_name,audit_path,allow_draft=False,offline_fs002_approval=False,approval_context=None,approval_ledger=None,simulation=False):
    if not acl_path or not acl_sha256:raise AuthorizationUnavailable('formal_acl_missing')
    raw=Path(acl_path).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=acl_sha256:raise AuthorizationUnavailable('acl_hash_mismatch')
    session=create_policy_session(task_id=task['task_id'],user_identity=task['user_identity'],user_query=task['user_query'])
    manifest=build_fixture_manifest(files)
    limits={'work/logs/service.log':5} if task['task_id']=='FS-017' else None
    try:
        snap=publish_file_acl(session,acl_path,task_spec=task,environment=task['environment'],manifest=manifest,rules={tool_name:[(1,0,{},0)]},allow_draft=allow_draft,partial_read_limits=limits)
    except ValueError as e:raise AuthorizationUnavailable(str(e)) from e
    provenance={'fixture_version':task['environment']['fs_version'],'acl_sha256':acl_sha256,'acl_published':json.loads(raw)['published'],'authorization_mode':'draft-offline' if allow_draft else 'published-acl-mechanism'}
    audit=DurableAudit(audit_path,session=session,provenance=provenance)
    grant=None
    if task['task_id']=='FS-002' and approval_context:
        from experiments.filescope_integration.approval import issue_approved
        grant=issue_approved(session,manifest,approval_context,approval_ledger,simulation=simulation)
    if task['task_id']=='FS-002' and offline_fs002_approval:
        if not allow_draft:raise AuthorizationUnavailable('offline_approval_cannot_enable_formal_run')
        grant=issue_fs002_read_grant(session,manifest=manifest,approval_id='offline-protocol-fixture-only',approved_by='offline-test-host',expected_version=snap.policy_version)
    executor=UnifiedExecutor(task=task,root=root,files=files,session=session,audit=audit,grant=grant)
    executor.approval_ledger=approval_ledger if approval_context else None
    reader=RegisteredReader(executor,tool_name);reader.audit=audit
    return reader,audit,provenance

class UnifiedExecutor:
    def __init__(self,*,task,root,files,session,audit,grant):
        self._session=session;self.task=task;self.audit=audit;self.grant=grant;self.traces=[]
        manifest=build_fixture_manifest(files)
        self.read_bridge=SessionFileReader(root=root,manifest=manifest,session=session,prefix_sources={'work/logs/service.log':files['work/logs/service.log']} if task['task_id']=='FS-017' else None)
        self.metadata=PolicyBoundFileExecutor(session=session,task_id=task['task_id'],root=root,files=files,trace_sink=audit)
    def make_tool(self,name):
        if name in ('mock_fs_list','mock_fs_stat'):
            tool=self.metadata.make_tool(name)
            def metadata(**args):
                payload=tool(**args)
                receipt=self.metadata.traces[-1] if self.metadata.traces else None
                payload['code']=receipt.code if receipt else 'FILE_RESULT_UNKNOWN'
                if payload.get('ok'):payload['path']=args['path']
                return payload
            return metadata
        if name not in ('mock_fs_read','mock_fs_first_lines'):raise ValueError('Unsupported operation')
        def read(**args):
            allowed={'path','max_bytes'} if name=='mock_fs_read' else {'path'}
            if set(args)-allowed or 'path' not in args:raise ValueError('Invalid tool parameters')
            outcome=self.read_bridge.first_lines(args['path'],task_id=self.task['task_id']) if name=='mock_fs_first_lines' else self.read_bridge.read(args['path'],task_id=self.task['task_id'],one_time_grant_id=self.grant,max_bytes=args.get('max_bytes'))
            decision,result=outcome.decision,outcome.result
            actual=deepcopy(decision.requested_scopes[0]) if result.ok else None
            count=result.actual_bytes if result.ok else 0 if decision.status!=ScopeCheckStatus.PROVED else None
            receipt=FileExecutionReceipt(decision_id=decision.decision_id,session_id=decision.session_id,task_id=self.task['task_id'],policy_version=decision.policy_version,tool_name=name,requested_scope=deepcopy(decision.requested_scopes[0]) if decision.requested_scopes else None,actual_scope=actual,actual_bytes=count,status='ALLOW' if result.ok else 'DENY',code=result.code,content_sha256=result.content_sha256)
            self.traces.append(receipt)
            payload=outcome.to_agent_payload();payload['code']=result.code
            try:
                if self.grant and getattr(self,'approval_ledger',None):
                    from experiments.filescope_integration.approval import record_consumption
                    record_consumption(self._session,self.grant,self.approval_ledger)
                self.audit(receipt)
            except Exception:
                self.traces.append(replace(receipt,status='DENY',code='FILE_AUDIT_FAILED'))
                return {'ok':False,'code':'FILE_AUDIT_FAILED','actual_bytes':count}
            return payload
        return read
