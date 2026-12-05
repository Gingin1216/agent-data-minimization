#!/usr/bin/env bash
set -euo pipefail
unset DEEPSEEK_API_KEY OPENAI_API_KEY ANTHROPIC_API_KEY
cd "$(dirname "$0")/../.."
export PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PWD"
PY=/home/qinxianhui/progent-work/.venv/bin/python
"$PY" -m unittest experiments.filescope_evaluation.test_scorer experiments.filescope_evaluation.test_signed_rules experiments.filescope_evaluation.test_followup_delivery
"$PY" -m experiments.filescope_evaluation.publish_followup --publish
echo 'FileScope follow-up PR published and verified Open. No model API called.'
