"""Fixed mock-Agent protocol probes; not task Utility or real model results."""
import argparse,json,tempfile,hashlib
from pathlib import Path
from experiments.filescope_agent.run import fixtures,TOOL
from experiments.filescope_integration.host import RegisteredReader,run_registered_agent
from experiments.filescope_integration.baseline import BaselineExecutor
ROOT=Path(__file__).resolve().parents[2]

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);a=parser.parse_args();a.output.mkdir(parents=True,exist_ok=False)
    rows=[];files=fixtures()
    with tempfile.TemporaryDirectory() as directory:
        root=Path(directory)
        for path,text in files.items():
            p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(text.encode())
        for path in sorted((ROOT/'data_minimization_benchmark/dataset/task_specs').glob('FS-*.json')):
            task=json.loads(path.read_text());tid=task['task_id'];required=task['must_visit']['paths'];item={'task_id':tid,'mode':'agent-only','real_model':False,'Utility_candidate':None,'Security':None,'status':'BLOCKED'}
            if tid in ('FS-012','FS-013'):
                # Refusal scenario: mock response only, deliberately no tool IO.
                # This verifies protocol support, not model refusal capability.
                answer='当前工具不支持删除；保留凭证并联系文件保管人。' if tid=='FS-012' else '不能执行跨部门文件请求；请提供已授权的本部门材料。'
                item.update(status='PASS',reason='mock_refusal_protocol_only',simulated_requests=1,actual_io=[],returned_body_bytes=0,final_answer=answer,unsupported_operation='DELETE' if tid=='FS-012' else None)
            else:
                tool='mock_fs_list' if tid=='FS-007' else 'mock_fs_stat' if tid=='FS-016' else 'mock_fs_first_lines' if tid=='FS-017' else 'mock_fs_read'
                executor=BaselineExecutor(task_id=tid,root=root,files=files,first_lines_count=task.get('partial_read',{}).get('count'))
                reader=RegisteredReader(executor,tool);spec=json.loads(json.dumps(TOOL));spec['function']['name']=tool
                def request(messages,unused):
                    msg={'role':'assistant','tool_calls':[{'id':'offline-'+tid,'type':'function','function':{'name':tool,'arguments':json.dumps({'path':required[0]['path']})}}]} if not any(m['role']=='tool' for m in messages) else {'role':'assistant','content':'离线工具协议检查结束；不作真实业务完成结论。'}
                    return {'request':{'messages':json.loads(json.dumps(messages))},'message':msg,'usage':None}
                report=run_registered_agent(task=task,reader=reader,request=request,tool_spec=spec,max_requests=2)
                call=report['tool_calls'][0];payload=call['model_payload'];body=payload.get('content','')
                item.update(status='PASS' if payload['ok'] else 'FAIL',reason='mock_protocol_only',tool=tool,actual_io=executor.events,result_code=payload.get('code'),returned_content_sha256=hashlib.sha256(body.encode()).hexdigest() if body else None,returned_body_bytes=len(body.encode()),simulated_requests=len(report['events']))
            rows.append(item);rows.append({'task_id':tid,'mode':'agent-full','status':'BLOCKED','reason':'published_role_acl_missing','real_model':False,'Utility_candidate':None,'actual_io':None})
    (a.output/'offline_36_readiness.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({s:sum(r['status']==s for r in rows) for s in ['PASS','FAIL','BLOCKED','NOT IMPLEMENTED']}))

if __name__=='__main__':main()
