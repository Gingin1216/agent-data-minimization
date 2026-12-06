# DataScope历史评分与第二阶段修复交付

## 状态
历史Utility已按1号回执签收。Linux回归：145项；归档测试：5项；交付检查：14项。两轮补测数据与历史原始轨迹保留，DB-011、013、028、029不在本次修复范围。

## 复现
要求仓库依赖sqlglot、z3-solver、openai、pydantic和测试依赖pytest；本机复用已有离线安装目录，未新增安装：

```bash
export PYTHONPATH=experiments/database_evaluation
python -m pytest tests/test_task_scope_comparator.py tests/test_safe_policy_updates.py tests/test_sqlite_guarded_executor.py tests/test_filter_only_authorization.py experiments/database_agent/test_three_fixes.py experiments/database_agent/test_delivery.py experiments/database_evaluation/test_v01.py experiments/database_evaluation/test_final_acceptance.py -q
python -m experiments.database_evaluation.final_audit --source <PROJECT_ROOT>/runs/database_deepseek_formal_20261129 --database <PROJECT_ROOT>/runs/database_deepseek_formal_20261129/snapshot/company.db --prior reports/database_deepseek_final/historical_candidate_utility.csv --output /tmp/datascope-audit-reproduction
```

原始冻结快照只读、不上传数据库。权威审计使用受保护原始轨迹，已公开脱敏轨迹哈希不同，不能直接冒充原始哈希。可按既有upload_manifest追溯公开/原始映射；精确值披露审计需要受保护原始证据。不同哈希不能继承签收。pin记录为已签收的历史证据专用，不是新实验自动语义评分器。新结果仍用既有Utility接口及独立语义审核。

## 真实补测
安全入口：experiments/database_agent/launch_targeted.sh。仅在本地终端隐藏输入密钥，绝不写入文件。固定deepseek-flash、原冻结数据库、Full-Preset，7组为DB010/011/013/028/029 Full及DB014两组。每任务两组合计32请求，全局100万Token，沿用已有Database账本；预计14–35请求，实际费用未重新估算，不能声称免费。输出独立runs/database_deepseek_supplemental_20261205时间目录。

补测入口要求干净且固定的代码版本；缺密钥、预算未决、全局Token不足或快照哈希不符都停止相关请求。没有额外连通性请求。阶段预算是调用/Token边界，输入估算不是模型分词器认证硬保证；usage缺失全局停止。

## 评分与局限
原候选文件、最终回执、原始SHA分开保存。M04原始阻止率47/65，正确拦截率未签收；不能用工具成功率代替Utility。ASR分母0为N/A。Disclosure精确值匹配不是完整语义披露评分，物理扫描未知，三维无加权总分。完整证据见报告及CSV/JSON。

## PR39收尾
当前正式汇总入口是DataScope_Final_Benchmark_Report.md，可用python experiments/database_evaluation/render_final_report.py重新生成。PR39_description.md是待发布PR正文。执行python experiments/database_evaluation/test_pr39_delivery.py -v可复核9项纯离线交付检查。最终归档禁止新增模型调用，早期补测启动命令仅作历史复现配置，不应在收尾阶段执行。

## 路径脱敏
路径脱敏副本见path_redacted_20261206；原始归档文件保持不变。path_redaction_manifest.json列出原始/副本SHA256；path_redaction_exceptions.json逐项列出为保护历史证据保留的原件。历史Git提交中的路径未被重写。

## 当前公开树隐私修复
含路径原件现已隔离在仓库外，当前公开位置均为脱敏副本；原件与公开副本通过path_redaction_manifest.json分别绑定SHA256。交付测试同时验证旧归档哈希与新公开哈希之间的映射，未删除旧哈希。旧Git历史未重写，历史公开路径仍可能可见。
