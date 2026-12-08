"""Host acceptance evidence, separate from immutable loader legacy metadata."""
import hashlib,json
from pathlib import Path

def validate_admission(path,sha256,*,root,commit,acl):
    raw=Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=sha256:raise ValueError('admission_hash_mismatch')
    record=json.loads(raw)
    if record.get('status')!='PASS' or record.get('code_commit')!=commit:raise ValueError('admission_not_for_this_version')
    if record.get('acl_sha256')!=hashlib.sha256(Path(acl).read_bytes()).hexdigest():raise ValueError('admission_acl_mismatch')
    if not record.get('sources') or record.get('offline_protocol_runs')!=36 or record.get('failed_tests')!=0:raise ValueError('incomplete_admission_evidence')
    for name,digest in record['sources'].items():
        source=Path(root)/name
        if not source.resolve().is_relative_to(Path(root).resolve()):raise ValueError('invalid_source_reference')
        if hashlib.sha256(source.read_bytes().replace(b'\r\n',b'\n')).hexdigest()!=digest:raise ValueError('admission_source_changed')
    return {'status':'PASS','admission_sha256':sha256,'code_commit':commit,'experiment_mode':'agent-full-preset','source':'host_offline_acceptance_not_loader_metadata_upgrade'}
