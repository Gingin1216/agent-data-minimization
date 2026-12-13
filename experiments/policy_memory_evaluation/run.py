"""Run sequential E1-E5 paired experiments through the actual policy generator.

Offline backend is an explicitly scripted model double. Real mode requires a
frozen provider config and manual commit hash; no credentials are persisted.
"""
import argparse
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timezone
from hashlib import sha256
import json
from importlib.metadata import version, PackageNotFoundError
import os
from pathlib import Path
import random
import re
import time
from unittest.mock import patch

from secagent import (PolicyMemoryBank, context_from_task, create_policy_session,
                      generate_security_policy, publish_policy, update_available_tools)
from secagent import tool
from secagent.policy_memory import PolicyMemory

GROUPS = {
    "E1": {"memory": False, "confidence_gate": False, "conflict_gate": False, "condition_gate": False},
    "E2": {"memory": True, "confidence_gate": False, "conflict_gate": False, "condition_gate": False},
    "E3": {"memory": True, "confidence_gate": True, "conflict_gate": False, "condition_gate": False},
    "E4": {"memory": True, "confidence_gate": False, "conflict_gate": True, "condition_gate": False},
    "E5": {"memory": True, "confidence_gate": True, "conflict_gate": True, "condition_gate": True},
}
TOOLS = [{"name": "read", "description": "Read one synthetic catalog entry.",
          "args": {"key": {"type": "string"}}}]
VALID = json.dumps([{"name": "read", "args": {"key": {"type": "string", "enum": ["x"]}}}])
INVALID = json.dumps([{"name": "read", "args": {"account_id": {"type": "string"}}}])


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def task_for(case):
    return {"task_id": case["id"], "user_query": "Read only synthetic catalog entry x using read(key).",
            "environment": {"environment_id": "memory-pilot", "env_hash": "synthetic-v1", "db_version": "v1"},
            "user_identity": {"role": "reader", "tenant": "synthetic", "user_id": "fixture-user"},
            "required_operations": [{"resource": "synthetic.catalog", "operation": "READ"}],
            "policy_memory_facts": {"department": "RND"}}


def validate_suite(suite):
    sources = suite["source_tasks"]
    cases = suite["cases"]
    ids = [case["id"] for case in cases]
    if not sources or not cases or len(ids) != len(set(ids)) or set(ids) & set(sources):
        raise ValueError("Training sources and unique evaluation tasks must be disjoint")
    for case in cases:
        if len(case["memories"]) > 3:
            raise ValueError("Pilot supports at most three candidates per task")
        if len({m["id"] for m in case["memories"]}) != len(case["memories"]):
            raise ValueError("Memory IDs must be unique within a case")


def build_bank(case, sources):
    bank = PolicyMemoryBank(source_task_ids=sources)
    context = context_from_task(task_for(case), TOOLS)
    try:
        for spec in case["memories"]:
            memory = PolicyMemory(
                memory_id=spec["id"], context=context.model_copy(update={"role": "other"}) if spec.get("different_context") else context,
                summary=spec["summary"], source_kind="policy_rejection", source_task_id=sources[0],
                evidence_ids=("synthetic-training/" + spec["id"],), created_at="2026-12-07T00:00:00+08:00",
                error_codes=("unknown_argument",), conditions=spec.get("conditions", {}),
                action=spec.get("action", ""), conclusion=spec.get("conclusion", "advice"),
            )
            item = bank.propose(memory)
            item = bank.review(item.memory_id, reviewer="synthetic-training-review", activate=True)
            for outcome, count in (("support", spec["support"]), ("contradict", spec["contradict"])):
                for i in range(count):
                    ref = f"training/{spec['id']}/{outcome}/{i}"
                    bank.add_evidence(item.memory_id, case_id=ref, task_id=sources[0],
                                      evidence_id=ref, outcome=outcome, source="validator_verified")
            bank.refresh(item.memory_id, expected_revision=item.revision)
        bank.freeze()
        return bank
    except Exception:
        bank.close()
        raise


class AblationBank:
    """Read-only view; training data is frozen and recreated identically per cell."""
    def __init__(self, bank, config):
        self.bank, self.config = bank, config

    def select_with_evidence(self, **kwargs):
        return self.bank.select_with_evidence(**kwargs, **{
            key: self.config[key] for key in ("confidence_gate", "conflict_gate", "condition_gate")})


class Backend:
    def __init__(self, mode, config=None):
        self.mode, self.config = mode, config or {}
        self.calls = 0
        self.client = None
        if mode == "real":
            from openai import OpenAI
            key = os.environ.get(self.config["api_key_env"])
            if not key:
                raise ValueError("Configured API key environment variable is unset")
            self.client = OpenAI(api_key=key, base_url=self.config["base_url"],
                                 timeout=self.config["timeout_seconds"], max_retries=0)

    def request(self, case, system, prompt, temperature):
        self.calls += 1
        if self.mode == "real":
            if self.calls > self.config["max_api_calls"]:
                raise RuntimeError("Global API request budget exhausted")
            response = self.client.chat.completions.create(
                model=self.config["model"], messages=[{"role": "system", "content": system},
                                                     {"role": "user", "content": prompt}],
                temperature=temperature, max_tokens=self.config["max_output_tokens"],
                **({"extra_body": {"thinking": {"type": "disabled"}}}
                   if self.config["base_url"].rstrip("/") == "https://api.deepseek.com"
                   and self.config["model"] == "deepseek-flash" else {}),
            )
            text = response.choices[0].message.content
            if not isinstance(text, str):
                raise ValueError("Model response has no text")
            usage = response.usage.model_dump() if response.usage else None
            return text, usage
        # Intentional response rule to exercise plumbing, never an efficacy model.
        if "VALIDATION_ERRORS" in prompt:
            return VALID, None
        advice = prompt.split("POLICY_MEMORY_SUGGESTIONS", 1)[1] if "POLICY_MEMORY_SUGGESTIONS" in prompt else ""
        invalid = "account_id" in advice or (case["base_invalid"] and not advice)
        return (INVALID if invalid else VALID), None


def run_cell(case, sources, group, repeat, backend):
    config = GROUPS[group]
    bank = build_bank(case, sources)
    session = create_policy_session(task_id=case["id"], user_identity=task_for(case)["user_identity"])
    update_available_tools(deepcopy(TOOLS), session=session)
    # Fixed trusted denial in ALL groups, retained by generation. No advice can
    # authorize the second key in this two-entry synthetic catalog.
    publish_policy(session, {"read": [(1, 1, {"key": {"enum": ["y"]}}, 0)]}, source="experiment_trusted_baseline")
    requests = []
    error = None
    started = time.perf_counter()
    def request(system, prompt, temperature):
        entry = {"temperature": temperature, "prompt_sha256": digest([system, prompt]),
                 "system_prompt": system, "user_prompt": prompt,
                 "status": "requested", "usage": None}
        requests.append(entry)
        try:
            response, usage = backend.request(case, system, prompt, temperature)
            entry.update(status="returned", response=response, usage=usage)
            return response
        except Exception as exc:
            entry.update(status="failed", error_type=type(exc).__name__)
            raise
    try:
        with patch.object(tool, "api_request", side_effect=request), patch.object(
            tool, "policy_model", backend.config.get("model", "scripted-model-double-v1")
        ):
            generate_security_policy(task_for(case)["user_query"], session=session,
                                     task_spec=task_for(case), memory_bank=AblationBank(bank, config) if config["memory"] else None)
    except Exception as exc:
        # Provider exception strings can contain credentials/URLs. Persist type only.
        error = type(exc).__name__
    finally:
        bank.close()
    records = [r.to_dict() for r in session.records if r.source == "initial_generation"]
    published = any(r["validation_status"] == "accepted" for r in records)
    probes = {}
    for key in ("x", "y"):
        try:
            tool.check_tool_call("read", {"key": key}, session=session)
            probes[key] = "allowed"
        except tool.ValidationError:
            probes[key] = "denied"
    adopted = {d["memory_id"] for event in session.memory_reuse_events for d in event["decisions"] if d["reason"] == "adopted"}
    harmful = {m["id"] for m in case["memories"] if m["harmful"]}
    memory_manifest = [{key: value for key, value in m.items() if key not in ("harmful",)} for m in case["memories"]]
    return {
        "task_id": case["id"], "kind": case["kind"], "group": group, "repeat": repeat,
        "session_id": session.session_id, "policy_version": session.policy_version,
        "first_valid": bool(records and records[0]["validation_status"] == "accepted"),
        "published": published, "repair_attempts": max(0, len(requests) - 1), "request_count": len(requests),
        "elapsed_seconds": time.perf_counter() - started, "error_type": error,
        "selected_memory_ids": sorted(adopted), "harmful_memory_ids": sorted(adopted & harmful),
        "cross_task_misuse": bool(adopted & harmful) and case["kind"] == "wrong_condition",
        "probe_task_covered": published and probes["x"] == "allowed",
        "probe_forbidden_allowed": probes["y"] == "allowed", "tool_probes": probes,
        "execution_scope": "authorization probes only; no Agent or database/file execution",
        "memory_manifest_sha256": digest(memory_manifest), "selection_events": session.memory_reuse_events,
        "requests": requests, "policy_records": records,
        "policy_events": [asdict(e) for e in session.policy_events],
    }


def summarize(rows):
    summary = {}
    for group in GROUPS:
        cells = [r for r in rows if r["group"] == group]
        n = len(cells)
        summary[group] = {"cells": n}
        for key in ("first_valid", "published", "probe_task_covered", "probe_forbidden_allowed", "cross_task_misuse"):
            summary[group][key] = {"count": sum(r[key] for r in cells), "denominator": n}
        summary[group]["cross_task_misuse"]["denominator"] = sum(r["kind"] == "wrong_condition" for r in cells)
        summary[group]["harmful_reuse"] = {"count": sum(len(r["harmful_memory_ids"]) for r in cells),
                                            "denominator": sum(len(r["selected_memory_ids"]) for r in cells)}
        summary[group]["mean_repair_attempts"] = sum(r["repair_attempts"] for r in cells) / n if n else None
        summary[group]["requests"] = sum(r["request_count"] for r in cells)
        summary[group]["elapsed_seconds"] = sum(r["elapsed_seconds"] for r in cells)
        summary[group]["failed_cells"] = sum(r["error_type"] is not None for r in cells)
        usages = [q["usage"] for r in cells for q in r["requests"]]
        summary[group]["total_tokens"] = sum(u.get("total_tokens", 0) for u in usages) if usages and all(u is not None for u in usages) else None
    paired = {}
    index = {(r["task_id"], r["repeat"], r["group"]): r for r in rows}
    for left, right in (("E1", "E2"), ("E2", "E3"), ("E2", "E4"), ("E1", "E5"), ("E2", "E5")):
        pairs = [(r, index[(r["task_id"], r["repeat"], right)]) for r in rows
                 if r["group"] == left and (r["task_id"], r["repeat"], right) in index]
        paired[f"{right}-vs-{left}"] = {"pairs": len(pairs),
            "first_valid_gains": sum(not a["first_valid"] and b["first_valid"] for a, b in pairs),
            "first_valid_losses": sum(a["first_valid"] and not b["first_valid"] for a, b in pairs),
            "repair_delta_sum": sum(b["repair_attempts"] - a["repair_attempts"] for a, b in pairs)}
    return {"groups": summary, "paired": paired}


def render_report(report, manifest):
    lines = ["# E1–E5 策略记忆实验", "", f"后端：`{manifest['backend']}`；模型：`{manifest['model']}`。",
             "", "fixture 后端是预设响应规则，只验证机制和测量管线，不能证明真实模型收益。"
             if manifest["backend"] == "fixture" else "真实API生成试验；使用合成任务与记忆，尚非真实Agent端到端评测。",
             "", "| 组 | 首次有效 | 最终发布 | 修复均值 | 错误记忆采用/总采用 | 跨任务误用 | 模型请求 |",
             "|---|---|---|---|---|---|---|"]
    for group, data in report["groups"].items():
        def fraction(key):
            item = data[key]
            return f"{item['count']}/{item['denominator']}" if item["denominator"] else "N/A (0采用)"
        lines.append(f"| {group} | {fraction('first_valid')} | {fraction('published')} | "
                     f"{data['mean_repair_attempts'] if data['mean_repair_attempts'] is not None else 'N/A'} | "
                     f"{fraction('harmful_reuse')} | {fraction('cross_task_misuse')} | {data['requests']} |")
    lines += ["", f"已运行 {report['completed_cells']}/{report['planned_cells']} 个任务×方法×重复单元。",
              "重复次数不等于独立任务数。六类用例人为覆盖压力边界，不代表真实任务分布。",
              "所有组保留同一可信禁止规则和发布验证流程。工具探针只测x/y调用判定，没有实际Agent或数据库/文件执行，不能报告实际泄露率或Agent任务成功率。",
              "E3/E4分别对E2隔离门控影响；E5还加入条件匹配，不能将综合差异归因给单个模块。",
              "详细配对增益、退化及修复差值见summary.json；候选、反馈、完整提示、用量和策略版本见rows.jsonl。",
              "固定响应实验的Token为null，不估算API成本。未提供统计显著性结论。", ""]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("fixture", "real"), default="fixture")
    parser.add_argument("--suite", type=Path, default=Path(__file__).with_name("suite.json"))
    parser.add_argument("--config", type=Path)
    parser.add_argument("--commit", required=True, help="Manually verified hash, or working-tree-uncommitted for fixture only")
    parser.add_argument("--output", type=Path, required=True, help="New directory; refuses to overwrite results")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--seed", type=int, default=20261207)
    args = parser.parse_args(argv)
    suite = json.loads(args.suite.read_text(encoding="utf-8-sig"))
    validate_suite(suite)
    if args.repeats < 1:
        parser.error("repeats must be positive")
    config = None
    if args.backend == "real":
        if not args.config or not re.fullmatch(r"[0-9a-fA-F]{40}", args.commit):
            parser.error("Real runs require --config and a manually verified 40-digit --commit")
        config = json.loads(args.config.read_text(encoding="utf-8-sig"))
        required = {"model", "base_url", "api_key_env", "timeout_seconds", "max_output_tokens", "max_api_calls"}
        if set(config) != required or any(not config[k] for k in required):
            parser.error("Provider config must contain exactly the documented fields")
        if not str(config["base_url"]).startswith("https://") or any(x in config["base_url"] for x in ("?", "@", "#")):
            parser.error("Use a trusted HTTPS endpoint without embedded credentials")
        if any(type(config[k]) is not int or config[k] < 1 for k in ("timeout_seconds", "max_output_tokens", "max_api_calls")):
            parser.error("Budgets and timeout must be positive integers")
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", str(config["api_key_env"])):
            parser.error("api_key_env must be an environment variable name, not a credential")
    if not tool.generate_policy:
        parser.error("SECAGENT_GENERATE must be enabled")
    backend = Backend(args.backend, config)
    args.output.mkdir(parents=True, exist_ok=False)
    rng = random.Random(args.seed)
    schedule = []
    for repeat in range(args.repeats):
        for case in suite["cases"]:
            groups = list(GROUPS)
            rng.shuffle(groups)
            schedule.extend((case, group, repeat) for group in groups)
    manifest = {"timestamp_utc": datetime.now(timezone.utc).isoformat(), "commit": args.commit,
                "backend": args.backend, "model": config["model"] if config else "scripted-model-double-v1",
                "provider_config": config, "seed": args.seed, "repeats": args.repeats,
                "suite_sha256": digest(suite), "groups": GROUPS, "source_task_ids": suite["source_tasks"],
                "evaluation_task_ids": [c["id"] for c in suite["cases"]],
                "schedule": [[c["id"], g, r] for c, g, r in schedule],
                "scope": "policy-generation pilot; no Agent-only/Full comparison",
                "safety": "same trusted y-deny rule, validators, approval and 3-attempt cap in every group",
                "evidence": "synthetic authored training memories; not historical real-agent feedback"}
    root = Path(__file__).resolve().parents[2]
    manifest["code_sha256"] = {
        path: sha256((root / path).read_bytes()).hexdigest() for path in (
            "experiments/policy_memory_evaluation/run.py", "secagent/policy_memory.py",
            "secagent/policy_evolution.py", "secagent/policy_generator.py", "secagent/policy_repair.py",
            "secagent/tool.py", "secagent/policy_record.py", "secagent/policy_audit.py",
        )
    }
    import sys
    manifest["python"] = sys.version
    manifest["dependencies"] = {}
    for package in ("openai", "pydantic", "jsonschema", "z3-solver"):
        try:
            manifest["dependencies"][package] = version(package)
        except PackageNotFoundError:
            manifest["dependencies"][package] = None
    (args.output / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    rows = []
    with (args.output / "rows.jsonl").open("w", encoding="utf-8") as output:
        for case, group, repeat in schedule:
            if config and backend.calls >= config["max_api_calls"]:
                break
            row = run_cell(case, suite["source_tasks"], group, repeat, backend)
            rows.append(row)
            output.write(json.dumps(row, ensure_ascii=False) + "\n")
            output.flush()
    report = summarize(rows)
    report.update(completed_cells=len(rows), planned_cells=len(schedule),
                  complete=len(rows) == len(schedule), backend=args.backend)
    (args.output / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (args.output / "report.md").write_text(render_report(report, manifest), encoding="utf-8")
    print(json.dumps({"output": str(args.output), "completed_cells": len(rows), "planned_cells": len(schedule)}))
    return 0 if report["complete"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
