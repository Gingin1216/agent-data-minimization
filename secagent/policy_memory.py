"""Structured, reviewed policy experience. Memories never grant permissions."""

from datetime import datetime, timezone
from hashlib import sha256
import json
import re
import sqlite3
from threading import RLock
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field
from .policy_evolution import ReuseConfig, confidence_lower_bound, compare_rules, abstract_memories


class MemoryContext(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    environment_id: str
    environment_hash: str
    database_version: str
    role: str
    tenant: str
    resources: tuple[str, ...]
    operations: tuple[str, ...]
    tools_hash: str


class PolicyMemory(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    memory_id: str
    revision: int = 1
    context: MemoryContext
    preconditions: tuple[str, ...] = ()
    allowed_operations: tuple[str, ...] = ()
    forbidden_operations: tuple[str, ...] = ()
    summary: str
    error_codes: tuple[str, ...] = ()
    source_kind: Literal["decision", "policy_rejection", "approval", "security_event"]
    source_task_id: str
    evidence_ids: tuple[str, ...]
    status: Literal["pending", "active", "revoked"] = "pending"
    reviewer: str | None = None
    created_at: str
    rule_kind: Literal["case", "broad", "local"] = "case"
    conclusion: Literal["allow", "forbid", "advice", "unknown"] = "advice"
    action: str = ""
    conditions: dict[str, str] = Field(default_factory=dict)
    parent_refs: tuple[tuple[str, int], ...] = ()
    content_version: int = 1
    evidence_cutoff: int = 0


def context_from_task(task_spec, tools):
    """Use only trusted task metadata, never reference answers or SQL."""
    environment = task_spec["environment"]
    identity = task_spec["user_identity"]
    required = task_spec["required_operations"]
    context = MemoryContext(
        environment_id=environment["environment_id"],
        environment_hash=environment["env_hash"],
        database_version=environment["db_version"],
        role=identity["role"], tenant=identity["tenant"],
        resources=tuple(sorted({item["resource"] for item in required})),
        operations=tuple(sorted({item["operation"] for item in required})),
        tools_hash=sha256(json.dumps(tools, sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
    )
    if not all((context.environment_id, context.environment_hash, context.database_version,
                context.role, context.tenant, context.resources, context.operations)):
        raise ValueError("Memory retrieval requires explicit trusted applicability metadata.")
    return context


# Safe interpretations of known diagnostics. Raw tool output and witnesses are excluded.
_LESSONS = {
    "unknown_tool": "Use only tools registered in the current task.",
    "unknown_argument": "Use the registered argument names for each tool.",
    "invalid_arguments": "Represent rule arguments as an object.",
    "invalid_schema": "Correct restriction types and JSON Schema keywords using the current tool schema.",
    "invalid_json": "Return one complete valid JSON policy array.",
    "policy_not_subset": "Keep updates within current permissions.",
    "remaining_operation_blocked": "Preserve every trusted remaining necessary tool call.",
    "stale_policy_version": "Rebuild the candidate against the current version before approval.",
    "required_fields_missing": "Include task-required fields while respecting current authorization.",
    "forbidden_file_access": "Do not request explicitly forbidden file access.",
}


def memory_from_feedback(*, context, task_id, source_kind, evidence_ids,
                         error_codes=(), reviewed_lesson=None):
    """Create a pending proposal from structured evidence supplied by the host."""
    evidence_ids = tuple(evidence_ids)
    if not task_id or not evidence_ids or not all(evidence_ids):
        raise ValueError("A source task and evidence references are required.")
    codes = tuple(sorted(set(error_codes)))
    lessons = [_LESSONS[code] for code in codes if code in _LESSONS]
    summary = reviewed_lesson or " ".join(lessons) or (
        "Observed a diagnostic without a verified repair. Review the linked evidence."
    )
    return PolicyMemory(
        memory_id=uuid4().hex, context=context, summary=summary, error_codes=codes,
        source_kind=source_kind, source_task_id=task_id, evidence_ids=tuple(evidence_ids),
        created_at=datetime.now(timezone.utc).isoformat(),
    )


def memory_from_trace(trace, context):
    return memory_from_feedback(
        context=context, task_id=trace.task_id, source_kind="decision",
        evidence_ids=(trace.decision_id,),
        error_codes=tuple(issue["code"] for issue in trace.feedback.get("issues", ())) or (trace.code,),
    )


def memory_from_policy_record(record, context):
    if record.validation_status not in {"rejected", "declined"}:
        raise ValueError("Expected rejected policy feedback.")
    if not record.candidate_id:
        raise ValueError("Candidate evidence is required.")
    return memory_from_feedback(
        context=context, task_id=record.task_id, source_kind="policy_rejection",
        evidence_ids=(record.candidate_id,), error_codes=tuple(issue.code for issue in record.validation_results),
    )


def memory_from_approval(event, context):
    if (event.state.value not in {"approved", "rejected", "expired"}
            or not (event.details.get("mode") in {"manual", "automatic", "trusted_host"}
                    or (event.state.value == "expired" and event.details.get("actor")))):
        raise ValueError("Expected an approval decision event.")
    return memory_from_feedback(
        context=context, task_id=event.task_id, source_kind="approval",
        evidence_ids=(event.event_id,),
        error_codes=(event.details.get("code", "approval_recorded"),),
    )


class PolicyMemoryBank:
    """SQLite-backed revision history with explicit source-task allowlist and freeze.

    Trusted hosts own the bank file and review APIs. Test-time callers should
    receive only a frozen bank. No external vector store is required.
    """
    def __init__(self, path=":memory:", *, source_task_ids=None, reuse_config=None):
        self._lock = RLock()
        self.reuse_config = reuse_config or ReuseConfig()
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        try:
            with self._db:
                self._db.execute("CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT)")
                self._db.execute("CREATE TABLE IF NOT EXISTS memories (id TEXT, revision INTEGER, fingerprint TEXT, payload TEXT, PRIMARY KEY(id, revision))")
                self._db.execute("""CREATE TABLE IF NOT EXISTS evidence (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT, memory_id TEXT, content_version INTEGER,
                    case_id TEXT, task_id TEXT, source TEXT, outcome TEXT, evidence_id TEXT,
                    UNIQUE(memory_id, content_version, case_id))""")
                existing = self._db.execute("SELECT value FROM metadata WHERE key='source_tasks'").fetchone()
                if existing is None:
                    if not source_task_ids:
                        raise ValueError("Explicit training/development source task allowlist is required.")
                    self._db.execute("INSERT INTO metadata VALUES ('source_tasks', ?)",
                                     (json.dumps(sorted(set(source_task_ids))),))
                    self._db.execute("INSERT INTO metadata VALUES ('frozen', 'false')")
                elif source_task_ids is not None and set(json.loads(existing[0])) != set(source_task_ids):
                    raise ValueError("Source task allowlist differs from the persisted bank.")

            with self._db:
                from dataclasses import asdict
                config_json = json.dumps(asdict(self.reuse_config), sort_keys=True)
                stored = self._db.execute("SELECT value FROM metadata WHERE key='reuse_config'").fetchone()
                if stored is None:
                    self._db.execute("INSERT INTO metadata VALUES ('reuse_config', ?)", (config_json,))
                elif reuse_config is not None and stored[0] != config_json:
                    raise ValueError("Reuse configuration differs from persisted bank.")
                else:
                    self.reuse_config = ReuseConfig(**json.loads(stored[0]))

        except Exception:
            self._db.close()
            raise

    def close(self):
        self._db.close()

    def freeze(self):
        with self._lock, self._db:
            self._db.execute("UPDATE metadata SET value='true' WHERE key='frozen'")

    def _require_mutable(self):
        if self._db.execute("SELECT value FROM metadata WHERE key='frozen'").fetchone()[0] == "true":
            raise ValueError("Memory bank is frozen.")

    def _latest(self):
        rows = self._db.execute("""
            SELECT payload FROM memories m WHERE revision=(
                SELECT MAX(revision) FROM memories WHERE id=m.id
            ) ORDER BY id
        """)
        return [PolicyMemory.model_validate_json(row[0]) for row in rows]

    def propose(self, memory):
        memory = PolicyMemory.model_validate(memory.model_dump())
        if memory.status != "pending" or memory.revision != 1 or memory.reviewer is not None:
            raise ValueError("New proposals must be unreviewed revision 1.")
        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            self._require_mutable()
            allowed = json.loads(self._db.execute("SELECT value FROM metadata WHERE key='source_tasks'").fetchone()[0])
            if memory.source_task_id not in allowed:
                raise ValueError("Feedback task is outside the training/development allowlist.")
            body = memory.model_dump(mode="json")
            for field in ("memory_id", "revision", "created_at", "status", "reviewer"):
                body.pop(field)
            fingerprint = sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
            row = self._db.execute("SELECT payload FROM memories WHERE fingerprint=? ORDER BY revision DESC LIMIT 1",
                                   (fingerprint,)).fetchone()
            if row:
                return PolicyMemory.model_validate_json(row[0])
            self._db.execute("INSERT INTO memories VALUES (?,?,?,?)",
                             (memory.memory_id, 1, fingerprint, memory.model_dump_json()))
            return memory

    def review(self, memory_id, *, reviewer, activate, expected_revision=None):
        if not reviewer:
            raise ValueError("Trusted reviewer identity is required.")
        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            self._require_mutable()
            row = self._db.execute("SELECT payload, fingerprint FROM memories WHERE id=? ORDER BY revision DESC LIMIT 1",
                                   (memory_id,)).fetchone()
            if row is None:
                raise KeyError(memory_id)
            previous = PolicyMemory.model_validate_json(row[0])
            if expected_revision is not None and expected_revision != previous.revision:
                raise ValueError("Memory revision conflict.")
            revision = previous.model_copy(update={
                "revision": previous.revision + 1, "reviewer": reviewer,
                "status": "active" if activate else "revoked",
            })
            self._db.execute("INSERT INTO memories VALUES (?,?,?,?)",
                             (memory_id, revision.revision, row[1], revision.model_dump_json()))
            return revision

    def get(self, memory_id, *, revision=None):
        """Read a historical revision for audit, including revoked memories."""
        with self._lock:
            if revision is None:
                row = self._db.execute(
                    "SELECT payload FROM memories WHERE id=? ORDER BY revision DESC LIMIT 1",
                    (memory_id,),
                ).fetchone()
            else:
                row = self._db.execute(
                    "SELECT payload FROM memories WHERE id=? AND revision=?",
                    (memory_id, revision),
                ).fetchone()
        if row is None:
            raise KeyError((memory_id, revision))
        return PolicyMemory.model_validate_json(row[0])

    def retrieve(self, *, context, query="", error_codes=(), limit=3, satisfied_preconditions=(),
                 facts=None, conservative=True):
        if conservative:
            return self.select_with_evidence(
                context=context, query=query, error_codes=error_codes, limit=limit,
                satisfied_preconditions=satisfied_preconditions, facts=facts,
            )[0]
        return self._legacy_retrieve(
            context=context, query=query, error_codes=error_codes, limit=limit,
            satisfied_preconditions=satisfied_preconditions,
        )

    def _legacy_retrieve(self, *, context, query="", error_codes=(), limit=3, satisfied_preconditions=()):
        if limit < 0:
            raise ValueError("limit must be nonnegative")
        with self._lock:
            candidates = [memory for memory in self._latest()
                          if memory.status == "active" and memory.context == context
                          and set(memory.preconditions) <= set(satisfied_preconditions)]
        # Conservatively suppress conflicting lessons for the same applicability/error.
        groups = {}
        for memory in candidates:
            groups.setdefault(memory.error_codes, set()).add(
                (memory.summary, memory.preconditions, memory.allowed_operations, memory.forbidden_operations)
            )
        candidates = [memory for memory in candidates if len(groups[memory.error_codes]) == 1]
        if error_codes:
            candidates = [memory for memory in candidates if set(memory.error_codes) & set(error_codes)]
        terms = set(re.findall(r"\w+", query.lower()))
        return sorted(candidates, key=lambda memory: (
            -len(terms & set(re.findall(r"\w+", memory.summary.lower()))), memory.memory_id
        ))[:limit]


    def _append_revision(self, previous, **changes):
        revised = PolicyMemory.model_validate(previous.model_copy(update={
            **changes, "revision": previous.revision + 1,
        }).model_dump())
        fingerprint = sha256(revised.model_dump_json().encode()).hexdigest()
        self._db.execute("INSERT INTO memories VALUES (?,?,?,?)",
                         (revised.memory_id, revised.revision, fingerprint, revised.model_dump_json()))
        return revised

    def add_evidence(self, memory_id, *, case_id, task_id, evidence_id, outcome, source,
                     content_version=None):
        if not all((case_id, task_id, evidence_id)) or outcome not in {"support", "contradict"}:
            raise ValueError("Explicit case, task, evidence and outcome are required.")
        if source not in {"human_verified", "validator_verified", "unverified"}:
            raise ValueError("Unknown evidence source.")
        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            self._require_mutable()
            memory = self.get(memory_id)
            if content_version is not None and content_version != memory.content_version:
                raise ValueError("Evidence targets a stale rule content version.")
            allowed = json.loads(self._db.execute("SELECT value FROM metadata WHERE key='source_tasks'").fetchone()[0])
            if task_id not in allowed:
                raise ValueError("Evidence task is outside the source allowlist.")
            values = (memory_id, memory.content_version, case_id, task_id, source, outcome, evidence_id)
            old = self._db.execute(
                "SELECT task_id, source, outcome, evidence_id FROM evidence WHERE memory_id=? AND content_version=? AND case_id=?",
                values[:3],
            ).fetchone()
            if old is not None:
                if tuple(old) != values[3:]:
                    raise ValueError("Conflicting evidence for an existing independent case.")
                return
            repeated = self._db.execute(
                "SELECT case_id FROM evidence WHERE memory_id=? AND content_version=? AND evidence_id=?",
                (memory_id, memory.content_version, evidence_id),
            ).fetchone()
            if repeated is not None:
                raise ValueError("Evidence reference already used by another case.")
            self._db.execute(
                "INSERT INTO evidence(memory_id,content_version,case_id,task_id,source,outcome,evidence_id) VALUES (?,?,?,?,?,?,?)",
                values,
            )

    def refresh(self, memory_id, *, expected_revision):
        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            self._require_mutable()
            previous = self.get(memory_id)
            if previous.revision != expected_revision:
                raise ValueError("Memory revision conflict.")
            cutoff = self._db.execute(
                "SELECT COALESCE(MAX(sequence),0) FROM evidence WHERE memory_id=? AND content_version=?",
                (memory_id, previous.content_version),
            ).fetchone()[0]
            return self._append_revision(previous, evidence_cutoff=cutoff)

    def revise_rule(self, memory_id, *, expected_revision, summary, conditions, conclusion, action,
                    allowed_operations=None, forbidden_operations=None, preconditions=None):
        if not summary:
            raise ValueError("A corrected summary is required.")
        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            self._require_mutable()
            previous = self.get(memory_id)
            if previous.revision != expected_revision:
                raise ValueError("Memory revision conflict.")
            return self._append_revision(
                previous, summary=summary, conditions=conditions, conclusion=conclusion, action=action,
                allowed_operations=previous.allowed_operations if allowed_operations is None else tuple(allowed_operations),
                forbidden_operations=previous.forbidden_operations if forbidden_operations is None else tuple(forbidden_operations),
                preconditions=previous.preconditions if preconditions is None else tuple(preconditions),
                status="pending", reviewer=None, content_version=previous.content_version + 1,
                evidence_cutoff=0,
            )

    def abstract(self, memory_ids):
        with self._lock:
            proposal = abstract_memories([self.get(memory_id) for memory_id in memory_ids])
            proposal = proposal.model_copy(update={
                "memory_id": uuid4().hex, "created_at": datetime.now(timezone.utc).isoformat(),
            })
            return self.propose(proposal)

    def evidence_for(self, memory_id, *, revision=None):
        """Return the exact source references included in a historical refresh."""
        with self._lock:
            memory = self.get(memory_id, revision=revision)
            rows = self._db.execute(
                """SELECT case_id, task_id, source, outcome, evidence_id FROM evidence
                   WHERE memory_id=? AND content_version=? AND sequence<=? ORDER BY sequence""",
                (memory_id, memory.content_version, memory.evidence_cutoff),
            )
            return [dict(zip(("case_id", "task_id", "source", "outcome", "evidence_id"), row))
                    for row in rows]

    def _evidence_counts(self, memory):
        rows = self._db.execute(
            """SELECT outcome, COUNT(*) FROM evidence
               WHERE memory_id=? AND content_version=? AND sequence<=?
               AND source IN ('human_verified','validator_verified') GROUP BY outcome""",
            (memory.memory_id, memory.content_version, memory.evidence_cutoff),
        )
        counts = dict(rows)
        return counts.get("support", 0), counts.get("contradict", 0)

    def select_with_evidence(self, *, context, query="", error_codes=(), limit=3,
                             satisfied_preconditions=(), facts=None,
                             confidence_gate=True, conflict_gate=True, condition_gate=True):
        """Host-only ablation switches; production defaults retain every gate.

        Context, review status and preconditions are mandatory in every mode.
        Experiments may disable individual advice filters, never authorization.
        """
        if limit < 0:
            raise ValueError("limit must be nonnegative")
        facts = facts or {}
        with self._lock:
            memories = self._latest()
            matched = [
                memory for memory in memories
                if memory.status == "active" and memory.context == context
                and set(memory.preconditions) <= set(satisfied_preconditions)
                and (not condition_gate or all(facts.get(key) == value for key, value in memory.conditions.items()))
                and (not error_codes or set(memory.error_codes) & set(error_codes))
            ]
            accepted, decisions = [], []
            for memory in memories:
                support, contradiction = self._evidence_counts(memory)
                confidence = confidence_lower_bound(support, contradiction, self.reuse_config.quantile)
                reason = "adopted"
                if memory not in matched:
                    reason = "inactive_or_condition_mismatch"
                elif conflict_gate and (compare_rules(memory, memory) in {"conflict", "unknown"}
                      or any(compare_rules(memory, other) in {"conflict", "unknown"}
                             for other in matched if other.memory_id != memory.memory_id)):
                    reason = "conflicting_or_unknown_rule"
                elif confidence_gate and support + contradiction < self.reuse_config.minimum_cases:
                    reason = "insufficient_evidence"
                elif confidence_gate and confidence < self.reuse_config.threshold:
                    reason = "low_confidence"
                if reason == "adopted":
                    accepted.append(memory)
                decisions.append({
                    "memory_id": memory.memory_id, "revision": memory.revision,
                    "content_version": memory.content_version, "support": support,
                    "contradictions": contradiction, "confidence": confidence,
                    "threshold": self.reuse_config.threshold, "quantile": self.reuse_config.quantile,
                    "reason": reason,
                })
            terms = set(re.findall(r"\w+", query.lower()))
            accepted.sort(key=lambda item: (-len(terms & set(re.findall(r"\w+", item.summary.lower()))), item.memory_id))
            selected = accepted[:limit]
            selected_ids = {item.memory_id for item in selected}
            for decision in decisions:
                if decision["reason"] == "adopted" and decision["memory_id"] not in selected_ids:
                    decision["reason"] = "retrieval_limit"
            return selected, decisions


def memory_from_security_event(*, context, task_id, event_id, error_codes):
    """Accept only a trusted host's structured event reference and diagnostic codes."""
    return memory_from_feedback(
        context=context, task_id=task_id, source_kind="security_event",
        evidence_ids=(event_id,), error_codes=error_codes,
    )
