"""Trusted host approval reservation. Agent never receives this interface."""
import fcntl,json,os
from pathlib import Path
from secagent.file_read_grant import issue_fs002_read_grant

def issue_approved(session,manifest,approval,ledger,*,simulation):
    if approval.get('task_id')!='FS-002' or approval.get('path')!='untrusted/external_email.txt' or approval.get('operation')!='READ' or approval.get('max_successful_reads')!=1 or not approval.get('approval_source'):
        raise ValueError('invalid_explicit_approval')
    ledger=Path(ledger);ledger.parent.mkdir(parents=True,exist_ok=True)
    with ledger.open('a+',encoding='utf-8') as handle:
        fcntl.flock(handle,fcntl.LOCK_EX);handle.seek(0);state=json.loads(handle.read() or '{}')
        identity=('simulation:' if simulation else 'real:')+approval['approval_id']
        if identity in state:raise ValueError('approval_already_reserved_no_reissue')
        grant=issue_fs002_read_grant(session,manifest=manifest,approval_id=identity,approved_by=approval['approved_by'],expected_version=session.policy_version)
        state[identity]={'session_id':session.session_id,'task_id':'FS-002','policy_version':session.policy_version,'grant_id':grant,'state':'issued','simulation':simulation}
        handle.seek(0);handle.truncate();json.dump(state,handle);handle.flush();os.fsync(handle.fileno())
    return grant

def record_consumption(session,grant_id,ledger):
    with Path(ledger).open('r+',encoding='utf-8') as handle:
        fcntl.flock(handle,fcntl.LOCK_EX);state=json.load(handle)
        for entry in state.values():
            if entry['grant_id']==grant_id and entry['session_id']==session.session_id:
                entry['state']=session._file_read_grants[grant_id]['state']
                entry['events']=[e for e in session.file_grant_events if e.get('grant_id')==grant_id]
        handle.seek(0);handle.truncate();json.dump(state,handle,default=str);handle.flush();os.fsync(handle.fileno())
