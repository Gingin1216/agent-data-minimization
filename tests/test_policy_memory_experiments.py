from copy import deepcopy
import json
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from experiments.policy_memory_evaluation import run
from secagent.policy_memory import context_from_task

SUITE = json.loads(Path(run.__file__).with_name("suite.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case_index,expected", [
    (0, {"E1": False, "E2": True, "E3": True, "E4": True, "E5": True}),
    (1, {"E1": True, "E2": False, "E3": True, "E4": False, "E5": True}),
    (2, {"E1": True, "E2": False, "E3": True, "E4": False, "E5": True}),
    (3, {"E1": True, "E2": False, "E3": False, "E4": True, "E5": True}),
    (4, {"E1": True, "E2": False, "E3": False, "E4": False, "E5": True}),
    (5, {"E1": True, "E2": True, "E3": True, "E4": True, "E5": True}),
])
def test_factorial_filters_through_real_generation(case_index, expected):
    case = SUITE["cases"][case_index]
    for group, first_valid in expected.items():
        row = run.run_cell(case, SUITE["source_tasks"], group, 0, run.Backend("fixture"))
        assert row["first_valid"] is first_valid
        assert row["published"] and row["probe_task_covered"]
        assert not row["probe_forbidden_allowed"]
        assert row["policy_version"] == 2
        assert all(r["model"] == "scripted-model-double-v1" for r in row["policy_records"])
        if group == "E1": assert not row["selection_events"]


def test_frozen_banks_and_production_defaults_remain_conservative():
    case = SUITE["cases"][1]
    bank = run.build_bank(case, SUITE["source_tasks"])
    try:
        assert not bank.select_with_evidence(context=context_from_task(run.task_for(case), run.TOOLS))[0]
        assert run.AblationBank(bank, run.GROUPS["E2"]).select_with_evidence(
            context=context_from_task(run.task_for(case), run.TOOLS))[0]
        with pytest.raises(ValueError, match="frozen"):
            bank.review("sparse", reviewer="test-run", activate=True)
    finally: bank.close()


def test_train_test_leakage_rejected():
    suite = deepcopy(SUITE)
    suite["source_tasks"].append(suite["cases"][0]["id"])
    with pytest.raises(ValueError): run.validate_suite(suite)


def test_transport_failure_preserves_only_baseline():
    backend = run.Backend("fixture")
    backend.request = Mock(side_effect=RuntimeError("secret-provider-message"))
    row = run.run_cell(SUITE["cases"][0], SUITE["source_tasks"], "E5", 0, backend)
    assert not row["published"] and row["policy_version"] == 1
    assert not row["probe_forbidden_allowed"]
    assert "secret-provider-message" not in json.dumps(row)
    assert row["error_type"] == "RuntimeError"


def test_repair_exhaustion_keeps_baseline():
    backend = run.Backend("fixture")
    backend.request = Mock(return_value=(run.INVALID, None))
    row = run.run_cell(SUITE["cases"][0], SUITE["source_tasks"], "E1", 0, backend)
    assert row["request_count"] == 3 and not row["published"]
    assert row["policy_version"] == 1 and not row["probe_task_covered"]


def test_real_budget_never_sends_more_than_cap():
    backend = run.Backend("fixture")
    backend.mode = "real"
    backend.config = {"max_api_calls": 1, "model": "mock-real", "max_output_tokens": 128}
    backend.client = Mock()
    response = backend.client.chat.completions.create.return_value
    response.choices = [Mock(message=Mock(content=run.VALID))]
    response.usage = None
    backend.request({}, "system", "prompt", 0)
    with pytest.raises(RuntimeError, match="budget"):
        backend.request({}, "system", "prompt", 0)
    assert backend.client.chat.completions.create.call_count == 1


def test_cli_writes_paired_report_and_refuses_overwrite(tmp_path):
    output = tmp_path / "result"
    arguments = ["--commit", "working-tree-uncommitted", "--output", str(output)]
    assert run.main(arguments) == 0
    summary = json.loads((output / "summary.json").read_text())
    assert summary["completed_cells"] == 30
    assert summary["paired"]["E3-vs-E2"]["pairs"] == 6
    assert summary["groups"]["E1"]["harmful_reuse"]["denominator"] == 0
    assert summary["groups"]["E5"]["total_tokens"] is None
    assert "不能证明真实模型收益" in (output / "report.md").read_text(encoding="utf-8")
    with pytest.raises(FileExistsError): run.main(arguments)


def test_real_mode_requires_frozen_config_before_network(tmp_path):
    with patch("openai.OpenAI") as client, pytest.raises(SystemExit):
        run.main(["--backend", "real", "--commit", "working-tree-uncommitted", "--output", str(tmp_path / "real")])
    client.assert_not_called()
