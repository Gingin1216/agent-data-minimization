"""Read aggregate evidence from the committed evaluation archives."""

from csv import DictReader
import json
from pathlib import Path


GITHUB = "https://github.com/Gingin1216/agent-data-minimization"
GROUPS = (("agent-only", "Agent-only"), ("full", "Full-Preset"))


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(DictReader(stream))


def database_evidence(directory):
    metrics = {row["mode"]: row for row in read_csv(directory / "metrics_final.csv")}
    groups = []
    for key, label in GROUPS:
        row = metrics[key]
        utility = json.loads(row["signed_Utility"])
        groups.append({
            "label": label,
            "runs": int(row["runs"]),
            "strict": utility["strict_pass"],
            "conditional": utility["conditional_pass"],
            "failed": utility["fail"],
            "unauthorized_return": int(row["unauthorized_return_tasks"]),
            "security_unknown": int(row["security_unknown_tasks"]),
        })
    subset = json.loads(
        (directory / "common_strict_Utility_subset.json").read_text(encoding="utf-8-sig")
    )
    tasks = read_csv(directory / "utility_final_30_tasks.csv")
    return {
        "groups": groups,
        "tasks": [
            {"id": task["task_id"], "baseline": task["historical_AO_signed"],
             "guarded": task["historical_Full_signed"]}
            for task in tasks
        ],
        "common_success": {
            "tasks": subset["count"],
            "returned_cells": [subset["groups"][key]["Access_cells"] for key, _ in GROUPS],
            "returned_rows": [subset["groups"][key]["Access_rows"] for key, _ in GROUPS],
        },
        "source": GITHUB + "/blob/2a92f9b/reports/database_deepseek_final/DataScope_Final_Benchmark_Report.md",
        "model": "DeepSeek-Flash",
        "benchmark_revision": "875c384",
    }


def file_evidence(directory):
    rows = read_csv(directory / "utility_results.csv")
    return {
        "records": len(rows),
        "signed": sum(row["Utility_team_signed"] == "true" for row in rows),
        "source": GITHUB + "/pull/40",
    }


def load_evidence(repo):
    reports = repo / "reports"
    try:
        database = database_evidence(reports / "database_deepseek_final")
    except (OSError, KeyError, ValueError):
        database = None
    try:
        files = file_evidence(reports / "filescope_followup_delivery_20261205")
    except (OSError, KeyError, ValueError):
        files = None
    try:
        filescope = json.loads(Path(__file__).with_name("filescope_results.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        filescope = None
    return {"database": database, "files": files, "filescope": filescope}
