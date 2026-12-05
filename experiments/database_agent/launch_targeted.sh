#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/../.."
if [ -z "${DEEPSEEK_API_KEY:-}" ]; then
  read -rsp 'DeepSeek API Key (hidden, only this terminal): ' DEEPSEEK_API_KEY
  printf '\n'
  export DEEPSEEK_API_KEY
fi
if [ -z "$DEEPSEEK_API_KEY" ]; then echo 'Empty key; no requests sent'; exit 1; fi
export PYTHONPATH="/home/qinxianhui/progent-work/reports/database_evaluation/.audit-deps${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONDONTWRITEBYTECODE=1
/home/qinxianhui/progent-work/.venv/bin/python -m experiments.database_agent.targeted \
  --authorize-live --expected-commit "$(git rev-parse HEAD)" \
  --database /home/qinxianhui/progent-work/runs/database_deepseek_formal_20261129/snapshot/company.db

echo Finished. Key remains only in this terminal until you close it.
bash -i
