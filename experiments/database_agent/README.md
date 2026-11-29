# Database Agent paired runner

Base dev03a606b. Requires installed project dependencies plus sqlglot; OpenAI SDK for DeepSeek. Credentials only via DEEPSEEK_API_KEY, never source or logs.

From repository root: PYTHONPATH=. python experiments/database_agent/run.py --mode agent-only --task-id DB-004 --database /absolute/path/company.db --output /new/output --agent-model deepseek-flash --policy-model deepseek-flash --base-url https://api.deepseek.com --offline

Full uses --mode full --policy preset. Live additionally requires --authorize-live after approval; it consumes budget. Both modes share runs/database-budget-v2/global.json (1M tokens) and per-task32 counts. Before reusing historical budget copy the reviewed archive budget into runs/database-budget-v2; never silently reset consumed budget. SQLite only read-only. Baseline applies same SQL subset, without task permission checks. ORDER BY projected columns only.

Host role grants are fixture-derived; required/forbidden scopes come from TaskSpec. This is Full-Preset, not learned/dynamic DataScope. Final semantic Utility remains pending unless evidence-backed review supplied. Token preflight is conservative uncertified estimate; unknown usage stops all later requests.

Evidence: reports/database_deepseek_20261129. No API calls are needed for delivery tests: PYTHONPATH=. python -m unittest discover -s experiments/database_agent -p test_delivery.py
