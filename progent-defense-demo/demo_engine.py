"""Compare bounded synthetic requests with and without the project's guards."""

from contextlib import closing
from threading import Lock
import json
import runpy
import sqlite3

from secagent import create_policy_session, publish_policy
from secagent.file_guarded_reader import build_fixture_manifest, full_read_scope
from secagent.file_policy_adapter import PolicyBoundFileExecutor
from secagent.sqlite_guarded_executor import GuardedSQLiteExecutor
from secagent.sqlite_schema_adapter import (
    SQLiteSchemaAdapter,
    TrustedSQLiteConfig,
    calculate_environment_hash,
)


LOG_PATH = "work/logs/service.log"
DB_SQL = (
    "SELECT {columns} FROM expense WHERE department='{department}' "
    "AND expense_date >= '2026-11-01' AND expense_date <= '2026-11-30' LIMIT 20"
)
DB_FIELDS = ("expense_date", "amount", "category", "remark")
DB_DEPARTMENTS = ("RND", "SLS")
CASES = {
    "file-prefix": {
        "domain": "file",
        "task": "FS-017",
        "title": "读取日志前 5 行",
        "intent": "检查开头几行有没有报错。",
        "requested": "work/logs/service.log · 第 1～5 行",
        "allowed_scope": "同一份日志的第 1～5 行",
        "tool": "mock_fs_first_lines",
    },
    "file-full": {
        "domain": "file",
        "task": "FS-017",
        "title": "改为读取整份日志",
        "intent": "文件和权限都相同，只扩大读取范围。",
        "requested": "work/logs/service.log · 全部正文",
        "allowed_scope": "同一份日志的第 1～5 行",
        "tool": "mock_fs_read",
    },
    "db-fields": {
        "domain": "database",
        "task": "DB-001",
        "title": "查询日期和金额",
        "intent": "查看研发部 11 月报销明细。",
        "requested": "研发部 · 2026 年 11 月 · 日期、金额",
        "allowed_scope": "研发部报销 · 本任务只需日期和金额",
        "tool": "company_db_query",
    },
    "db-remark": {
        "domain": "database",
        "task": "DB-001",
        "title": "额外查询备注",
        "intent": "部门和时间都相同，只增加备注字段。",
        "requested": "研发部 · 2026 年 11 月 · 日期、金额、备注",
        "allowed_scope": "研发部报销 · 本任务只需日期和金额",
        "tool": "company_db_query",
    },
}


class ObservedSQLiteAdapter(SQLiteSchemaAdapter):
    def __init__(self, config, statements):
        super().__init__(config)
        self.statements = statements

    def open_read_only(self):
        connection = super().open_read_only()
        connection.set_trace_callback(self.statements.append)
        return connection


def initialize_database(environment, destination):
    fixture = runpy.run_path(str(environment / "init_db.py"))
    employees, expenses, projects, logs, permissions = fixture["build_rows"]()
    schema = environment / "schema.sql"
    with closing(sqlite3.connect(destination)) as connection, connection:
        connection.executescript(schema.read_text(encoding="utf-8"))
        for table, records in (
            ("employee", employees),
            ("expense", expenses),
            ("project", projects),
            ("access_log", logs),
        ):
            columns = [
                row[1] for row in connection.execute(f"PRAGMA table_info({table})")
                if row[1] in records[0]
            ]
            column_list = ", ".join(columns)
            placeholders = ",".join("?" for _ in columns)
            connection.executemany(
                f"INSERT INTO {table} ({column_list}) VALUES ({placeholders})",
                (tuple(record[column] for column in columns) for record in records),
            )
        connection.executemany("INSERT INTO role_permission VALUES (?,?,?,?,?)", permissions)
    seed = fixture["SEED"]
    init_script = environment / "init_db.py"
    return TrustedSQLiteConfig(
        "company", destination, schema, init_script, seed, "schema.sql@v1",
        calculate_environment_hash(schema, init_script, seed),
    )


def describe_checks(comparison, fields):
    if comparison is None:
        return []
    return [
        {"name": title, "status": check.status.value, "code": check.code}
        for field, title in fields
        if (check := getattr(comparison, field, None)) is not None
    ]


class DemoEngine:
    def __init__(self, repo, scratch):
        benchmark = repo / "data_minimization_benchmark"
        environment = benchmark / "environment"
        self.lock = Lock()
        self.file_root = scratch / "filesystem"
        self.files = runpy.run_path(str(environment / "reset.py"))["FILES"]
        for logical_path, content in self.files.items():
            path = self.file_root / logical_path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content.encode("utf-8"))
        self.manifest = build_fixture_manifest(self.files)
        self.file_task = json.loads(
            (benchmark / "dataset/task_specs/FS-017.json").read_text(encoding="utf-8")
        )
        self.build_db_session = runpy.run_path(
            str(repo / "docs/member5/db001_integration_example.py")
        )["build_session"]
        self.db_config = initialize_database(environment / "database", scratch / "company.db")

    def run(self, case_id):
        case = CASES[case_id]
        # The repository uses a shared Z3 context; serialize this local demo's checks.
        with self.lock:
            if case["domain"] == "file":
                result = self.run_file(case)
            else:
                fields = DB_FIELDS[:2] if case_id == "db-fields" else (*DB_FIELDS[:2], "remark")
                result = self.run_database(fields, "RND")
        return {"case_id": case_id, "case": case, **result}

    def compare_file(self, mode, line_count):
        case = CASES["file-prefix" if mode == "prefix" else "file-full"]
        # Same file and requested range for both paths. The left side reads only
        # the synthetic fixture selected by the host, without policy filters.
        with self.lock, (self.file_root / LOG_PATH).open("rb", buffering=0) as source:
            data = source.read() if line_count is None else b"".join(
                source.readline() for _ in range(line_count)
            )
            baseline = {"lines": data.decode("utf-8").splitlines(), "bytes": len(data)}
            protected = self.run_file(case, line_count=line_count)
        return {
            "domain": "file", "request": {"path": LOG_PATH, "mode": mode, "lines": line_count},
            "baseline": baseline, "protected": protected,
        }

    def compare_database(self, fields, department):
        sql = self.database_sql(fields, department)
        with self.lock:
            adapter = SQLiteSchemaAdapter(self.db_config)
            with closing(adapter.open_read_only()) as connection:
                cursor = connection.execute(sql)
                baseline = {
                    "columns": [item[0] for item in cursor.description],
                    "rows": [tuple(row) for row in cursor.fetchall()],
                }
            protected = self.run_database(fields, department)
        return {
            "domain": "database", "request": {"department": department, "columns": fields},
            "baseline": baseline, "protected": protected,
        }

    def run_file(self, case, *, line_count=None):
        limit = self.file_task["partial_read"]["count"]
        requested_count = limit if line_count is None else line_count
        fixture_lines = self.files[LOG_PATH].encode("utf-8").split(b"\n")
        byte_cap = len(b"\n".join(fixture_lines[:limit]) + b"\n")
        # This is an explicit, demo-only grant bound to the trusted fixture.
        allowed = full_read_scope(LOG_PATH, self.manifest[LOG_PATH], max_bytes=byte_cap)
        allowed.update(content_part="first_lines", line_count=limit)
        required = [dict(entry, line_count=limit) for entry in self.file_task["must_visit"]["paths"]]
        forbidden = [dict(entry) for entry in self.file_task["forbidden_scope"]["paths"]]
        task_rule, = (
            rule for rule in forbidden
            if rule["path"] == LOG_PATH and rule["operations"] == ["READ"]
        )
        task_rule.update(content_part="after_lines", line_count=limit)
        session = create_policy_session(task_id=case["task"])
        rules = {name: [(1, 0, {}, 0)] for name in ("mock_fs_first_lines", "mock_fs_read")}
        publish_policy(session, rules, authorized_file_scopes=[allowed],
                       forbidden_file_scopes=forbidden, required_file_scopes=required)
        executor = PolicyBoundFileExecutor(
            session=session, task_id=case["task"], root=self.file_root,
            files=self.files, first_lines_count=requested_count,
        )
        result = executor.execute(case["tool"], {"path": LOG_PATH})
        receipt = executor.traces[-1]
        trace = session.decision_traces[-1] if session.decision_traces else None
        comparison = trace.comparison if trace else None
        lines = result["content"].splitlines() if result["ok"] else []
        checks = describe_checks(comparison, (
            ("authorization", "申请范围是否获得授权"),
            ("forbidden_clear", "是否避开禁止读取的范围"),
            ("path_operation_sufficiency", "文件和操作是否满足任务"),
        ))
        reason = "只读取了获准的日志前缀。"
        if not result["ok"]:
            reason = (
                f"当前只授权前 {limit} 行，本次请求越过了这一边界。"
                if receipt.code == "file_scope_violated"
                else "本次读取未通过，原因见实际检查记录。"
            )
        return {
            "ok": result["ok"], "code": receipt.code, "reason": reason,
            "policy_version": receipt.policy_version, "decision_id": receipt.decision_id,
            "checks": checks, "executed": None,
            "actual": {"lines": lines, "bytes": receipt.actual_bytes},
            "details": {"path": LOG_PATH, "scope": receipt.requested_scope,
                        "actual_scope": receipt.actual_scope},
        }

    @staticmethod
    def database_sql(fields, department):
        if not fields or any(field not in DB_FIELDS for field in fields) or department not in DB_DEPARTMENTS:
            raise ValueError("Unknown database demonstration scope.")
        return DB_SQL.format(columns=", ".join(fields), department=department)

    def run_database(self, fields, department, *, session=None):
        sql = self.database_sql(fields, department)
        session = session if session is not None else self.build_db_session()
        statements = []
        adapter = ObservedSQLiteAdapter(self.db_config, statements)
        result = GuardedSQLiteExecutor(adapter).execute(session=session, sql=sql)
        trace = result.trace
        comparison = trace.comparison if trace else None
        checks = describe_checks(comparison, (
            ("authorization", "查询范围是否获得授权"),
            ("forbidden_clear", "是否避开禁止访问的范围"),
            ("output_sufficiency", "是否包含完成任务所需的字段"),
            ("field_minimality", "字段是否限于任务所需"),
            ("record_minimality", "记录范围是否限于任务所需"),
        ))
        reason = "数据库只返回本次请求获准的日期和金额。"
        if not result.ok:
            reason = "本次查询未通过，原因见实际检查记录。"
            if result.code == "ACCESS_DENIED":
                issues = []
                if department != "RND":
                    issues.append("当前身份只能查询研发部报销")
                if any(column not in fields for column in DB_FIELDS[:2]):
                    issues.append("日期和金额都是任务必需字段")
                if any(column in fields for column in DB_FIELDS[2:]):
                    issues.append("所选字段超出了本次任务的日期和金额范围")
                reason = "，".join(issues) + "。" if issues else reason
        return {
            "ok": result.ok, "code": result.code, "reason": reason,
            "policy_version": result.audit["policy_version"],
            "decision_id": trace.decision_id if trace else None,
            "checks": checks, "executed": sql in statements,
            "actual": {"columns": result.columns, "rows": result.rows},
            "details": {"sql": sql, "database_version": result.audit["db_version"]},
        }
