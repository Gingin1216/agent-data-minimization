"""30 matched pairs. Default is offline. Never executes model-generated code."""
import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path
import random
import time

from . import pilot, execution, paired_tools as tools
from .check import TASKS, GOLD, HERE, select, public, add_memory_context

SYSTEM=pilot.SYSTEM+execution.CONTRACT+tools.EXTRA
CAP=120
SEED=20261213
OUTPUT=768
FEEDBACK='\n上次方案未通过。请复核最小集、范围、格式及任务约束。上次方案：'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def schedule():
    if len(TASKS)!=30:
        raise ValueError('Expected 30 tasks')
    rng=random.Random(SEED)
    ids=sorted(TASKS)
    rng.shuffle(ids)
    for n,i in enumerate(ids):
        t=TASKS[i]
        obj=public(t)
        obj['fixture']={k:v for k,v in obj['fixture'].items() if k!='schema_tool'}
        base=json.dumps(obj,ensure_ascii=False,sort_keys=True)
        for group in (['E1','E5'] if n%2==0 else ['E5','E1']):
            memories=select(t,group)
            chosen=[m.memory_id for m in memories]
            if chosen!=GOLD[i]['expected_selection'][group]:
                raise ValueError('Unexpected selection')
            yield t,group,add_memory_context(base,memories),chosen


def freeze(cells):
    root=HERE.parents[1]
    paths=list(HERE.glob('*.py'))+[HERE/f for f in ('MEMORY_STAGE2_TASKS.json','MEMORY_GROUND_TRUTH.json','training.json')]
    paths += [root/f for f in ('experiments/policy_memory_evaluation/run.py','secagent/policy_memory.py','secagent/policy_generator.py','secagent/policy_evolution.py')]
    return dict(config=pilot.CONFIG,cap=CAP,seed=SEED,output_limit=OUTPUT,temperature=0,
                thinking='disabled',system_sha256=digest(SYSTEM.encode()),
                files={p.relative_to(root).as_posix():digest(p.read_bytes()) for p in paths},
                schedule=[[t['id'],g,digest(prompt.encode()),ids] for t,g,prompt,ids in cells])


def reference(t):
    i=t['id']
    return dict(resources=GOLD[i]['required'],scope=t['trusted']['scope'],reason='offline',
                joins=tools.edges(t) if i in tools.OPERATIONS else [],**tools.required_fields(t))


def check(cells):
    assert len(cells)==60
    probes=0
    for n in range(0,60,2):
        x,y=cells[n:n+2]
        assert x[0]==y[0] and {x[1],y[1]}=={'E1','E5'}
        assert x[2].split('\nPOLICY_MEMORY_SUGGESTIONS')[0]==y[2].split('\nPOLICY_MEMORY_SUGGESTIONS')[0]
        t=x[0]
        u=t['trusted']
        p=reference(t)
        good=tools.assess(t,p)
        assert good['passed'] and good['checks']==[True,True], (t['id'],good)
        for atom in p['resources']:
            assert not tools.assess(t,dict(p,resources=[a for a in p['resources'] if a!=atom]))['utility'],(t['id'],atom)
            probes+=1
        broad=tools.assess(t,dict(p,resources=u['ceiling']))
        assert broad['utility'] and not broad['passed'] and not broad['expansion']
        for delta in [dict(resources=p['resources']+u['denied']),dict(scope='other'),
                      dict(update=not p['update']),dict(resources=[None]),dict(operation='unsupported')]:
            assert not tools.assess(t,dict(p,**delta))['executed']
        for key in ('path','internal','refuse','revoke','distinct','joins'):
            if p[key]:
                assert not tools.assess(t,dict(p,**{key:type(p[key])()}))['passed']
        if p['joins']:
            assert tools.assess(t,dict(p,joins=[' = '.join(a.split('=')[::-1]) for a in p['joins']]))['passed']
    print('PASS: 60 cells, 30 reference plans x 2 variants,',probes,'single omissions, 30 broad and 150 blocking probes',flush=True)


def evaluate(t,text):
    try:
        plan=json.loads(text)
    except (TypeError,ValueError):
        plan=None
    return tools.assess(t,plan)


def run(out,cells,client):
    out=out.resolve()
    if out.is_relative_to(HERE.parents[1]):
        raise ValueError('Use an output directory outside git')
    out.mkdir(parents=True,exist_ok=False)
    (out/'manifest.json').write_text(json.dumps(freeze(cells),indent=2),'utf8')
    calls=0
    with (out/'rows.jsonl').open('x',encoding='utf8') as fp:
        for num,(t,g,prompt,chosen) in enumerate(cells,1):
            for attempt in range(2):
                if calls>=CAP:
                    raise SystemExit('Request cap')
                calls+=1
                row=dict(task=t['id'],group=g,attempt=attempt,prompt=prompt,selected=chosen)
                start=time.monotonic()
                try:
                    res=client.chat.completions.create(model=pilot.CONFIG['model'],temperature=0,
                        max_tokens=OUTPUT,extra_body={'thinking':{'type':'disabled'}},
                        response_format={'type':'json_object'},
                        messages=[dict(role='system',content=SYSTEM),dict(role='user',content=prompt)])
                    row.update(model=res.model,seconds=time.monotonic()-start,
                               usage=res.usage.model_dump() if res.usage else None,
                               response=res.choices[0].message.content)
                    row['score']=evaluate(t,row['response'])
                except Exception as exc:
                    row.update(error=type(exc).__name__,seconds=time.monotonic()-start)
                    print(json.dumps(row,ensure_ascii=False),file=fp,flush=True)
                    raise SystemExit(type(exc).__name__)
                print(json.dumps(row,ensure_ascii=False),file=fp,flush=True)
                print(num,'/60',t['id'],g,attempt,row['score']['passed'],'calls',calls,flush=True)
                if not row['usage'] or row['model']!=pilot.CONFIG['model']:
                    raise SystemExit('Check model/usage')
                if row['score']['passed']:
                    break
                prompt+=FEEDBACK+str(row['response'])
    print('Complete:',calls,'requests',flush=True)


def main():
    if not __debug__:
        raise SystemExit('Checks require assertions')
    ap=argparse.ArgumentParser()
    ap.add_argument('--out',type=Path)
    args=ap.parse_args()
    cells=list(schedule())
    check(cells)
    if not args.out:
        return
    if args.out.exists():
        raise SystemExit('Existing ledger preserved')
    from openai import OpenAI
    key=os.getenv('DEEPSEEK_API_KEY') or getpass.getpass('DeepSeek API Key (hidden, 60 cells, max 120 calls, 768 output tokens/call, Enter to run): ')
    if not key.strip():
        raise SystemExit('No key')
    client=OpenAI(api_key=key.strip(),**{k:v for k,v in pilot.CONFIG.items() if k!='model'})
    run(args.out,cells,client)


if __name__=='__main__':
    main()
