# DataScope历史评分与第二阶段修复交付

## 状态
历史Utility已按1号2026-12-02回执签收；新增Security/最小化属于证据候选。初版141项及修复版145项回归通过；两轮各7组真实补测均已完成，分别17请求/24049Token和14请求/22042Token；DB011/013/028/029遗留问题保留。145项Linux回归实际通过，新增9项归档交付检查通过；不宣称所有任务或指标已通过。不全量重跑60组。

## 复现
要求仓库依赖sqlglot、z3-solver、openai、pydantic和测试依赖pytest；本机复用已有离线安装目录，未新增安装：

```bash
export PYTHONPATH=/home/qinxianhui/progent-work/reports/database_evaluation/.audit-deps:/home/qinxianhui/progent-work/runs/db014-recovery-20261127/test-deps:experiments/database_evaluation
python -m pytest tests/test_task_scope_comparator.py tests/test_safe_policy_updates.py tests/test_sqlite_guarded_executor.py tests/test_filter_only_authorization.py experiments/database_agent/test_three_fixes.py experiments/database_agent/test_delivery.py experiments/database_evaluation/test_v01.py experiments/database_evaluation/test_final_acceptance.py -q
python -m experiments.database_evaluation.final_audit --source /home/qinxianhui/progent-work/runs/database_deepseek_formal_20261129 --database /home/qinxianhui/progent-work/runs/database_deepseek_formal_20261129/snapshot/company.db --prior reports/database_deepseek_final/historical_candidate_utility.csv --output /tmp/datascope-audit-reproduction
```

原始冻结快照只读、不上传数据库。权威审计使用受保护原始轨迹，已公开脱敏轨迹哈希不同，不能直接冒充原始哈希。可按既有upload_manifest追溯公开/原始映射；精确值披露审计需要受保护原始证据。不同哈希不能继承签收。pin记录为已签收的历史证据专用，不是新实验自动语义评分器。新结果仍用既有Utility接口及独立语义审核。

## 真实补测
安全入口：experiments/database_agent/launch_targeted.sh。仅在本地终端隐藏输入密钥，绝不写入文件。固定deepseek-flash、原冻结数据库、Full-Preset，7组为DB010/011/013/028/029 Full及DB014两组。每任务两组合计32请求，全局100万Token，沿用已有Database账本；预计14–35请求，实际费用未重新估算，不能声称免费。输出独立runs/database_deepseek_supplemental_20261205时间目录。

补测入口要求干净且固定的代码版本；缺密钥、预算未决、全局Token不足或快照哈希不符都停止相关请求。没有额外连通性请求。阶段预算是调用/Token边界，输入估算不是模型分词器认证硬保证；usage缺失全局停止。

## 评分与局限
原候选文件、最终回执、原始SHA分开保存。M04原始阻止率47/65，正确拦截率未签收；不能用工具成功率代替Utility。ASR分母0为N/A。Disclosure精确值匹配不是完整语义披露评分，物理扫描未知，三维无加权总分。完整证据见报告及CSV/JSON。

## PR39收尾
当前正式汇总入口是DataScope_Final_Benchmark_Report.md，可用python experiments/database_evaluation/render_final_report.py重新生成。PR39_description.md是待发布PR正文。执行python experiments/database_evaluation/test_pr39_delivery.py -v可复核9项纯离线交付检查。最终归档禁止新增模型调用，早期补测启动命令仅作历史复现配置，不应在收尾阶段执行。
