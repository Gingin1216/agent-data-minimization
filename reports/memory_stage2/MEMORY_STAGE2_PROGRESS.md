# 2 号进度 · 2026-12-13

基线 dev 1519fb0，分支 feature/member2-memory-stage2-dataset，目标 dev。检查原工作区干净，未改正式 TaskSpec、5 号机制、历史结果或公共接口。WSL 历史目录核对到数据库正式组 60 份及补测 14 份 result.json，文件实验另有 12 月 8 日批次。案例来自已归档对照表和 12 月 4 日的文件批次，不把候选复核等同团队签收。

交付设计、案例、30 题、评分真值、实验矩阵、指标、离线检查及本记录。另附 training.json、check.py、pilot.py。先读 MEMORY_STAGE2_DATASET_DESIGN.md，再按 MEMORY_OFFLINE_ACCEPTANCE.md 复核。预实验使用专用只读计划评分接口，独立于旧版实验。没有正式策略修复证据或可推断的真实规则演变，冲突和支持数为合成条件。

离线检查完成。真实运行时在仓库根目录使用 python -m reports.memory_stage2.pilot --out 后接仓库外的新目录。仅限六题 E1/E5，原始日志留本地。避免重复运行，未授权自动扩展到全量。下一步复核任务区分度、可替代最小集、等价连接及实际执行能力。
补充：12 个真实配对单元已完成。见 MEMORY_PILOT_REPORT.md。候选集的拒绝字段和索引语义仍需复核，未进入全量运行。
清单为运行时原始字节哈希。提交时仅清理了测试文件 test_client.py 的末尾空行，Git 也可能规范化行尾。
