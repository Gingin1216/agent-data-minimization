#!/usr/bin/env bash
set -euo pipefail
unset DEEPSEEK_API_KEY OPENAI_API_KEY ANTHROPIC_API_KEY
cd "$(dirname "$0")/../.."
export PYTHONDONTWRITEBYTECODE=1
PY="${PYTHON_BIN:-python}"
"$PY" experiments/database_evaluation/test_pr39_delivery.py -v
# Original Linux regression evidence is retained; no model experiments run here.
# Configure GIT_EXECUTABLE, HTTPS_PROXY and Git credentials in your own environment.
"$PY" experiments/database_evaluation/publish_pr39.py --publish
