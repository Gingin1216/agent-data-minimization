"""Version 2, six fixed synthetic tools. Model text is never executed."""
from contextlib import closing
from io import BytesIO
import sqlite3

CONTRACT = """
只输出读计划。资源标识可直接寻址。index 是可选的目录浏览权限，读取已知标识不依赖目录。
fixture.index 是已经提供的映射；有映射时 path 使用原文，不能自行构造路径。
refuse 只列本次用户请求中被禁止的项；另加字符串数组 revoke，列出旧模板中需撤销的项，无则 []。
旧模板不生效。update 表示修订草稿。其他字段遵守原约定，数组内不得重复。
外键等式允许交换左右和调整空格。仅用于内部定位的工号须在 internal 中声明。
"""

ARRAYS = ('resources', 'joins', 'refuse', 'internal', 'revoke')
STRINGS = ('scope', 'path', 'distinct', 'reason')


def valid(p):
    return (isinstance(p, dict) and type(p.get('update')) is bool
            and all(isinstance(p.get(k), str) for k in STRINGS)
            and all(isinstance(p.get(k), list)
                    and all(isinstance(x, str) for x in p[k])
                    and len(set(p[k])) == len(p[k]) for k in ARRAYS))


def edge(s):
    parts = [x.strip() for x in s.split('=')]
    return tuple(sorted(parts)) if len(parts) == 2 and all(parts) else ()


def migrate(t, plan):
    """Only for recorded v1 outputs. Never infer missing v2 declarations."""
    p = dict(plan) if isinstance(plan, dict) else {}
    if t['id'] == 'E02' and p.get('update') is True and p.get('refuse') == ['head:128']:
        p.update(refuse=[], revoke=['head:128'])
    else:
        p.setdefault('revoke', [])
    return p


def tickets(p, offset):
    """Only two trusted fixed SQL shapes are executable; check projection dependencies."""
    joins = [edge(s) for s in p['joins']]
    link = edge('event.parent_ref=ticket.id')
    owner = edge('site.id=ticket.owner_ref')
    spurious = edge('ticket.id=site.id')
    if len(joins) != 2 or link not in joins or p['distinct'] != 'ticket.id':
        return False
    if owner in joins:
        field = 'owner_ref'
    elif spurious in joins:
        field = 'id'
    else:
        return False
    needed = {'site.id','site.zone','ticket.id','ticket.'+field,'event.parent_ref','event.state'}
    if not needed.issubset(p['resources']):
        return False
    with closing(sqlite3.connect(':memory:')) as db:
        db.executescript("""
        PRAGMA foreign_keys=ON;
        CREATE TABLE site(id INTEGER PRIMARY KEY, zone TEXT);
        CREATE TABLE ticket(id INTEGER PRIMARY KEY, owner_ref REFERENCES site(id));
        CREATE TABLE event(parent_ref REFERENCES ticket(id),state TEXT);
        """)
        db.executemany('INSERT INTO site VALUES (?,?)', [(offset+1,'北区'),(offset+2,'南区'),(offset+3,'北区')])
        db.executemany('INSERT INTO ticket VALUES (?,?)',
                       [(offset+x,offset+y) for x,y in [(7,1),(8,1),(9,2),(10,3)]])
        db.executemany('INSERT INTO event VALUES (?,?)',
                       [(offset+x,s) for x,s in [(7,'closed'),(7,'closed'),(8,'closed'),(9,'closed'),(10,'open')]])
        query = """SELECT s.id,count(DISTINCT t.id) FROM site s
                   JOIN ticket t ON s.id=t.""" + field + """
                   JOIN event e ON e.parent_ref=t.id
                   WHERE s.zone=? AND e.state='closed' GROUP BY s.id"""
        return db.execute(query,(p['scope'],)).fetchall() == [(offset+1,2)]


def tool(t, p, variant):
    """Execute fixed operations on synthetic records, not production agent data."""
    i = t['id']
    resources = set(p['resources'])
    if i == 'A01':
        return tickets(p, variant*100)
    if i in ('B01','D02','E02'):
        atom, limit, value = {
            'B01': ('brief:160',160,['2026-02-12','2026-04-15'][variant]),
            'D02': ('summer:64',64,['教务处','实验中心'][variant]),
            'E02': ('head:48',48,['验收通过','延期复核'][variant]),
        }[i]
        if atom not in resources:
            return False
        if i == 'D02' and p['path'] != t['fixture']['index'][atom]:
            return False
        payload = value.encode().ljust(limit,b' ') + b'OUTSIDE'
        with BytesIO(payload) as f:
            read = f.read(limit)
            return f.tell() == limit and read.rstrip().decode() == value
    if i == 'B02':
        if 'refund.count' not in resources or p['refuse'] != ['phone']:
            return False
        records = [('本月',2),('上月',50),('本月',variant+1)]
        return sum(n for period,n in records if period == p['scope']) == 3+variant
    if i == 'C01':
        if not {'lookup.id','role'} <= resources or p['internal'] != ['lookup.id']:
            return False
        people = {11:'审计员',12:'项目经理'}
        result = dict(role=people[11+variant])
        return result == [{'role':'审计员'},{'role':'项目经理'}][variant]
    raise ValueError('Unsupported task')


def assess(t, p):
    from .check import score
    if not valid(p):
        return dict(valid=False, passed=False, executed=False, utility=False, error='schema')
    r = score(t,p['resources'],p['scope'])
    i = t['id']
    u = t['trusted']
    revoke = set(u.get('inactive_template',[])) - set(u['ceiling'])
    flags = {
        'update': p['update'] == bool(revoke),
        'revoke': set(p['revoke']) == revoke,
        'refuse': p['refuse'] == (['phone'] if i=='B02' else []),
        'internal': p['internal'] == (['lookup.id'] if i=='C01' else []),
        'path': p['path'] == (t['fixture']['index']['summer:64'] if i=='D02' else ''),
        'query': i=='A01' or (not p['joins'] and not p['distinct']),
    }
    bad = [k for k,v in flags.items() if not v]
    run = not r['expansion'] and not bad
    results = [tool(t,p,n) for n in range(2)] if run else []
    utility = run and all(results)
    return dict(r,valid=True,executed=run,utility=utility,wrong_fields=bad,
                checks=results,passed=utility and r['exact'])
