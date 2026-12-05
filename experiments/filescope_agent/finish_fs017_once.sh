#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
SRC="$PWD"
PY=/home/qinxianhui/progent-work/.venv/bin/python
export PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="/home/qinxianhui/progent-work/reports/database_evaluation/.audit-deps:/home/qinxianhui/progent-work/runs/db014-recovery-20261127/test-deps:$SRC"
mkdir -p reports/filescope_followup_linux_validation
"$PY" -m pytest tests/test_file_scope_check.py tests/test_file_guarded_reader.py experiments/filescope_agent/test_extended.py experiments/filescope_agent/test_integration.py experiments/filescope_agent/test_new_grants.py experiments/filescope_evaluation/test_scorer.py experiments/filescope_evaluation/test_signed_rules.py -q > reports/filescope_followup_linux_validation/regression.log 2>&1 || { tail -40 reports/filescope_followup_linux_validation/regression.log; exit 1; }
tail -4 reports/filescope_followup_linux_validation/regression.log
# Translate only Git's working-directory argument for the existing Windows worktree.
SHIM=$(mktemp -d)
trap 'rm -f "$SHIM/git"; rmdir "$SHIM"' EXIT
cat > "$SHIM/git" <<'GITSH'
#!/usr/bin/env bash
set -eu
if [[ "$1" != -C ]]; then exit 2; fi
repo=$(wslpath -w "$2")
shift 2
exec /mnt/e/Git/cmd/git.exe -C "$repo" "$@"
GITSH
chmod +x "$SHIM/git"
export PATH="$SHIM:$PATH"
OUT=/home/qinxianhui/progent-work/runs/filescope-fs017-followup-20261205
"$PY" -m experiments.filescope_agent.live_once_fs017 --output "$OUT" --budget-root /home/qinxianhui/progent-work/runs/filescope-budget-authority
echo 'FS-017 single run finished. Evidence preserved; no automatic real retry.'
