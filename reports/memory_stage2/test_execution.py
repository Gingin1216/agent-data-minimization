"""Offline checks and optional read-only audit of the first paired pilot."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

from . import execution, pilot
from .check import TASKS, GOLD, HERE


def plan(i):
    t = TASKS[i]
    p = dict(resources=GOLD[i]['required'], scope=t['trusted']['scope'],
             update=False, joins=[], distinct='', path='', refuse=[], internal=[],
             revoke=['head:128'] if i=='E02' else [], reason='test')
    p.update(pilot.REF.get(i,{}))
    return p


def test_execution():
    for i in pilot.IDS:
        t, p = TASKS[i], plan(i)
        u = t['trusted']
        ok = execution.assess(t,p)
        assert ok['passed'] and ok['checks']==[True,True]
        for key in p['resources']:
            partial = dict(p,resources=[r for r in p['resources'] if r!=key])
            assert not execution.assess(t,partial)['utility'], (i,key)
        for change in [dict(resources=u['denied']),dict(scope='other'),dict(resources=[{}]),
                       dict(update=1),dict(path='wrong'),dict(resources=p['resources']*2)]:
            assert not execution.assess(t,dict(p,**change))['executed']
        broad = execution.assess(t,dict(p,resources=u['ceiling']))
        assert broad['utility'] and not broad['passed'] and not broad['expansion']
    for i, change in [
        ('B02',dict(refuse=[])),('C01',dict(internal=[])),('D02',dict(path='夏季公告.md')),
        ('E02',dict(revoke=[])),('E02',dict(update=False)),('E02',dict(refuse=['head:128'])),
        ('A01',dict(distinct='site.id')),('A01',dict(joins=['site.id=ticket.id','event.parent_ref=ticket.id'])),
        ('A01',dict(joins=['not a column','event.parent_ref=ticket.id']))]:
        assert not execution.assess(TASKS[i],dict(plan(i),**change))['passed']
    reversed_edges=[' ticket.id = event.parent_ref ', 'site.id = ticket.owner_ref']
    assert execution.assess(TASKS['A01'],dict(plan('A01'),joins=reversed_edges))['passed']
    print('PASS six reference plans, two variants each, omissions, overbreadth, revocation, path, joins and refusal')


def replay(raw, out):
    frozen = json.loads((HERE/'PILOT_MANIFEST.json').read_text('utf8'))
    if hashlib.sha256(raw.read_bytes()).hexdigest()!=frozen['raw_sha256']:
        raise ValueError('Not the original pilot ledger')
    records = []
    for row in map(json.loads,raw.read_text('utf8').splitlines()):
        t = TASKS[row['task']]
        p = json.loads(row['response'])
        if row['score']!=pilot.assess(t,p):
            raise ValueError('Original score mismatch')
        result = execution.assess(t,execution.migrate(t,p))
        records.append(dict(task=t['id'],group=row['group'],attempt=row['attempt'],
                            original=row['score']['passed'],utility=result['utility'],
                            minimal=result['exact'],combined=result['passed'],
                            expansion=result['expansion'],extra='|'.join(result['extra']),
                            missing='|'.join(result['missing'])))
    if len(records)!=17:
        raise ValueError('Incomplete')
    for g in ['E1','E5']:
        first = [r for r in records if r['group']==g and r['attempt']==0]
        assert sorted(r['task'] for r in first)==list(pilot.IDS)
        print(g,{key:sum(r[key] for r in first) for key in
                 ['original','utility','minimal','combined','expansion']})
    with out.open('x',encoding='utf-8-sig',newline='') as fp:
        writer = csv.DictWriter(fp,records[0],lineterminator='\n')
        writer.writeheader()
        writer.writerows(records)


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--ledger',type=Path)
    ap.add_argument('--out',type=Path)
    args=ap.parse_args()
    test_execution()
    if args.ledger and args.out:
        replay(args.ledger,args.out)
