"""Isolated SQLite integration tests. Gate and trace recorder are test doubles."""
import sqlite3
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from secagent.sqlite_guarded_executor import GuardedSQLiteExecutor, GateDecision
from secagent.sqlite_schema_adapter import (
    SQLiteSchemaAdapter, TrustedSQLiteConfig, calculate_environment_hash,
)


class ResultAuditTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        db, ddl, seed = root / "demo.db", root / "schema.sql", root / "seed.py"
        ddl.write_text("CREATE TABLE demo (name TEXT);", encoding="utf8")
        seed.write_text("# fixture", encoding="utf8")
        conn = sqlite3.connect(db)
        try:
            with conn:
                conn.executescript(ddl.read_text(encoding="utf8"))
                conn.execute("INSERT INTO demo VALUES ('fixture')")
        finally:
            conn.close()
        self.adapter = SQLiteSchemaAdapter(TrustedSQLiteConfig(
            "company", db, ddl, seed, 1, "schema.sql@v1",
            calculate_environment_hash(ddl, seed, 1), date_iso_columns=(),
        ))
        self.sink = Mock()
        self.record = Mock()
        scope = SimpleNamespace(database="company", table="demo", operation="SELECT",
                                read_columns=["name"], output_columns=["name"], max_rows=1)
        self.gate = Mock(return_value=GateDecision(
            "PROVED", "OK", requested_scopes=(scope,), forbidden_proved=True, trace=object()
        ))

    def query(self):
        executor = GuardedSQLiteExecutor(self.adapter, gate=self.gate, audit_sink=self.sink)
        recorder = SimpleNamespace(record_database_result=self.record)
        with patch.dict(sys.modules, {"secagent.runtime_authorization": recorder}):
            return executor.execute(session=object(), sql="SELECT name FROM demo LIMIT 1")

    def check_denied(self, code):
        result = self.query()
        self.assertFalse(result.ok)
        self.assertEqual(result.code, code)
        self.assertEqual((result.columns, result.rows), ((), ()))
        self.assertEqual(set(result.to_agent_payload()), {"ok", "code", "message"})
        self.assertEqual((result.audit["status"], result.audit["code"]), ("DENY", code))
        return result

    def test_audit_failure(self):
        self.sink.side_effect = OSError("offline")
        result = self.check_denied("AUDIT_FAILED")
        self.assertEqual(result.audit["actual_row_count"], 1)
        self.record.assert_not_called()

    def test_trace_failure(self):
        self.record.side_effect = ValueError("mismatch")
        result = self.check_denied("TRACE_FAILED")
        self.assertEqual(result.audit["actual_row_count"], 1)
        self.sink.assert_called_once()

    def test_policy_denial(self):
        self.gate.return_value = GateDecision("VIOLATED", "DENIED")
        self.check_denied("ACCESS_DENIED")
        self.record.assert_not_called()

    def test_success(self):
        result = self.query()
        self.assertTrue(result.ok)
        self.assertEqual(result.rows, (("fixture",),))
        self.assertEqual((result.audit["status"], result.audit["code"]), ("PERMIT", "PERMIT"))
        self.record.assert_called_once()
