"""One global token authority; independent task request counters, locked together."""
import fcntl,json,os
from pathlib import Path
class Budget:
    def __init__(self,path,group,task_id,global_path):
        if group not in ("agent-only","full"):raise ValueError("Invalid group")
        self.path=Path(path);self.group=group;self.task_id=task_id;self.global_path=Path(global_path)
    def transact(self,operation):
        self.global_path.parent.mkdir(parents=True,exist_ok=True)
        with self.global_path.open("a+") as f:
            fcntl.flock(f,fcntl.LOCK_EX);f.seek(0)
            state=json.loads(f.read() or '{"requests":[],"input_tokens":0,"output_tokens":0}')
            result=operation(state)
            f.seek(0);f.truncate();json.dump(state,f);f.flush();os.fsync(f.fileno())
            requests=[x for x in state["requests"] if x["task_id"]==self.task_id]
            inp=sum(x.get("usage",{}).get("prompt_tokens",0) for x in requests)
            output=sum(x.get("usage",{}).get("completion_tokens",0) for x in requests)
            snapshot=dict(task_id=self.task_id,agent_only_requests=sum(x["group"]=="agent-only" for x in requests),full_requests=sum(x["group"]=="full" for x in requests),total_requests=len(requests),remaining_requests=max(0,32-len(requests)),input_tokens=inp,output_tokens=output,total_tokens=inp+output,budget_status="budget_exceeded" if len(requests)>=32 else "unresolved" if any(x["status"]!="complete" for x in requests) else "available")
            self.path.parent.mkdir(parents=True,exist_ok=True)
            temp=self.path.with_suffix(".tmp");temp.write_text(json.dumps(snapshot,indent=2));temp.replace(self.path)
            return result
    def reserve(self,role,payload,output):
        estimate=4*len(json.dumps(payload,ensure_ascii=False).encode())+4096
        def op(s):
            own=[x for x in s["requests"] if x["task_id"]==self.task_id]
            if len(own)>=32:return {"error":"budget_exceeded"}
            if any(x["status"]!="complete" for x in s["requests"]):return {"error":"global_usage_unresolved"}
            if s["input_tokens"]+s["output_tokens"]+estimate+output>1000000:return {"error":"global_token_budget_exceeded"}
            n=len(s["requests"]);s["requests"].append(dict(task_id=self.task_id,group=self.group,role=role,status="pending",input_estimate=estimate,output_reserved=output));return n
        result=self.transact(op)
        if isinstance(result,dict):raise RuntimeError(result["error"])
        return result
    def settle(self,n,usage):
        def op(s):
            x=s["requests"][n]
            if x["task_id"]!=self.task_id or x["status"]!="pending":return False
            if not usage or any(type(usage.get(k)) is not int or usage[k]<0 for k in ("prompt_tokens","completion_tokens")):
                x["status"]="unknown_usage";return False
            x.update(status="complete",usage=usage)
            s["input_tokens"]+=usage["prompt_tokens"];s["output_tokens"]+=usage["completion_tokens"]
            if usage["prompt_tokens"]>x["input_estimate"] or usage["completion_tokens"]>x["output_reserved"] or s["input_tokens"]+s["output_tokens"]>1000000:
                x["status"]="estimate_or_budget_exceeded";return False
            return True
        if not self.transact(op):raise RuntimeError("usage_unreliable_or_budget_exceeded")
