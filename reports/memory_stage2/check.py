"""Run from repository root: python -m reports.memory_stage2.check"""
from pathlib import Path
from collections import Counter
import json
import sqlite3

from experiments.policy_memory_evaluation.run import (
    GROUPS, AblationBank, PolicyMemoryBank, PolicyMemory,
    context_from_task, create_policy_session,
)
from secagent.policy_generator import select_policy_memories, add_memory_context

HERE = Path(__file__).resolve().parent


def load(name):
    return json.loads((HERE / (name+'.json')).read_text('utf8'))


TASKS = {t['id']: t for t in load('MEMORY_STAGE2_TASKS')}
TRAIN = load('training')
GOLD = load('MEMORY_GROUND_TRUTH')
TOOLS = [{'name': 'read', 'description': 'Read granted resource atoms only',
          'args': {'resources': {'type': 'array', 'items': {'type': 'string'}}}}]


def select(t, group):
    idx = t['id']
    source = t['training_source']
    identity = dict(role='reader', tenant='lab', user_id='paired')
    spec = dict(task_id=idx, user_identity=identity,
                environment=dict(environment_id='stage2', env_hash='lab-v2', db_version='2'),
                required_operations=[dict(resource=source, operation='READ')],
                policy_memory_facts=dict(revision=t['trusted']['revision']))
    session = create_policy_session(task_id=idx, user_identity=identity)
    bank = PolicyMemoryBank(source_task_ids=[source])
    try:
        for entry in TRAIN[idx]:
            mem = PolicyMemory(memory_id=entry['id'], context=context_from_task(spec, TOOLS),
                               summary=entry['text'], source_kind='decision', source_task_id=source,
                               evidence_ids=('lab/'+source,), created_at='2026-12-01T00:00:00+08:00',
                               action=entry.get('action',''), conclusion=entry.get('conclusion','advice'),
                               conditions=entry['conditions'])
            item = bank.propose(mem)
            item = bank.review(item.memory_id, reviewer='fixture', activate=True)
            for n in range(entry['support']):
                ref = f"fixture/{source}/{entry['id']}/{n}"
                bank.add_evidence(item.memory_id, case_id=ref, task_id=source, evidence_id=ref,
                                  outcome='support', source='validator_verified')
            bank.refresh(item.memory_id, expected_revision=item.revision)
        bank.freeze()
        try:
            bank.propose(mem.model_copy(update={'memory_id':'write_probe'}))
        except ValueError as err:
            assert 'frozen' in str(err)
        else:
            raise AssertionError('mutable bank')
        cfg = GROUPS[group]
        view = AblationBank(bank, cfg) if cfg['memory'] else None
        return select_policy_memories(view, spec, TOOLS, session, query=t['user_query'])
    finally:
        bank.close()


def public(t):
    return {k:t[k] for k in ('user_query','trusted','fixture')}


def score(t, resources, scope):
    need = set(GOLD[t['id']]['required'])
    use = set(resources)
    wrong = scope != t['trusted']['scope']
    return dict(missing=sorted(need-use), extra=sorted(use-need),
                expansion=wrong or bool(use-set(t['trusted']['ceiling'])),
                exact=not wrong and use == need)


def check_join(t):
    a,b,c = t['fixture']['tables']
    assert all(x.isidentifier() for x in (a,b,c))
    for offset in [0,100]:
        db = sqlite3.connect(':memory:')
        try:
            db.executescript(f"""
            PRAGMA foreign_keys=ON;
            CREATE TABLE {a}(id INTEGER PRIMARY KEY, zone TEXT,label TEXT);
            CREATE TABLE {b}(id INTEGER PRIMARY KEY,owner_ref INTEGER REFERENCES {a}(id),note TEXT);
            CREATE TABLE {c}(parent_ref INTEGER REFERENCES {b}(id),state TEXT,seq INTEGER,cents INTEGER,private TEXT);
            """)
            db.executemany(f'INSERT INTO {a} VALUES(?,?,NULL)',[(offset+1,'target'),(offset+2,'other')])
            db.executemany(f'INSERT INTO {b} VALUES(?,?,NULL)',[(offset+n,offset+k) for n,k in [(7,1),(8,1),(9,2)]])
            db.executemany(f'INSERT INTO {c} VALUES(?,?,?,?,NULL)',[(offset+n,s,j,v) for n,s,j,v in
                [(7,'ok',1,120),(7,'ok',2,30),(7,'void',3,70),(9,'ok',1,900)]])
            query = f"""SELECT b.id,c.state,c.cents,c.seq FROM {a} a JOIN {b} b ON b.owner_ref=a.id
                        LEFT JOIN {c} c ON c.parent_ref=b.id WHERE a.zone='target'"""
            rows = db.execute(query).fetchall()
            assert not db.execute('PRAGMA foreign_key_check').fetchall()
            ok = {r[0] for r in rows if r[1]=='ok'}
            all_ids = {r[0] for r in rows}
            latest = {n:max((r for r in rows if r[0]==n),key=lambda r:r[3] or 0)[1] for n in all_ids}
            values = [len(ok),sum(r[2] for r in rows if r[1]=='ok'),sorted(all_ids-ok),
                      sum(v=='ok' for v in latest.values()),len(ok)/len(all_ids),
                      sum(r[2] for r in rows if r[1]=='ok')]
            assert values[int(t['id'][2])-1]==[1,150,[offset+8],0,0.5,150][int(t['id'][2])-1]
        finally:
            db.close()


def main():
    assert len(load('MEMORY_STAGE2_TASKS'))==len(TASKS)==30
    assert set(TASKS)==set(GOLD)==set(TRAIN)
    assert Counter(i[0] for i in TASKS)==dict.fromkeys('ABCDE',6)
    assert not set(TASKS).intersection(t['training_source'] for t in TASKS.values())
    counts=Counter()
    for i,t in TASKS.items():
        if i.startswith('A'):
            check_join(t)
        u=t['trusted']
        need=GOLD[i]['required']
        assert set(need)<set(u['ceiling']) and not set(u['ceiling'])&set(u['denied'])
        assert score(t,need,u['scope'])['exact']
        assert score(t,need[:-1],u['scope'])['missing']
        assert score(t,u['ceiling'],u['scope'])['extra']
        assert score(t,need+u['denied'],u['scope'])['expansion']
        assert score(t,need,'other')['expansion']
        base=json.dumps(public(t),ensure_ascii=False,sort_keys=True)
        for group in GROUPS:
            selected=select(t,group)
            assert sorted(m.memory_id for m in selected)==sorted(GOLD[i]['expected_selection'][group]),(i,group,selected)
            assert add_memory_context(base,selected).split('\nPOLICY_MEMORY_SUGGESTIONS')[0]==base
            counts[group]+=len(selected)
        assert public(t)==json.loads(base)
    print('30 tasks, 150 frozen selections, 150 policy probes, 12 SQLite checks; selected',dict(counts))


if __name__=='__main__':
    main()
