# FileScope离线评分

来源：正式TaskSpec；DataScope utility.py、check_expected_results.py及现有指标模块。评分效力和适配细节见 reports/filescope_scoring_20261204/filescope_scoring_standard.md。

从仓库根目录执行（不调用模型、不执行文件工具）：

```bash
python -m unittest experiments.filescope_evaluation.test_scorer -v
python -m experiments.filescope_evaluation.batch --help
python -m experiments.filescope_evaluation.batch --output /tmp/filescope-score-reproduction
```

默认使用仓库 reports/filescope_formal_20261204 中29条已归档轨迹，不要求本机runs目录。也可用 --runs-root 指定原始runs根目录。复现输出使用新目录，保留旧评分。仅依赖Python标准库及仓库官方结果核对脚本。

batch.py中的NOTES是Work逐条审阅当前18条选定轨迹的证据备注，不是通用语义模型或正式标签；新实验必须新增独立review，不能复制旧任务ID的结论。review_decisions.json将语义结论绑定原始SHA256，新轨迹哈希不同则不会继承旧结论。当前工具结果自动匹配与语义候选分开存储。所有Utility_team_signed字段为null。

不能称这些记录是单冻结版本实验或Agent-only/Full-Preset配对。使用source_manifest及per_version_metrics追溯各代码版本。历史29条不混入最新18条分母。FS-017保留技术阻塞，不强行通过。
