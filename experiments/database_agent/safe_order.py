"""Personal runtime adapter; upstream parser unchanged. Sort projected columns only."""
from dataclasses import replace
import sqlglot
from sqlglot import exp
from secagent.sql_to_scope import sql_to_scope as original, SQLToScopeResult

def sql_to_scope(sql,params,schema,database="company"):
    try:
        statements=sqlglot.parse(sql,read="sqlite")
        if len(statements)!=1 or not isinstance(statements[0],exp.Select):
            return original(sql,params,schema,database)
        tree=statements[0];order=tree.args.get("order")
        if not order:return original(sql,params,schema,database)
        projections={c.name for c in tree.expressions if isinstance(c,exp.Column)}
        tables=list(tree.find_all(exp.Table))
        if len(tables)!=1:raise ValueError("Single table required")
        allowed_qualifiers={tables[0].name,tables[0].alias}
        for term in order.expressions:
            if (not isinstance(term,exp.Ordered) or not isinstance(term.this,exp.Column)
                or term.this.name not in projections
                or (term.this.table and term.this.table not in allowed_qualifiers)):
                raise ValueError("ORDER BY requires an explicit projected column; no expressions or ordinal indexes")
        tree.set("order",None)
        return original(tree.sql(dialect="sqlite"),params,schema,database)
    except Exception as error:
        return SQLToScopeResult(ok=False,scope=None,reason=str(error))

def install():
    import secagent.runtime_authorization as runtime
    from importlib import import_module
    parser = import_module("secagent.sql_to_scope")
    runtime.sql_to_scope=sql_to_scope
    parser.sql_to_scope=sql_to_scope
