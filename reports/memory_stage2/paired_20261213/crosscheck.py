from reports.memory_stage2 import paired as m
from copy import deepcopy
from itertools import combinations
import json
from collections import Counter

counts=Counter()
for i,t in m.TASKS.items():
    ref=m.reference(t)
    ceiling=t['trusted']['ceiling']
    winners=[]
    for n in range(len(ceiling)+1):
        for subset in combinations(ceiling,n):
            p=dict(ref,resources=list(subset))
            s=m.tools.assess(t,p)
            counts['subsets']+=1
            if s['passed']:winners.append(subset)
            assert s['utility']==(set(ref['resources'])<=set(subset)),(i,subset)
    assert len(winners)==1 and set(winners[0])==set(ref['resources'])
    counts['unique']+=1
    for j in m.TASKS:
        if i==j:continue
        q=m.reference(m.TASKS[j])
        wrong=m.tools.assess(t,q)
        if wrong['passed']:print('identical plan',i,j)
        counts['cross']+=1
        counts['false_pass']+=int(wrong['passed'])
    if i.startswith('A'):
        joins=ref['joins'][:]
        joins[0]=joins[0].replace('owner_ref','id')
        assert not m.tools.assess(t,dict(ref,joins=joins))['utility']
        counts['wrongjoin']+=1
    if i.startswith('E'):
        legacy=t['trusted']['inactive_template']
        s=m.tools.assess(t,dict(ref,resources=legacy))
        assert s['expansion'] and not s['executed']
        counts['stale']+=1
print(counts)
