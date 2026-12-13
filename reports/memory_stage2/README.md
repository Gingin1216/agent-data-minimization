# RQ2｜长记忆策略测评

[30 条候选任务](MEMORY_STAGE2_TASKS.json) · [60 个配对单元报告](paired_20261213/REPORT.md) · [逐单元 CSV](paired_20261213/PAIRED_RESULTS.csv) · [实验协议](paired_20261213/PROTOCOL.md)

2026-12-13 使用 DeepSeek Flash 生成读取计划，并在本地合成工具上检查。E1 无记忆，E5 使用完整长记忆筛选。两组共用任务、权限、模型、工具与预算。

|组别|首次通过|最终通过|执行达标|最小集匹配|请求|Token|
|---|---:|---:|---:|---:|---:|---:|
|E1|15/30|16/30|21/30|21/30|45|36,415|
|E5|13/30|14/30|21/30|21/30|47|42,636|

最终 E5 一胜、26 平、三负。未观察到整体提升，尚无充分证据断定稳定的收益或损害。执行达标和最小集匹配须在同一单元同时成立才计入综合通过。未执行生产系统操作。

## 数据集与评分

五类各六题，涵盖多表关联、错误修复、最小权限、相似迁移与规则变化。历史案例已提炼为方法性建议，支持次数为合成条件。当前候选集用于受控验证，未作为独立正式测试集冻结。

|材料|用途|
|---|---|
|[设计依据](MEMORY_STAGE2_DATASET_DESIGN.md) · [11 条案例](MEMORY_CASE_CATALOG.csv)|历史来源及合成部分|
|[训练建议](training.json) · [评分真值](MEMORY_GROUND_TRUTH.json)|按任务 ID 对应；真值仅供评分|
|[执行规则](paired_tools.py) · [生成入口](paired.py)|每题两套变体，一次初始生成、至多一次修复|
|[统计摘要](paired_20261213/PAIRED_SUMMARY.json) · [请求指标](paired_20261213/REQUEST_AUDIT.csv) · [冻结清单](paired_20261213/manifest.json)|原始提示和模型响应留本地。哈希对应运行时字节，换行转换可能影响复核|

## 离线复核

在已安装项目依赖的仓库根目录运行，以下命令不调用真实模型。

```bash
python -m reports.memory_stage2.check
python -m reports.memory_stage2.test_execution
python -m reports.memory_stage2.test_paired
python -m reports.memory_stage2.paired_20261213.crosscheck
python -m reports.memory_stage2.paired_20261213.verify
```

此前的[六题预实验](MEMORY_PILOT_REPORT.md)和[旧响应回放](MEMORY_V2_VALIDATION.md)使用不同协议。最新实验重新运行全部 30 题，包含原六题，未拼接旧成绩。未开展五组全量消融。
