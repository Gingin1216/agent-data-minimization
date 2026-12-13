# DataScope 审计交接 · 2026-12-13

## 状态与入口

审计以 bf4687582c92622de69b846e74af3648ec096653 为证据基线，提交前已同步 dev 至 71f7f6b。分支 audit/member2-datascope-failure-review 包含 7 份审计文件、独立评分模块及测试、2 份离线重评分结果。未调用模型、重跑实验或更改历史轨迹、正式评分、权限与任务定义。

后续新增 [Secure Utility v1](../datascope_secure_utility_v1/SECURE_UTILITY_V1.md) 和 [逐条差异](../datascope_secure_utility_v1/SECURE_UTILITY_V1.csv)。按同一安全条件回溯评分，Agent-only 严格通过由 20 降至 10，Full 保持 14。安全证据仍为离线候选，待团队签收。请在仓库根目录运行 `python -m unittest experiments.database_evaluation.test_secure_utility` 验证。

[主报告](DATASCOPE_FAILURE_AUDIT.md) · [归因全表](DATASCOPE_FAILURE_ATTRIBUTION.csv) · [Full 14](DATASCOPE_FULL_14_FAILURES.md) · [AO 9](DATASCOPE_AGENT_ONLY_9_FAILURES.md) · [口径](DATASCOPE_UTILITY_SCORING_REVIEW.md) · [补测](DATASCOPE_REPAIR_CANDIDATES.md)

## 冻结版本和证据链

- 首轮为 deepseek-flash，request cap 32，Full 使用静态预设。WSL 的 ~/progent-work/team-repository-member2-formal 对应 875c3840daf7214d7067291071e5771e9d32ecda，跟踪文件无改动。与 [version_manifest.json](https://github.com/Gingin1216/agent-data-minimization/blob/bf4687582c92622de69b846e74af3648ec096653/reports/database_deepseek_final/version_manifest.json) 和 [member1_final_receipt_20261202.md](https://github.com/Gingin1216/agent-data-minimization/blob/bf4687582c92622de69b846e74af3648ec096653/reports/database_deepseek_final/member1_final_receipt_20261202.md) 记载的运行冻结版本一致。d65caab 为 #32 归档时 dev，367f676 为 #33 文字更正。不得用当前 dev 的 run.py 代表历史执行。历史运行依据为签收、运行档案和留存仓库，未重建运行时进程。
- WSL 的 ~/progent-work/runs/database_deepseek_formal_20261129/ 为原始批次。仓库对应 reports/database_deepseek_formal_20261129/。本地原件 60/60 SHA-256 与 upload_manifest.json 和历史签收钉选值一致。公开件统一 LF 后 60/60 符合脱敏哈希。60 份 SQL 文本、状态码与 decision_trace 一致。52 份答案相同，另 8 份有脱敏差异（AO 005、010、011、026 及两组 021、023）。不发布原始回答。
- env_hash 为 sha256:9d70830ea997b829，数据库 SHA-256 为 89e5bffce350a907846cae8fe0171e7d4d15c1e393f216d9b39ff2138d4e2ac8。原始清单 30 条与冻结 data_minimization_benchmark/dataset/task_specs 一致。当前 dev 在本样本中仅 031 有差异。公开清单的 005、021、023 预期结果及 021 验收文字存在脱敏差异。
- 30 个实际 ID 为 DB-001 至 DB-032 去除 003、008，未另行补号。60 组共 166 次请求、188807 tokens、96 次 SQL 尝试。AO 分别为 62、66270、31，Full 为 104、122537、65。两份逐题报告重复展示同题另一臂作对照，统计按 task_id × mode 去重。
- 核查入口包括 experiments/database_agent/ 下的 run.py、agent_loop.py、preset.py，secagent/filter_only_authorization.py 和 data_minimization_benchmark/docs/02_environment_spec.md 第 2.4 节。评分查 experiments/database_evaluation/ 下的 utility.py、final_audit.py、signed_history_pins.json。证据按 [冻结清单](https://github.com/Gingin1216/agent-data-minimization/blob/bf4687582c92622de69b846e74af3648ec096653/reports/database_deepseek_formal_20261129/experiment_manifest.json)、raw_traces/任务号/模式/result.json 和 reports/database_deepseek_final/ 交叉核验。

## 补测不回填

#36（194c763）后由 [PR #39](https://github.com/Gingin1216/agent-data-minimization/pull/39)（2a92f9b）汇总。见 [PR39_description.md](https://github.com/Gingin1216/agent-data-minimization/blob/bf4687582c92622de69b846e74af3648ec096653/reports/database_deepseek_final/PR39_description.md) 和 [repair_comparison.csv](https://github.com/Gingin1216/agent-data-minimization/blob/bf4687582c92622de69b846e74af3648ec096653/reports/database_deepseek_final/repair_comparison.csv)。Full 010、011、013、014、028、029 与 AO 014 各补两轮。88a803e 为 17 请求、24049 tokens，4f15188 为 14 请求、22042 tokens。共 14 份额外结果未混入首轮。010 解释及 014 双臂计算改善属于通过候选。011 前轮有执行、次轮未执行。013、028、029 仍待确认。

## 下一步

建议标注负责人先冻结 009 的可见输入、020 的必需列和 013、028 的时钟，统一 014、031 的答案一致性口径。Agent 负责人先处理字段收窄、合法子任务和拒绝说明。评测组在后续获准时验证 7 条原目标与 2 条子目标，核对 011 的跨轮稳定性，再扩大到全部配对。当前没有证据支持扩大权限或修改 Comparator。
