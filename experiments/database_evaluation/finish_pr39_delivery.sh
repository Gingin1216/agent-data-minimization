#!/usr/bin/env bash
set -eu
unset DEEPSEEK_API_KEY OPENAI_API_KEY ANTHROPIC_API_KEY
cd "$(dirname "$0")/../.."
export PYTHONPATH="/home/qinxianhui/progent-work/reports/database_evaluation/.audit-deps:/home/qinxianhui/progent-work/runs/db014-recovery-20261127/test-deps:$PWD:$PWD/experiments/database_evaluation"
export PYTHONDONTWRITEBYTECODE=1
PY=/home/qinxianhui/progent-work/.venv/bin/python
WINREPO="$(wslpath -w "$PWD")"
GIT=/mnt/e/Git/cmd/git.exe
"$PY" -m pytest tests/test_task_scope_comparator.py tests/test_safe_policy_updates.py tests/test_sqlite_guarded_executor.py tests/test_filter_only_authorization.py experiments/database_agent/test_three_fixes.py experiments/database_agent/test_delivery.py experiments/database_evaluation/test_v01.py experiments/database_evaluation/test_final_acceptance.py -q > reports/database_deepseek_final/pr39_linux_regression.log 2>&1 || { tail -35 reports/database_deepseek_final/pr39_linux_regression.log; exit 1; }
"$PY" experiments/database_evaluation/test_pr39_delivery.py -v > reports/database_deepseek_final/pr39_delivery_tests.log 2>&1 || { cat reports/database_deepseek_final/pr39_delivery_tests.log; exit 1; }
tail -3 reports/database_deepseek_final/pr39_linux_regression.log
tail -4 reports/database_deepseek_final/pr39_delivery_tests.log
"$GIT" -C "$WINREPO" add reports/database_deepseek_final/pr39_linux_regression.log reports/database_deepseek_final/pr39_delivery_tests.log
if ! "$GIT" -C "$WINREPO" diff --cached --quiet; then "$GIT" -C "$WINREPO" -c user.name=Crayon1987 -c user.email=357821728+Crayon1987@users.noreply.github.com commit -m 'Record PR39 final Linux and archival regression'; fi
"$GIT" -C "$WINREPO" -c http.proxy=http://127.0.0.1:7890 push origin feature/member2-datascope-final-evaluation
"$PY" experiments/database_evaluation/publish_pr39.py --publish
echo 'PR39 updated and verified. No model API called. PR remains open.'
