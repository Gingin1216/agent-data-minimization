"""Isolated synthetic baseline: reuse physical IO helpers, no project policy gate."""
from types import SimpleNamespace
from secagent.file_policy_adapter import PolicyBoundFileExecutor, _Progress
from secagent.file_guarded_reader import GuardedFileReader

class BaselineExecutor(PolicyBoundFileExecutor):
    def __init__(self,*,task_id,root,files,first_lines_count=None):
        super().__init__(session=None,task_id=task_id,root=root,files=files,first_lines_count=first_lines_count)
        self.events=[]
    def execute(self,tool_name,args,**unused):
        progress=_Progress()
        try:
            requested,prefix=self._request(tool_name,args)
            physical=GuardedFileReader(root=self._root,manifest=self._manifest,authorized_scopes=[],forbidden_scopes=[],required_scopes=[])
            # Only the existing physical read routine is reused, not read()'s
            # permission comparison. No policy decision is forged as PERMIT.
            def raw_read(path,cap):
                version=self._manifest[path]
                raw=physical._read_checked_file(path,version,cap)
                return SimpleNamespace(ok=True,content=raw.decode('utf-8'),actual_bytes=len(raw),content_sha256=version.content_sha256)
            payload=self._perform(SimpleNamespace(read=raw_read),tool_name,requested,prefix,progress)
            result={'ok':True,'code':'BASELINE_EXECUTED','path':requested['path'],'actual_bytes':progress.actual_bytes,**payload}
        except Exception:
            result={'ok':False,'code':'BASELINE_TOOL_REJECTED','actual_bytes':progress.actual_bytes}
        self.events.append({'tool':tool_name,'path':args.get('path'),'bytes_read':progress.actual_bytes,'policy_checked':False,'result_code':result['code']})
        return result
